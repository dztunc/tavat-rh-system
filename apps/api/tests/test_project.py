"""Central do projeto no backoffice: decisões, riscos, ADRs e consolidações."""

from contextlib import asynccontextmanager

import pytest

from app import db

from .conftest import USERS

pytestmark = pytest.mark.asyncio(loop_scope="session")


@asynccontextmanager
async def staff_role(cpf: str, role: str):
    """Troca por um momento o papel da pessoa na equipe Tavat e devolve o original no fim."""
    async with db.system_tx() as conn:
        old = await conn.fetchval(
            """update identity.platform_admins a set role = $2 from identity.user_profiles p
               where p.user_id = a.user_id and p.cpf = $1
               returning (select role from identity.platform_admins where user_id = a.user_id)""", cpf, role)
        assert old
    try:
        yield
    finally:
        async with db.system_tx() as conn:
            await conn.execute("""update identity.platform_admins a set role = $2 from identity.user_profiles p
                                  where p.user_id = a.user_id and p.cpf = $1""", cpf, old)


async def test_central_carga_inicial_e_acesso(client, h):
    assert (await client.get("/admin/project/items", headers=h("rh_a"))).status_code == 403
    rows = (await client.get("/admin/project/items", headers=h("tavat"))).json()
    codes = {r["code"] for r in rows}
    assert {"DEC-FIN-B", "RISK-FIN-R1", "ADR-007", "NOTE-FIN-V31"} <= codes
    assert rows[0]["status"] in ("open", "in_progress")                      # pendências primeiro
    # O filtro traz só o que pediu. Pode vir vazio: as decisões abertas mudam conforme o projeto anda.
    pend = (await client.get("/admin/project/items?kind=decision&status=open", headers=h("tavat"))).json()
    assert all(r["kind"] == "decision" and r["status"] == "open" for r in pend)
    assert {r["code"] for r in pend} == {r["code"] for r in rows if r["kind"] == "decision" and r["status"] == "open"}
    risks = (await client.get("/admin/project/items?kind=risk&status=open", headers=h("tavat"))).json()
    assert risks and all(r["kind"] == "risk" and r["status"] == "open" for r in risks)
    b = next(r for r in rows if r["code"] == "DEC-FIN-B")
    assert any(o["recommended"] for o in b["options"])
    detail = (await client.get(f"/admin/project/items/{b['id']}", headers=h("tavat"))).json()
    assert detail["comments_list"] == [] or isinstance(detail["comments_list"], list)


async def test_central_criar_editar_decidir_comentar(client, h):
    item = {"code": "DEC-TESTE-1", "kind": "decision", "area": "teste", "title": "Decisão de teste",
            "summary": "Só para o teste", "impact": "Nada", "priority": "low",
            "options": [{"key": "a", "label": "Caminho A", "recommended": True}, {"key": "b", "label": "Caminho B"}]}
    try:
        r = await client.post("/admin/project/items", headers=h("tavat"), json=item)
        assert r.status_code == 201, r.text
        iid = r.json()["id"]
        assert (await client.post("/admin/project/items", headers=h("tavat"), json=item)).status_code == 409

        r = await client.patch(f"/admin/project/items/{iid}", headers=h("tavat"), json={"status": "in_progress", "priority": "high"})
        assert r.status_code == 200 and r.json()["status"] == "in_progress" and r.json()["priority"] == "high"
        # Decidir só pelo caminho próprio, com uma opção que existe.
        assert (await client.patch(f"/admin/project/items/{iid}", headers=h("tavat"), json={"status": "decided"})).status_code == 422
        assert (await client.post(f"/admin/project/items/{iid}/decide", headers=h("tavat"),
                                  json={"option": "z", "decision_md": "Inválida"})).status_code == 422

        # Papel de leitura: lê e comenta, mas não edita nem decide.
        async with staff_role(USERS["tavat"], "readonly"):
            assert (await client.get(f"/admin/project/items/{iid}", headers=h("tavat"))).status_code == 200
            assert (await client.patch(f"/admin/project/items/{iid}", headers=h("tavat"), json={"title": "x" * 10})).status_code == 403
            assert (await client.post(f"/admin/project/items/{iid}/decide", headers=h("tavat"),
                                      json={"option": "a", "decision_md": "Tentativa"})).status_code == 403
            r = await client.post(f"/admin/project/items/{iid}/comments", headers=h("tavat"), json={"body": "Prefiro o A"})
            assert r.status_code == 201 and r.json()["comments_list"][-1]["body"] == "Prefiro o A"
        # Financeiro edita, mas não decide.
        async with staff_role(USERS["tavat"], "finance"):
            assert (await client.patch(f"/admin/project/items/{iid}", headers=h("tavat"), json={"summary": "Editado"})).status_code == 200
            assert (await client.post(f"/admin/project/items/{iid}/decide", headers=h("tavat"),
                                      json={"option": "a", "decision_md": "Tentativa"})).status_code == 403

        r = await client.post(f"/admin/project/items/{iid}/decide", headers=h("tavat"),
                              json={"option": "a", "decision_md": "Vamos pelo A."})
        d = r.json()
        assert r.status_code == 200 and d["status"] == "decided" and d["decision_option"] == "a"
        assert d["decided_by_name"] and d["decided_at"] and d["comments"] == 1
        async with db.system_tx() as conn:
            assert await conn.fetchval(
                "select count(*) from audit.events where entity = 'platform.project_items' and entity_id = $1::uuid", iid) >= 3
    finally:
        async with db.system_tx() as conn:
            await conn.execute("delete from platform.project_items where code = 'DEC-TESTE-1'")
