"""Fase 2: chegada (check-in), falta, cancelamento simétrico e reserva paga.

Regras: docs/marketplace-regras.md (7 e 7.1) e docs/modelo-intermediacao.md (4.5 e 4.7), com os ajustes do anexo.
Os horários das vagas são de Brasília; os testes deslocam o início da vaga em relação a agora.
"""

from datetime import date, timedelta

import pytest
import pytest_asyncio

from app import db
from app.routers.marketplace import _fill_after_cancel

from .conftest import TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")
PAULA = "c0000000-0000-0000-0000-00000000000a"


async def _area():
    async with db.system_tx() as conn:
        return await conn.fetchval("select area_id from professionals.profile_areas where user_id = $1::uuid limit 1",
                                   PAULA)


async def _opp(client, h, day_offset=3, **extra):
    r = await client.post(f"/tenants/{TENANT_A}/opportunities", headers=h("rh_a"), json={
        "title": "Teste chegada e reserva", "area_id": await _area(),
        "work_date": str(date.today() + timedelta(days=day_offset)), "start_time": "10:00", "end_time": "16:00",
        "daily_rate": 150, "city": "Goiânia", "state": "GO", **extra})
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    async with db.system_tx() as conn:   # fora das ondas: qualquer compatível pode aceitar
        await conn.execute("update marketplace.opportunities set published_at = now() - interval '11 minutes' "
                           "where id = $1::uuid", oid)
    return oid


async def _starts_in(oid: str, minutes: int) -> None:
    """Põe o início da vaga a `minutes` de agora (pode ser negativo), com 1 h de duração."""
    async with db.system_tx() as conn:
        local = await conn.fetchval("select (now() + make_interval(mins => $1)) at time zone 'America/Sao_Paulo'", minutes)
        if local.hour >= 22:
            pytest.skip("perto da meia-noite em Brasília: a vaga de 1 h atravessaria o dia")
        await conn.execute(
            """update marketplace.opportunities set work_date = $2::date, start_time = $3::time, end_time = $4::time
               where id = $1::uuid""", oid, local.date(), local.time().replace(microsecond=0),
            (local + timedelta(hours=1)).time().replace(microsecond=0))


async def _accept(client, h, oid) -> str:
    r = await client.post(f"/opportunities/{oid}/accept", headers=h("pro"))
    assert r.status_code == 201, r.text
    eid = r.json()["engagement_id"]
    async with db.system_tx() as conn:   # passou o prazo de desfazer
        await conn.execute("update engagements.engagements set created_at = now() - interval '10 minutes' "
                           "where id = $1::uuid", eid)
    return eid


async def _cleanup(opps: list[str]) -> None:
    async with db.system_tx() as conn:
        await conn.execute("update marketplace.rules set max_jobs_week = 2")
        await conn.execute("update marketplace.activations set reserve_fee_pct = null where tenant_id = $1::uuid",
                           TENANT_A)
        for o in opps:
            await conn.execute("delete from marketplace.priority_holds where engagement_id in "
                               "(select id from engagements.engagements where opportunity_id = $1::uuid)", o)
            await conn.execute("delete from marketplace.reserves where opportunity_id = $1::uuid", o)
            await conn.execute("delete from reputation.reviews where engagement_id in "
                               "(select id from engagements.engagements where opportunity_id = $1::uuid)", o)
            await conn.execute("delete from engagements.engagements where opportunity_id = $1::uuid", o)
            await conn.execute("delete from marketplace.applications where opportunity_id = $1::uuid", o)
            await conn.execute("delete from marketplace.offers where opportunity_id = $1::uuid", o)
            await conn.execute("delete from marketplace.opportunities where id = $1::uuid", o)
            await conn.execute("delete from notification.inbox where data ->> 'opportunity_id' = $1", o)


