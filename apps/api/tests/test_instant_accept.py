"""Fase 2: aceite imediato (modelo Uber) com ondas, trava da vaga, desfazer em 5 minutos e sem dois trabalhos no
mesmo horário."""

from datetime import date, timedelta

import pytest

from app import db, waves

from .conftest import TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")
PAULA = "c0000000-0000-0000-0000-00000000000a"


async def new_opp(client, h, area, day, start="10:00", end="16:00", **extra):
    r = await client.post(f"/tenants/{TENANT_A}/opportunities", headers=h("rh_a"), json={
        "title": "Teste aceite imediato", "area_id": area, "work_date": str(day), "start_time": start, "end_time": end,
        "daily_rate": 150, "city": "Goiânia", "state": "GO", **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def test_aceite_imediato(client, h):
    async with db.system_tx() as conn:
        area = await conn.fetchval("select area_id from professionals.profile_areas where user_id = $1::uuid limit 1", PAULA)
    day = date.today() + timedelta(days=4)
    created = []
    async with db.system_tx() as conn:
        # este teste cobre o aceite e o conflito de horário; o limite de recorrência tem teste próprio
        await conn.execute("update marketplace.rules set max_jobs_week = 7")
    try:
        out = await new_opp(client, h, area, day)
        opp = out["id"]
        created.append(opp)
        assert "notified" in out
        async with db.system_tx() as conn:
            mode = await conn.fetchval("select fill_mode from marketplace.opportunities where id = $1::uuid", opp)
            # Paula fora da primeira onda: a vaga ainda é exclusiva de outros
            await conn.execute("delete from marketplace.offers where opportunity_id = $1::uuid", opp)
        assert mode == "instant"
        r = await client.post(f"/opportunities/{opp}/apply", headers=h("pro"), json={})
        assert r.status_code == 409                     # aceite imediato não recebe candidatura
        r = await client.post(f"/opportunities/{opp}/accept", headers=h("pro"))
        assert r.status_code == 409 and "reservada" in r.json()["detail"]
        feed = (await client.get("/me/opportunities", headers=h("pro"))).json()
        assert all(f["opportunity_id"] != opp for f in feed)

        # agora Paula está na primeira onda: vê com a contagem de exclusividade e aceita
        async with db.system_tx() as conn:
            await conn.execute("""insert into marketplace.offers (opportunity_id, professional_id, tenant_id, wave)
                                  values ($1::uuid, $2::uuid, $3::uuid, 1)""", opp, PAULA, TENANT_A)
        feed = (await client.get("/me/opportunities", headers=h("pro"))).json()
        mine = next(f for f in feed if f["opportunity_id"] == opp)
        assert mine["fill_mode"] == "instant" and mine["offered"] and mine["exclusive_until"]
        r = await client.post(f"/opportunities/{opp}/accept", headers=h("pro"))
        assert r.status_code == 201, r.text
        eng = r.json()["engagement_id"]
        r = await client.post(f"/opportunities/{opp}/accept", headers=h("pro"))
        assert r.status_code == 409                     # vaga cheia (1 vaga)
        jobs = (await client.get("/me/engagements", headers=h("pro"))).json()
        assert next(j for j in jobs if j["engagement_id"] == eng)["undo_until"]
        async with db.system_tx() as conn:
            assert await conn.fetchval("select status from marketplace.opportunities where id = $1::uuid", opp) == "filled"

        # outra vaga no mesmo horário, já na onda aberta: Paula não pode pegar as duas
        out2 = await new_opp(client, h, area, day, "12:00", "18:00")
        created.append(out2["id"])
        async with db.system_tx() as conn:
            await conn.execute("update marketplace.opportunities set published_at = now() - interval '11 minutes' "
                               "where id = $1::uuid", out2["id"])
        r = await client.post(f"/opportunities/{out2['id']}/accept", headers=h("pro"))
        assert r.status_code == 409 and "horário" in r.json()["detail"]

        # desfaz dentro de 5 minutos: a vaga reabre; aceitar de novo a mesma vaga não pode
        r = await client.post(f"/me/engagements/{eng}/undo", headers=h("pro"))
        assert r.status_code == 200, r.text
        async with db.system_tx() as conn:
            assert await conn.fetchval("select status from marketplace.opportunities where id = $1::uuid", opp) == "open"
            assert await conn.fetchval("select cancelled_by from engagements.engagements where id = $1::uuid", eng) \
                == "professional"
        r = await client.post(f"/opportunities/{opp}/accept", headers=h("pro"))
        assert r.status_code == 409

        # depois de desfazer, a vaga do mesmo horário fica livre; aceita e passa do prazo de desfazer
        r = await client.post(f"/opportunities/{out2['id']}/accept", headers=h("pro"))
        assert r.status_code == 201, r.text
        eng2 = r.json()["engagement_id"]
        async with db.system_tx() as conn:
            await conn.execute("update engagements.engagements set created_at = now() - interval '6 minutes' "
                               "where id = $1::uuid", eng2)
        r = await client.post(f"/me/engagements/{eng2}/undo", headers=h("pro"))
        assert r.status_code == 409 and "5 minutos" in r.json()["detail"]

        # segunda onda não repete quem já recebeu a oferta
        assert await waves.second(opp) >= 0
        async with db.system_tx() as conn:
            assert await conn.fetchval("select count(*) from marketplace.offers where opportunity_id = $1::uuid "
                                       "and professional_id = $2::uuid", opp, PAULA) == 1
    finally:
        async with db.system_tx() as conn:
            await conn.execute("update marketplace.rules set max_jobs_week = 2")
            for o in created:
                await conn.execute("delete from engagements.engagements where opportunity_id = $1::uuid", o)
                await conn.execute("delete from marketplace.applications where opportunity_id = $1::uuid", o)
                await conn.execute("delete from marketplace.opportunities where id = $1::uuid", o)
                await conn.execute("delete from notification.inbox where data ->> 'opportunity_id' = $1", o)


async def test_recusar_oferta(client, h):
    async with db.system_tx() as conn:
        area = await conn.fetchval("select area_id from professionals.profile_areas where user_id = $1::uuid limit 1", PAULA)
    out = await new_opp(client, h, area, date.today() + timedelta(days=5))
    opp = out["id"]
    try:
        async with db.system_tx() as conn:
            await conn.execute("""insert into marketplace.offers (opportunity_id, professional_id, tenant_id, wave)
                                  values ($1::uuid, $2::uuid, $3::uuid, 1) on conflict do nothing""", opp, PAULA, TENANT_A)
        assert (await client.post(f"/opportunities/{opp}/decline", headers=h("pro"))).status_code == 200
        feed = (await client.get("/me/opportunities", headers=h("pro"))).json()
        assert all(f["opportunity_id"] != opp for f in feed)
        r = await client.post(f"/opportunities/{opp}/accept", headers=h("pro"))
        assert r.status_code == 409
    finally:
        async with db.system_tx() as conn:
            await conn.execute("delete from marketplace.opportunities where id = $1::uuid", opp)
            await conn.execute("delete from notification.inbox where data ->> 'opportunity_id' = $1", opp)
