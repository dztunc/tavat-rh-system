"""Backoffice Tavat: só a equipe Tavat entra; vê agregados, não dados pessoais de colaboradores."""

import pytest

from app import db

from . import fresh
from .conftest import TENANT_B

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_only_tavat(client, h):
    for who in ("rh_a", "gerente_a", "colab_a", "pro"):
        assert (await client.get("/admin/tenants", headers=h(who))).status_code == 403
    r = await client.get("/admin/me", headers=h("tavat"))
    assert r.json()["role"] == "owner" and "staff.manage" in r.json()["permissions"]


async def test_tenants_and_overview(client, h):
    rows = (await client.get("/admin/tenants", headers=h("tavat"))).json()
    a = next(t for t in rows if t["slug"] == "exemplo-a")
    assert a["employees"] >= 9 and a["plan"] == "business"
    ov = (await client.get("/admin/overview", headers=h("tavat"))).json()
    assert ov["tenants"] >= 2 and ov["active_professionals"] >= 1


async def test_backoffice_cannot_read_employees(client, h):
    r = await client.get(f"/tenants/{TENANT_B}/employees", headers=h("tavat"))
    assert r.status_code in (403, 404) or r.json().get("items") == []


async def test_create_tenant_and_subscription(client, h):
    admin_cpf = fresh.cpf()
    r = await client.post("/admin/tenants", headers=h("tavat"), json={
        "name": "Cliente Backoffice", "cnpj": fresh.cnpj(masked=True), "city": "Goiânia", "state": "GO",
        "admin_cpf": admin_cpf, "admin_name": "Nina Ferreira", "plan_id": "starter", "seats": 30})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["admin"] == "activation_code" and len(body["code"]) == 6
    tid = body["tenant_id"]
    r = await client.put(f"/admin/tenants/{tid}/subscription", headers=h("tavat"),
                         json={"plan_id": "business", "status": "active", "seats": 40})
    assert r.status_code == 200, r.text
    r = await client.patch(f"/admin/tenants/{tid}", headers=h("tavat"), json={"status": "suspended"})
    assert r.status_code == 200
    # O cliente ativa a conta com o código do backoffice e vira administrador da empresa
    r = await client.post("/auth/activate", json={"cpf": admin_cpf, "code": body["code"], "password": "senhaforte1"})
    assert r.status_code == 200, r.text


async def test_plans_catalog_and_edit(client, h):
    rows = (await client.get("/admin/plans", headers=h("tavat"))).json()
    ids = [p["id"] for p in rows]
    assert ids[:2] == ["demo-48h", "poc-30d"] and len(ids) >= 5
    demo = rows[0]
    assert demo["max_employees"] == 20 and demo["duration_hours"] == 48
    pid = fresh.slug("teste")       # plano descartável: o catálogo real não acumula planos de teste
    new = {"id": pid, "name": "Plano de teste", "kind": "trial", "max_employees": 10,
           "duration_hours": 48, "features": {"escala": True, "planejamento": True}}
    try:
        await _plan_cycle(client, h, new)
    finally:
        async with db.system_tx() as conn:
            await conn.execute("delete from billing.plans where id = $1", pid)


async def _plan_cycle(client, h, new):
    pid = new["id"]
    assert (await client.post("/admin/plans", headers=h("tavat"), json=new)).status_code == 201
    assert (await client.post("/admin/plans", headers=h("tavat"), json=new)).status_code == 409   # id repetido
    assert (await client.post("/admin/plans", headers=h("rh_a"), json={**new, "id": "x-1"})).status_code == 403
    bad = await client.post("/admin/plans", headers=h("tavat"), json={**new, "id": "demo-x", "duration_hours": None})
    assert bad.status_code == 422
    r = await client.put(f"/admin/plans/{pid}", headers=h("tavat"), json={**new, "max_employees": 12})
    assert r.status_code == 200
    public = (await client.get("/onboarding/plans")).json()
    assert "poc-30d" not in [p["id"] for p in public]       # POC não é pública