@pytest_asyncio.fixture(loop_scope="session")
async def rules():
    async with db.system_tx() as conn:
        await conn.execute("update marketplace.rules set max_jobs_week = 7")   # os limites têm teste próprio
    opps: list[str] = []
    yield opps
    await _cleanup(opps)


async def test_chegada_por_codigo_e_por_localizacao(client, h, rules):
    oid = await _opp(client, h)
    rules.append(oid)
    eid = await _accept(client, h, oid)

    # cedo demais: a chegada abre 15 min antes do início
    await _starts_in(oid, 40)
    r = await client.post(f"/me/engagements/{eid}/check-in", headers=h("pro"), json={"code": "0000"})
    assert r.status_code == 409 and "abre" in r.json()["detail"]

    await _starts_in(oid, 5)
    detail = (await client.get(f"/tenants/{TENANT_A}/opportunities/{oid}", headers=h("rh_a"))).json()
    code = detail["opportunity"]["checkin_code"]
    assert code and len(code) == 4
    wrong = "0000" if code != "0000" else "1111"
    r = await client.post(f"/me/engagements/{eid}/check-in", headers=h("pro"), json={"code": wrong})
    assert r.status_code == 409 and "incorreto" in r.json()["detail"]
    # sem unidade, a vaga não tem localização para conferir: pede o código
    r = await client.post(f"/me/engagements/{eid}/check-in", headers=h("pro"), json={"lat": -16.68, "lng": -49.26})
    assert r.status_code == 409 and "código" in r.json()["detail"]
    r = await client.post(f"/me/engagements/{eid}/check-in", headers=h("pro"), json={"code": code})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "method": "code", "late": False}
    # o profissional não lê o código da vaga
    async with db.user_tx({"sub": PAULA, "role": "authenticated"}) as conn:
        assert await conn.fetchval("select count(*) from marketplace.checkin_codes where opportunity_id = $1::uuid",
                                   oid) == 0

    # saída pelo profissional, conclusão pela empresa: horas reais registradas
    assert (await client.post(f"/me/engagements/{eid}", headers=h("pro"), json={"action": "check_out"})).status_code == 200
    r = await client.post(f"/tenants/{TENANT_A}/engagements/{eid}", headers=h("rh_a"), json={"action": "complete"})
    assert r.status_code == 200, r.text
    async with db.system_tx() as conn:
        g = await conn.fetchrow("select status, check_in_method, worked_minutes, check_out_by "
                                "from engagements.engagements where id = $1::uuid", eid)
    assert g["status"] == "completed" and g["check_in_method"] == "code"
    assert g["worked_minutes"] is not None and g["check_out_by"] == "professional"

    # pela localização: vaga numa unidade com coordenadas, chegando com atraso
    async with db.system_tx() as conn:
        b = await conn.fetchrow("""select id, extensions.st_y(location::extensions.geometry) as lat,
                                          extensions.st_x(location::extensions.geometry) as lng
                                   from organization.branches where tenant_id = $1::uuid and location is not null
                                   limit 1""", TENANT_A)
    if b is None:
        pytest.skip("nenhuma unidade com localização no tenant A")
    oid2 = await _opp(client, h, branch_id=str(b["id"]))
    rules.append(oid2)
    eid2 = await _accept(client, h, oid2)
    await _starts_in(oid2, -20)
    r = await client.post(f"/me/engagements/{eid2}/check-in", headers=h("pro"),
                          json={"lat": b["lat"] + 0.01, "lng": b["lng"]})          # ~1,1 km
    assert r.status_code == 409 and "m do local" in r.json()["detail"]
    r = await client.post(f"/me/engagements/{eid2}/check-in", headers=h("pro"),
                          json={"lat": b["lat"] + 0.0005, "lng": b["lng"]})        # ~55 m
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "method": "geo", "late": True}


