"""Marketplace: feed, bloqueio do próprio empregador (pelo CPF), candidatura, contratação e avaliação."""

import pytest

from app import db

from .conftest import TENANT_A, TENANT_B

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_feed_hides_own_employer(client, h):
    r = await client.get("/me/opportunities", headers=h("pro"))
    assert r.status_code == 200, r.text
    tenants = {o["tenant_name"] if "tenant_name" in o else o.get("company") for o in r.json()}
    titles = {o["title"] for o in r.json()}
    assert "Vendedora para sábado" in titles          # Tenant A: liberado
    assert "Atendente para domingo" not in titles     # Tenant B: é o empregador dela (CLT)
    assert tenants


async def test_cannot_apply_to_own_employer(client, h):
    rows = (await client.get(f"/tenants/{TENANT_B}/opportunities", headers=h("rh_b"))).json()
    opp = next(o for o in rows if o["title"] == "Atendente para domingo")
    r = await client.post(f"/opportunities/{opp['id']}/apply", json={}, headers=h("pro"))
    assert r.status_code in (403, 404, 409), r.text


async def test_full_cycle(client, h):
    rows = (await client.get(f"/tenants/{TENANT_A}/opportunities", headers=h("rh_a"))).json()
    opp = next(o for o in rows if o["title"] == "Vendedora para sábado")
    # a vaga do seed é reaproveitada: desfaz a candidatura (e o trabalho) de uma execução anterior
    async with db.system_tx() as conn:
        await conn.execute("delete from engagements.engagements where opportunity_id = $1::uuid", opp["id"])
        await conn.execute("delete from marketplace.applications where opportunity_id = $1::uuid", opp["id"])

    # A empresa vê a profissional como candidata compatível, sem dados pessoais completos
    d = (await client.get(f"/tenants/{TENANT_A}/opportunities/{opp['id']}", headers=h("rh_a"))).json()
    assert any(c.get("display_name", "").startswith("Paula") for c in d["candidates"]), d["candidates"]
    assert all("cpf" not in c for c in d["candidates"])

    r = await client.post(f"/opportunities/{opp['id']}/apply", json={"message": "Posso ir!"}, headers=h("pro"))
    assert r.status_code == 201, r.text
    again = await client.post(f"/opportunities/{opp['id']}/apply", json={}, headers=h("pro"))
    assert again.status_code == 409

    # Outra empresa não enxerga a vaga nem a candidatura
    other = await client.get(f"/tenants/{TENANT_A}/opportunities/{opp['id']}", headers=h("rh_b"))
    assert other.status_code == 403

    d = (await client.get(f"/tenants/{TENANT_A}/opportunities/{opp['id']}", headers=h("rh_a"))).json()
    app = next(a for a in d["applicants"] if a["status"] == "applied")
    r = await client.post(f"/tenants/{TENANT_A}/applications/{app['application_id']}", json={"decision": "accept"},
                          headers=h("rh_a"))
    assert r.status_code == 200, r.text
    eng = r.json()["engagement_id"]

    mine = (await client.get("/me/engagements", headers=h("pro"))).json()
    assert any(e["engagement_id"] == eng for e in mine), mine

    # Concluir exige a chegada registrada; a vaga do seed é no futuro, então a chegada entra direto no banco
    # (a janela de chegada é testada em test_checkin_reserva.py).
    early = await client.post(f"/tenants/{TENANT_A}/engagements/{eng}", json={"action": "complete"}, headers=h("rh_a"))
    assert early.status_code == 409, early.text
    async with db.system_tx() as conn:
        await conn.execute("update engagements.engagements set status = 'checked_in', check_in_at = now(), "
                           "check_in_method = 'company' where id = $1::uuid", eng)
    r = await client.post(f"/tenants/{TENANT_A}/engagements/{eng}", json={"action": "complete"}, headers=h("rh_a"))
    assert r.status_code == 200, r.text
    r = await client.post(f"/tenants/{TENANT_A}/engagements/{eng}", json={"action": "review", "rating": 5},
                          headers=h("rh_a"))
    assert r.status_code == 200, r.text
    prof = (await client.get("/me/professional", headers=h("pro"))).json()["profile"]
    assert prof["jobs_done"] >= 1 and prof["avg_rating"] == 5.0


async def test_employee_cannot_manage_opportunities(client, h):
    r = await client.get(f"/tenants/{TENANT_A}/opportunities", headers=h("colab_a"))
    assert r.status_code == 403
