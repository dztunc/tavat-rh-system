"""Fase 2: sino de avisos, push (simulado sem chaves VAPID), preferências e lembretes de trabalho."""

from datetime import date, timedelta

import pytest

from app import db
from app.worker import engagement_reminders, send_push

from .conftest import TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")
PAULA = "c0000000-0000-0000-0000-00000000000a"
ENDPOINT = "https://push.exemplo.test/sub/teste-paula"


async def kinds(user_id: str, since) -> list[str]:
    async with db.system_tx() as conn:
        rows = await conn.fetch("select kind from notification.inbox where user_id = $1::uuid and created_at >= $2",
                                user_id, since)
    return [r["kind"] for r in rows]


async def test_preferencias_e_push(client, h):
    p = (await client.get("/me/notification-preferences", headers=h("pro"))).json()
    assert p["push"] is True
    r = await client.put("/me/notification-preferences", headers=h("pro"), json={"push": True, "quiet_start": "22:00"})
    assert r.status_code == 422                     # silêncio precisa de começo e fim
    assert (await client.get("/push/config")).json()["enabled"] is False   # testes sem chaves: simulado

    r = await client.post("/me/push/subscriptions", headers=h("pro"),
                          json={"endpoint": ENDPOINT, "keys": {"p256dh": "B" * 87, "auth": "A" * 22}})
    assert r.status_code == 201
    r = await client.post("/me/push/subscriptions", headers=h("pro"), json={"endpoint": "http://inseguro", "keys": {
        "p256dh": "B" * 87, "auth": "A" * 22}})
    assert r.status_code == 422
    try:
        assert (await client.post("/me/push/test", headers=h("pro"))).status_code == 200
        lst = (await client.get("/me/notifications", headers=h("pro"))).json()
        n = lst["items"][0]
        assert n["kind"] == "push_test" and n["read_at"] is None and lst["unread"] >= 1
        assert await send_push({}, n["id"]) == "1 aparelho(s)"        # simulado: conta o aparelho
        assert await send_push({}, n["id"]) == "já enviado ou lido"

        # outra pessoa não vê nem marca o aviso de Paula
        other = (await client.get("/me/notifications", headers=h("rh_a"))).json()
        assert all(i["id"] != n["id"] for i in other["items"])
        await client.post("/me/notifications/read", headers=h("rh_a"), json={"ids": [n["id"]]})
        async with db.system_tx() as conn:
            assert await conn.fetchval("select read_at from notification.inbox where id = $1::uuid", n["id"]) is None
        r = await client.post("/me/notifications/read", headers=h("pro"), json={"all": True})
        assert r.json()["unread"] == 0

        # push desligado: o aviso fica só no sino
        await client.put("/me/notification-preferences", headers=h("pro"), json={"push": False})
        await client.post("/me/push/test", headers=h("pro"))
        last = (await client.get("/me/notifications?limit=1", headers=h("pro"))).json()["items"][0]
        assert await send_push({}, last["id"]) == "push desligado"
    finally:
        await client.put("/me/notification-preferences", headers=h("pro"), json={})
        await client.post("/me/push/unsubscribe", headers=h("pro"), json={"endpoint": ENDPOINT})


async def test_avisos_do_marketplace_e_lembrete(client, h):
    async with db.system_tx() as conn:
        since = await conn.fetchval("select now()")
        area = await conn.fetchval("select area_id from professionals.profile_areas where user_id = $1::uuid limit 1", PAULA)
    r = await client.post(f"/tenants/{TENANT_A}/opportunities", headers=h("rh_a"), json={
        "title": "Teste de avisos", "area_id": area, "work_date": str(date.today() + timedelta(days=3)),
        "start_time": "10:00", "end_time": "16:00", "daily_rate": 140, "city": "Goiânia", "state": "GO",
        "fill_mode": "review"})
    assert r.status_code == 201, r.text
    opp = r.json()["id"]
    assert "notified" in r.json()
    try:
        r = await client.post(f"/opportunities/{opp}/apply", headers=h("pro"), json={})
        assert r.status_code == 201, r.text
        app_id = r.json()["id"]
        async with db.system_tx() as conn:
            rh_a = await conn.fetchval("select user_id from identity.user_profiles where cpf = '52601815906'")
        assert "application_new" in await kinds(str(rh_a), since)

        r = await client.post(f"/tenants/{TENANT_A}/applications/{app_id}", headers=h("rh_a"), json={"decision": "accept"})
        assert r.status_code == 200, r.text
        eng = r.json()["engagement_id"]
        assert "engagement_confirmed" in await kinds(PAULA, since)

        # o trabalho passa a começar daqui a 2 horas (hora de Brasília): sai o lembrete, uma vez só
        async with db.system_tx() as conn:
            local = await conn.fetchval("select (now() at time zone 'America/Sao_Paulo') + interval '2 hours'")
            # o fim também anda (o fim fixo das 16:00 ficaria antes do início a partir das 14:00)
            end = min(local + timedelta(hours=1), local.replace(hour=23, minute=59, second=0, microsecond=0))
            await conn.execute("update marketplace.opportunities set work_date = $2, start_time = $3, end_time = $4 "
                               "where id = $1::uuid", opp, local.date(), local.time().replace(microsecond=0),
                               end.time().replace(microsecond=0))
        await engagement_reminders({})
        await engagement_reminders({})
        assert (await kinds(PAULA, since)).count("engagement_reminder_2h") == 1

        r = await client.post(f"/tenants/{TENANT_A}/engagements/{eng}", headers=h("rh_a"), json={"action": "cancel"})
        assert r.status_code == 200
        assert "engagement_cancelled" in await kinds(PAULA, since)
    finally:
        async with db.system_tx() as conn:
            await conn.execute("delete from engagements.engagements where opportunity_id = $1::uuid", opp)
            await conn.execute("delete from marketplace.applications where opportunity_id = $1::uuid", opp)
            await conn.execute("delete from marketplace.opportunities where id = $1::uuid", opp)
            await conn.execute("delete from notification.inbox where created_at >= $1 and data ->> 'opportunity_id' = $2",
                               since, opp)