async def test_falta_e_prioridade_da_onda_1(client, h, rules):
    oid = await _opp(client, h)
    rules.append(oid)
    eid = await _accept(client, h, oid)

    # 10 min depois do início é atraso, não falta
    await _starts_in(oid, -10)
    r = await client.post(f"/tenants/{TENANT_A}/engagements/{eid}", headers=h("rh_a"), json={"action": "no_show"})
    assert r.status_code == 409 and "atraso" in r.json()["detail"]

    # 61 min sem chegada: a varredura registra a falta e tira a prioridade da onda 1
    await _starts_in(oid, -61)
    async with db.system_tx() as conn:
        kinds = [r["kind"] for r in await conn.fetch("select * from marketplace.sweep()") if str(r["id"]) == eid]
        g = await conn.fetchrow("select status, no_show_by from engagements.engagements where id = $1::uuid", eid)
        hold = await conn.fetchrow("select reason, until from marketplace.priority_holds where engagement_id = $1::uuid",
                                   eid)
    assert kinds == ["no_show"] and g["status"] == "no_show" and g["no_show_by"] == "system"
    assert hold["reason"] == "no_show"
    r = await client.post(f"/me/engagements/{eid}/check-in", headers=h("pro"), json={"code": "1234"})
    assert r.status_code == 409

    # vaga nova num sábado (Paula só atende fim de semana): ela não entra na onda 1, mas recebe na onda 2
    oid2 = await _opp(client, h, day_offset=(5 - date.today().weekday()) % 7 or 7)
    rules.append(oid2)
    async with db.system_tx() as conn:
        await conn.execute("delete from marketplace.offers where opportunity_id = $1::uuid", oid2)
        await conn.execute("update marketplace.opportunities set published_at = now() where id = $1::uuid", oid2)
    from app import waves
    await waves.start(oid2)
    async with db.system_tx() as conn:
        assert await conn.fetchval("select count(*) from marketplace.offers where opportunity_id = $1::uuid "
                                   "and professional_id = $2::uuid", oid2, PAULA) == 0
    await waves.second(oid2)
    async with db.system_tx() as conn:
        assert await conn.fetchval("select wave from marketplace.offers where opportunity_id = $1::uuid "
                                   "and professional_id = $2::uuid", oid2, PAULA) == 2
        att = await conn.fetchrow("select * from marketplace.attendance($1::uuid)", PAULA)
    assert att["no_shows_90d"] >= 1 and att["priority_until"] is not None


async def test_cancelamentos_simetricos(client, h, rules):
    # profissional cancela com mais de 24 h: sem consequência
    oid = await _opp(client, h, day_offset=4)
    rules.append(oid)
    eid = await _accept(client, h, oid)
    r = await client.post(f"/me/engagements/{eid}/cancel", headers=h("pro"), json={"reason": "Imprevisto"})
    assert r.status_code == 200, r.text
    assert r.json()["late"] is False
    async with db.system_tx() as conn:
        assert await conn.fetchval("select count(*) from marketplace.priority_holds where engagement_id = $1::uuid",
                                   eid) == 0
        assert await conn.fetchval("select status from marketplace.opportunities where id = $1::uuid", oid) == "open"

    # profissional cancela com menos de 24 h: perde a prioridade da onda 1 por 7 dias
    oid2 = await _opp(client, h, day_offset=4)
    rules.append(oid2)
    eid2 = await _accept(client, h, oid2)
    await _starts_in(oid2, 180)
    r = await client.post(f"/me/engagements/{eid2}/cancel", headers=h("pro"), json={})
    assert r.status_code == 200 and r.json()["late"] is True
    async with db.system_tx() as conn:
        days = await conn.fetchval("select extract(day from until - created_at) from marketplace.priority_holds "
                                   "where engagement_id = $1::uuid and reason = 'late_cancel'", eid2)
    assert days == 7

    # empresa cancela com menos de 24 h: deve 50% da diária ao profissional
    oid3 = await _opp(client, h, day_offset=4)
    rules.append(oid3)
    eid3 = await _accept(client, h, oid3)
    await _starts_in(oid3, 300)
    r = await client.post(f"/tenants/{TENANT_A}/engagements/{eid3}", headers=h("rh_a"), json={"action": "cancel"})
    assert r.status_code == 200 and r.json()["company_owes"] == 75.0

    # empresa dispensa quem chegou: deve a diária cheia
    oid4 = await _opp(client, h, day_offset=4)
    rules.append(oid4)
    eid4 = await _accept(client, h, oid4)
    await _starts_in(oid4, 5)
    r = await client.post(f"/tenants/{TENANT_A}/engagements/{eid4}", headers=h("rh_a"), json={"action": "check_in"})
    assert r.status_code == 200, r.text
    r = await client.post(f"/tenants/{TENANT_A}/engagements/{eid4}", headers=h("rh_a"), json={"action": "dismiss"})
    assert r.status_code == 200 and r.json()["company_owes"] == 150.0
    jobs = {j["engagement_id"]: j for j in (await client.get("/me/engagements", headers=h("pro"))).json()}
    assert jobs[eid4]["company_owes"] == 150.0 and jobs[eid3]["company_owes"] == 75.0


