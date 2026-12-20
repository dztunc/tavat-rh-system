"""Estudo escala × marketplace, prioridade 4: o marketplace é outro produto, ativado à parte com termos próprios."""

import pytest

from app import db

from .conftest import TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")
ALICE = "15881399803"   # admin do Tenant A
BASE = f"/tenants/{TENANT_A}/marketplace"


async def _alice(client) -> dict:
    r = await client.post("/auth/login", json={"cpf": ALICE, "password": "tavat123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _open_ids_a() -> set[str]:
    async with db.system_tx() as conn:
        return {str(r["id"]) for r in await conn.fetch(
            "select id from marketplace.opportunities where tenant_id = $1 and status = 'open' and work_date >= current_date",
            TENANT_A)}


async def test_marketplace_fora_do_plano(client):
    async with db.system_tx() as conn:
        assert not await conn.fetchval("select count(*) from billing.plans where features ? 'marketplace'")
        doc = await conn.fetchrow("select version, body_md from platform.legal_documents where kind = 'marketplace' "
                                  "order by published_at desc limit 1")
    assert doc and "## 4." in doc["body_md"] and "não tem mensalidade" in doc["body_md"].lower()


async def test_ativar_e_desativar(client, h):
    alice = await _alice(client)
    try:
        st = (await client.get(BASE, headers=h("rh_a"))).json()
        assert st["active"] and not st["can_manage"] and st["terms"]["version"]
        assert (await client.get(BASE, headers=h("colab_a"))).status_code == 403
        assert (await client.post(f"{BASE}/deactivate", headers=h("rh_a"))).status_code == 403

        # Desativado: nada novo é publicado e as vagas abertas da empresa saem do feed
        ids = await _open_ids_a()
        st = (await client.post(f"{BASE}/deactivate", headers=alice)).json()
        assert not st["active"] and st["deactivated_at"]
        r = await client.post(f"/tenants/{TENANT_A}/opportunities", headers=h("rh_a"), json={
            "title": "Não deve publicar", "area_id": 1, "work_date": "2027-02-10", "start_time": "10:00",
            "end_time": "16:00", "daily_rate": 150, "city": "Goiânia", "state": "GO"})
        assert r.status_code == 403 and "ativado" in r.text
        feed = {f["opportunity_id"] for f in (await client.get("/me/opportunities", headers=h("pro"))).json()}
        assert not (feed & ids)

        # Ativar pede a versão vigente dos termos e registra o aceite de quem ativou
        bad = await client.post(f"{BASE}/activate", headers=alice,
                                json={"document_id": "00000000-0000-0000-0000-000000000000"})
        assert bad.status_code == 409
        assert (await client.post(f"{BASE}/activate", headers=h("rh_a"),
                                  json={"document_id": st["terms"]["id"]})).status_code == 403
        st = (await client.post(f"{BASE}/activate", headers=alice, json={"document_id": st["terms"]["id"]})).json()
        assert st["active"] and st["activated_by"] and not st["terms_outdated"]
        async with db.system_tx() as conn:
            assert await conn.fetchval(
                """select count(*) from identity.legal_acceptances a join identity.user_profiles u on u.user_id = a.user_id
                   where u.cpf = $1 and a.document_id = $2::uuid""", ALICE, st["terms"]["id"])

        # Os termos do marketplace não entram no aceite do login
        me = (await client.get("/me", headers=h("rh_a"))).json()
        assert all(p["kind"] != "marketplace" for p in me.get("pending_legal", []))
    finally:
        async with db.system_tx() as conn:
            await conn.execute("update marketplace.activations set deactivated_at = null, deactivated_by = null "
                               "where tenant_id = $1", TENANT_A)