async def test_demo_limit_enforced(client, h):
    """Empresa numa demonstração de 10 pessoas não importa a 11ª pessoa."""
    plan = {"id": "demo-10", "name": "Demonstração 10 pessoas", "kind": "trial", "max_employees": 10,
            "duration_hours": 48, "features": {"escala": True, "planejamento": True}}
    assert (await client.put("/admin/plans/demo-10", headers=h("tavat"), json=plan)).status_code == 200
    admin_cpf = fresh.cpf()
    r = await client.post("/admin/tenants", headers=h("tavat"), json={
        "name": "Demo Limite", "cnpj": fresh.cnpj(masked=True), "admin_cpf": admin_cpf,
        "admin_name": "Gestora Demo", "plan_id": "demo-10"})
    assert r.status_code == 201, r.text
    tid, code = r.json()["tenant_id"], r.json()["code"]
    s = await client.post("/auth/activate", json={"cpf": admin_cpf, "code": code, "password": "senhaforte1"})
    assert s.status_code == 200, s.text
    tok = {"Authorization": f"Bearer {s.json()['access_token']}"}
    ent = (await client.get(f"/tenants/{tid}/entitlements", headers=tok)).json()
    assert ent["plan_id"] == "demo-10" and ent["max_employees"] == 10 and ent["ends_at"] and not ent["expired"]

    cpfs = ["25276018987", "55597971115", "47104974601", "50752917080", "34236671255", "76842684650",
            "56321223360", "07924402691", "85995289047", "62819482112", "99351819019"]
    ok = ("cpf;nome\n" + "\n".join(f"{c};Pessoa {i}" for i, c in enumerate(cpfs[:10]))).encode()
    r = await client.post(f"/tenants/{tid}/employees/import", headers=tok, files={"file": ("p.csv", ok, "text/csv")})
    assert r.status_code == 200 and r.json()["created"] == 10 and not r.json()["errors"], r.text
    # Reimportar as mesmas 10 continua funcionando (atualização não conta como pessoa nova)
    r = await client.post(f"/tenants/{tid}/employees/import", headers=tok, files={"file": ("p.csv", ok, "text/csv")})
    assert r.status_code == 200, r.text
    more = ("cpf;nome\n" + f"{cpfs[10]};Pessoa 11").encode()
    r = await client.post(f"/tenants/{tid}/employees/import", headers=tok, files={"file": ("p.csv", more, "text/csv")})
    assert r.status_code == 402 and "10 pessoas" in r.json()["detail"], r.text


async def test_activity_has_no_personal_data(client, h):
    for who in ("rh_a", "pro"):
        assert (await client.get("/admin/activity", headers=h(who))).status_code == 403
    rows = (await client.get("/admin/activity?limit=100", headers=h("tavat"))).json()
    assert rows and {"at", "tenant_name", "entity", "action", "n", "detail", "tavat_actor"} <= rows[0].keys()
    emp = [r for r in rows if r["entity"] == "workforce.employees"]
    assert emp and all(r["detail"] is None for r in emp)          # nunca nome/CPF de colaborador
    text = str(rows)
    for name in ("Carla", "52601815906", "Renata"):
        assert name not in text


async def test_opportunities_staff_and_extend(client, h):
    ops = (await client.get("/admin/opportunities", headers=h("tavat"))).json()
    assert any(o["title"] == "Vendedora para sábado" for o in ops)
    staff = (await client.get("/admin/staff", headers=h("tavat"))).json()
    assert any(s["role"] == "owner" for s in staff)

    r = await client.post("/admin/tenants", headers=h("tavat"), json={
        "name": "Demo Prorrogável", "cnpj": "11.222.333/0001-81", "admin_cpf": "39053344705",
        "admin_name": "Ana Demo", "plan_id": "demo-48h"})
    assert r.status_code == 201, r.text
    tid = r.json()["tenant_id"]
    row = next(t for t in (await client.get("/admin/tenants", headers=h("tavat"))).json() if t["tenant_id"] == tid)
    r = await client.post(f"/admin/tenants/{tid}/extend", headers=h("tavat"), json={"hours": 48})
    assert r.status_code == 200, r.text
    assert r.json()["ends_at"] > row["ends_at"]
    assert (await client.post(f"/admin/tenants/{tid}/extend", headers=h("rh_a"), json={"hours": 48})).status_code == 403
    # sem chave do Claude o assistente responde 503, e só a equipe Tavat chega até ele
    assert (await client.get("/admin/assistant/status", headers=h("tavat"))).json() == {"enabled": False}
    assert (await client.post("/admin/assistant", headers=h("rh_a"), json={"messages": [{"role": "user", "text": "oi"}]})).status_code == 403
    assert (await client.post("/admin/assistant", headers=h("tavat"), json={"messages": [{"role": "user", "text": "oi"}]})).status_code == 503