async def _main_engagement(oid: str) -> str:
    """Outro profissional (Rafaela, sem login de teste) com o posto principal, gravado direto no banco."""
    async with db.system_tx() as conn:
        pro = await conn.fetchval("select p.user_id from professionals.profiles p where p.user_id <> $1::uuid "
                                  "and p.status = 'active' limit 1", PAULA)
        await conn.execute("set local session_replication_role = replica")   # sem as travas de verificação
        app = await conn.fetchval(
            """insert into marketplace.applications (tenant_id, opportunity_id, professional_id, status, decided_at)
               values ($1::uuid, $2::uuid, $3, 'accepted', now()) returning id""", TENANT_A, oid, pro)
        eid = await conn.fetchval(
            """insert into engagements.engagements (tenant_id, opportunity_id, application_id, professional_id, agreed_rate)
               values ($1::uuid, $2::uuid, $3, $4, 150) returning id""", TENANT_A, oid, app, pro)
        await conn.execute("update marketplace.opportunities set status = 'filled' where id = $1::uuid", oid)
    return str(eid)


async def test_reserva_paga(client, h, rules):
    oid = await _opp(client, h, day_offset=2, reserve_slots=1)
    rules.append(oid)
    main = await _main_engagement(oid)

    # o percentual é por cliente (padrão 20%)
    r = await client.put(f"/admin/tenants/{TENANT_A}/marketplace", headers=h("tavat"), json={"reserve_fee_pct": 25})
    assert r.status_code == 200, r.text
    assert (await client.get(f"/admin/tenants/{TENANT_A}/marketplace", headers=h("tavat"))).json()["reserve_fee_pct"] == 25
    assert (await client.put(f"/admin/tenants/{TENANT_A}/marketplace", headers=h("rh_a"),
                             json={"reserve_fee_pct": 0})).status_code == 403
    feed = {f["opportunity_id"]: f for f in (await client.get("/me/reserves/feed", headers=h("pro"))).json()}
    assert feed[oid]["fee"] == 37.5 and feed[oid]["reserves_left"] == 1

    r = await client.post(f"/opportunities/{oid}/reserve", headers=h("pro"))
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert (await client.post(f"/opportunities/{oid}/reserve", headers=h("pro"))).status_code == 409
    assert all(f["opportunity_id"] != oid for f in (await client.get("/me/reserves/feed", headers=h("pro"))).json())
    detail = (await client.get(f"/tenants/{TENANT_A}/opportunities/{oid}", headers=h("rh_a"))).json()
    assert [x["status"] for x in detail["reserves"]] == ["reserved"]

    # a reserva bloqueia o horário da vaga: outro trabalho no mesmo horário não entra
    other = await _opp(client, h, day_offset=2)
    rules.append(other)
    r = await client.post(f"/opportunities/{other}/accept", headers=h("pro"))
    assert r.status_code == 409 and "horário" in r.json()["detail"]

    # sem posto livre, nada é acionado
    async with db.system_tx() as conn:
        assert await _fill_after_cancel(conn, oid) == "full"
        assert await conn.fetchval("select status from marketplace.reserves where id = $1::uuid", rid) == "reserved"

    # o principal sai; a reserva é acionada e tem 30 min para responder
    async with db.system_tx() as conn:
        await conn.execute("update engagements.engagements set status = 'cancelled', cancelled_by = 'professional' "
                           "where id = $1::uuid", main)
        assert await _fill_after_cancel(conn, oid) == "reserve"
    mine = {x["reserve_id"]: x for x in (await client.get("/me/reserves", headers=h("pro"))).json()}
    assert mine[rid]["status"] == "activation_pending" and mine[rid]["respond_until"]
    r = await client.post(f"/me/reserves/{rid}/respond", headers=h("pro"), json={"accept": True})
    assert r.status_code == 200, r.text
    eid = r.json()["engagement_id"]
    mine = {x["reserve_id"]: x for x in (await client.get("/me/reserves", headers=h("pro"))).json()}
    assert mine[rid]["status"] == "activated" and mine[rid]["fee_due"] == 37.5   # a reserva é paga mesmo acionada
    async with db.system_tx() as conn:
        assert await conn.fetchval("select status from engagements.engagements where id = $1::uuid", eid) == "confirmed"
        assert await conn.fetchval("select status from marketplace.opportunities where id = $1::uuid", oid) == "filled"


async def test_reserva_libera_expira_e_sem_resposta(client, h, rules):
    oid = await _opp(client, h, day_offset=6, reserve_slots=2)
    rules.append(oid)
    await _main_engagement(oid)
    rid = (await client.post(f"/opportunities/{oid}/reserve", headers=h("pro"))).json()["id"]

    # liberar só até 12 h antes
    await _starts_in(oid, 5 * 60)
    r = await client.post(f"/me/reserves/{rid}/release", headers=h("pro"))
    assert r.status_code == 409 and "12 h" in r.json()["detail"]

    # passou a hora limite (2 h antes) sem acionamento: termina e o valor é devido
    await _starts_in(oid, 90)
    async with db.system_tx() as conn:
        await conn.fetch("select * from marketplace.sweep()")
    mine = {x["reserve_id"]: x for x in (await client.get("/me/reserves", headers=h("pro"))).json()}
    assert mine[rid]["status"] == "expired" and mine[rid]["fee_due"] == 30.0

    # acionada e sem resposta em 30 min: termina sem valor, sem efeito no ranking
    oid2 = await _opp(client, h, day_offset=6, reserve_slots=1)
    rules.append(oid2)
    main2 = await _main_engagement(oid2)
    rid2 = (await client.post(f"/opportunities/{oid2}/reserve", headers=h("pro"))).json()["id"]
    async with db.system_tx() as conn:
        await conn.execute("update engagements.engagements set status = 'cancelled' where id = $1::uuid", main2)
        assert await _fill_after_cancel(conn, oid2) == "reserve"
        await conn.execute("update marketplace.reserves set activated_at = now() - interval '31 minutes' "
                           "where id = $1::uuid", rid2)
        kinds = [r["kind"] for r in await conn.fetch("select * from marketplace.sweep()") if str(r["id"]) == rid2]
        st = await conn.fetchval("select status from marketplace.reserves where id = $1::uuid", rid2)
        holds = await conn.fetchval("select count(*) from marketplace.priority_holds where professional_id = $1::uuid "
                                    "and created_at > now() - interval '1 minute'", PAULA)
    assert kinds == ["reserve_unanswered"] and st == "declined" and holds == 0
    mine = {x["reserve_id"]: x for x in (await client.get("/me/reserves", headers=h("pro"))).json()}
    assert mine[rid2]["fee_due"] == 0
