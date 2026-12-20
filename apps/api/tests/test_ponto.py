"""Ponto dos colaboradores: controle de presença comparado com a escala (não é ponto oficial)."""
from datetime import date, datetime, time, timedelta

import asyncpg
import pytest
import pytest_asyncio

from app import attendance as att
from app import db

from .conftest import TENANT_A

SITE = (-16.6869, -49.2648)          # Loja Goiânia, unidade da equipe da Carla (colab_a)
FAR = (-16.7200, -49.3000)           # uns 5 km dali


def _p(kind, hh, mm, d=date(2026, 12, 14)):
    return {"id": f"{kind}{hh}{mm}", "kind": kind, "punched_at": datetime.combine(d, time(hh, mm), tzinfo=att.TZ),
            "source": "app", "status": "ok", "receipt": "X"}


# ---------------------------------------------------------------- cálculo
def test_dia_no_horario_atraso_e_tempo_a_mais():
    plan = att.Planned("work", time(8, 0), time(17, 0), 60)           # 8 h previstas
    later = datetime(2026, 12, 20, 12, tzinfo=att.TZ)
    ok = att.summarize(date(2026, 12, 14), plan, [_p("in", 8, 3), _p("break_start", 12, 0), _p("break_end", 13, 0),
                                                  _p("out", 17, 2)], 0, 5, later)
    assert ok.status == "ok" and ok.worked_min == 479 and ok.break_min == 60
    late = att.summarize(date(2026, 12, 14), plan, [_p("in", 8, 20), _p("out", 18, 30)], 0, 5, later)
    assert "late" in late.flags and late.late_min == 20
    assert "extra" in late.flags and late.extra_min == 610 - 480
    early = att.summarize(date(2026, 12, 14), plan, [_p("in", 8, 0), _p("out", 15, 0)], 0, 5, later)
    assert early.status == "early" and early.early_min == 120


def test_falta_sem_saida_e_fora_da_escala():
    plan = att.Planned("work", time(8, 0), time(17, 0), 60)
    later = datetime(2026, 12, 20, 12, tzinfo=att.TZ)
    assert att.summarize(date(2026, 12, 14), plan, [], 0, 5, later).status == "absent"
    assert att.summarize(date(2026, 12, 14), plan, [_p("in", 8, 0)], 0, 5, later).status == "incomplete"
    folga = att.summarize(date(2026, 12, 14), att.Planned("off"), [_p("in", 9, 0), _p("out", 12, 0)], 0, 5, later)
    assert folga.status == "unplanned" and folga.worked_min == 180
    hoje_cedo = datetime(2026, 12, 14, 7, 0, tzinfo=att.TZ)
    assert att.summarize(date(2026, 12, 14), plan, [], 0, 5, hoje_cedo).status == "ok"   # ainda não começou
    hoje_tarde = datetime(2026, 12, 14, 8, 30, tzinfo=att.TZ)
    assert att.summarize(date(2026, 12, 14), plan, [], 0, 5, hoje_tarde).status == "missing"


# ---------------------------------------------------------------- fluxo
async def _reset():
    async with db.system_tx() as conn:
        await conn.execute("set local session_replication_role = replica")   # o gatilho impede apagar marcações
        emp = await conn.fetchval("select id from workforce.employees where tenant_id = $1 and cpf = '18609139034'", TENANT_A)
        await conn.execute("update attendance.punches set superseded_by = null, adjustment_id = null where employee_id = $1", emp)
        await conn.execute("update attendance.adjustments set created_punch = null, punch_id = null where employee_id = $1", emp)
        await conn.execute("delete from attendance.punches where employee_id = $1", emp)
        await conn.execute("delete from attendance.adjustments where employee_id = $1", emp)
        await conn.execute("delete from attendance.mirror_signatures where employee_id = $1", emp)
        await conn.execute("delete from workforce.absences where employee_id = $1 and note = 'Falta sem marcação de ponto'", emp)
        await conn.execute("delete from attendance.settings where tenant_id = $1", TENANT_A)
        return emp


@pytest_asyncio.fixture(loop_scope="session")
async def carla():
    emp = await _reset()
    yield emp
    await _reset()


async def _age(emp, minutes=2):
    """Afasta as marcações no tempo, para passar a trava de 1 minuto entre marcações."""
    async with db.system_tx() as conn:
        await conn.execute("set local session_replication_role = replica")
        await conn.execute("update attendance.punches set punched_at = punched_at - make_interval(mins => $2) "
                           "where employee_id = $1", emp, minutes)


@pytest.mark.asyncio(loop_scope="session")
async def test_marcacao_raio_pendencia_e_aprovacao(client, h, carla):
    me = (await client.get("/me/attendance", headers=h("colab_a"))).json()
    assert not any(x["tenant_id"] == TENANT_A for x in me)                       # desligado por padrão
    r = await client.post(f"/me/attendance/{TENANT_A}/punch", json={"kind": "in"}, headers=h("colab_a"))
    assert r.status_code == 409 and "não está ligado" in r.json()["detail"]

    assert (await client.put(f"/tenants/{TENANT_A}/attendance/settings", headers=h("gerente_a"),
                             json={"enabled": True})).status_code == 403          # gerente não liga
    r = await client.put(f"/tenants/{TENANT_A}/attendance/settings", headers=h("rh_a"),
                         json={"enabled": True, "radius_m": 200, "tolerance_min": 5})
    assert r.status_code == 200, r.text

    r = await client.post(f"/me/attendance/{TENANT_A}/punch", headers=h("colab_a"),
                          json={"kind": "in", "lat": SITE[0], "lng": SITE[1], "accuracy": 12})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["status"] == "ok" and p["distance_m"] == 0 and len(p["receipt"]["code"]) == 10
    assert p["receipt"]["branch"] == "Loja Goiânia"

    again = await client.post(f"/me/attendance/{TENANT_A}/punch", headers=h("colab_a"),
                              json={"kind": "break_start", "lat": SITE[0], "lng": SITE[1]})
    assert again.status_code == 409 and "acabou de marcar" in again.json()["detail"]
    await _age(carla)
    wrong = await client.post(f"/me/attendance/{TENANT_A}/punch", headers=h("colab_a"), json={"kind": "break_end"})
    assert wrong.status_code == 409 and "fora de ordem" in wrong.json()["detail"]

    far = await client.post(f"/me/attendance/{TENANT_A}/punch", headers=h("colab_a"),
                            json={"kind": "out", "lat": FAR[0], "lng": FAR[1]})
    assert far.status_code == 201 and far.json()["status"] == "pending" and far.json()["distance_m"] > 4000

    me = (await client.get("/me/attendance", headers=h("colab_a"))).json()
    mine = next(x for x in me if x["tenant_id"] == TENANT_A)
    assert [x["kind"] for x in mine["punches"]] == ["in", "out"] and mine["next"] == ["in"]

    pend = (await client.get(f"/tenants/{TENANT_A}/attendance/pending", headers=h("gerente_a"))).json()
    item = next(x for x in pend["punches"] if x["id"] == far.json()["id"])
    assert item["reason"] == "fora do raio da unidade"
    # a própria pessoa não decide o próprio ponto (nem tem papel para isso)
    no = await client.post(f"/tenants/{TENANT_A}/attendance/punches/{item['id']}/decide", headers=h("colab_a"),
                           json={"approve": True})
    assert no.status_code == 403
    ok = await client.post(f"/tenants/{TENANT_A}/attendance/punches/{item['id']}/decide", headers=h("gerente_a"),
                           json={"approve": True, "note": "Saiu pela outra loja"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"

    # outra empresa não vê nada
    assert (await client.get(f"/tenants/{TENANT_A}/attendance/pending", headers=h("rh_b"))).status_code == 403

    # a marcação original não pode ser apagada nem ter a hora trocada
    async with db.system_tx() as conn:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("delete from attendance.punches where id = $1::uuid", p["id"])
    async with db.system_tx() as conn:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("update attendance.punches set punched_at = now() - interval '3 hours' where id = $1::uuid", p["id"])


@pytest.mark.asyncio(loop_scope="session")
async def test_ajuste_relatorio_espelho_e_exportacao(client, h, carla):
    await client.put(f"/tenants/{TENANT_A}/attendance/settings", headers=h("rh_a"), json={"enabled": True})
    r = await client.post(f"/me/attendance/{TENANT_A}/punch", headers=h("colab_a"),
                          json={"kind": "in", "lat": SITE[0], "lng": SITE[1]})
    assert r.status_code == 201, r.text
    first = r.json()["id"]
    today = date.today()
    yday = today - timedelta(days=1)

    # pedido de ajuste: esqueceu a entrada ontem, e corrige a de hoje
    a1 = await client.post(f"/me/attendance/{TENANT_A}/adjustments", headers=h("colab_a"), json={
        "work_date": yday.isoformat(), "kind": "in", "time": "08:00", "reason": "Esqueci de marcar na chegada"})
    assert a1.status_code == 201, a1.text
    dup = await client.post(f"/me/attendance/{TENANT_A}/adjustments", headers=h("colab_a"), json={
        "work_date": yday.isoformat(), "kind": "in", "time": "08:05", "reason": "De novo o mesmo pedido"})
    assert dup.status_code == 409
    a2 = await client.post(f"/me/attendance/{TENANT_A}/adjustments", headers=h("colab_a"), json={
        "work_date": today.isoformat(), "kind": "in", "time": "07:58", "reason": "O app demorou a abrir", "punch_id": first})
    assert a2.status_code == 201, a2.text
    future = await client.post(f"/me/attendance/{TENANT_A}/adjustments", headers=h("colab_a"), json={
        "work_date": (today + timedelta(days=1)).isoformat(), "kind": "in", "time": "08:00", "reason": "Ainda não aconteceu"})
    assert future.status_code == 409

    pend = (await client.get(f"/tenants/{TENANT_A}/attendance/pending", headers=h("gerente_a"))).json()
    assert {a1.json()["id"], a2.json()["id"]} <= {x["id"] for x in pend["adjustments"]}
    for aid, ok in ((a1.json()["id"], True), (a2.json()["id"], True)):
        r = await client.post(f"/tenants/{TENANT_A}/attendance/adjustments/{aid}/decide", headers=h("gerente_a"),
                              json={"approve": ok})
        assert r.status_code == 200, r.text

    async with db.system_tx() as conn:
        rows = await conn.fetch("select id, source, superseded_by from attendance.punches where employee_id = $1 "
                                "order by created_at", carla)
    orig = next(x for x in rows if str(x["id"]) == first)
    assert orig["superseded_by"] is not None                       # a original continua lá, marcada como substituída
    assert sum(1 for x in rows if x["source"] == "adjustment") == 2

    # relatório do gerente: a Carla aparece, com a entrada corrigida de hoje
    rep = await client.get(f"/tenants/{TENANT_A}/attendance/report", headers=h("gerente_a"),
                           params={"start": yday.isoformat(), "end": today.isoformat()})
    assert rep.status_code == 200, rep.text
    carla_row = next(e for e in rep.json()["employees"] if e["employee_id"] == str(carla))
    hoje = next(d for d in carla_row["days"] if d["date"] == today.isoformat())
    assert hoje["first_in"] == "07:58" and [p["source"] for p in hoje["punches"]] == ["adjustment"]
    assert rep.json()["can_register_absence"] is False             # gerente sugere, quem registra é o RH

    # espelho do mês: assina, e um ajuste novo pede nova assinatura
    month = today.strftime("%Y-%m")
    m = (await client.get(f"/me/attendance/{TENANT_A}/mirror", headers=h("colab_a"), params={"month": month})).json()
    assert m["signed_at"] is None and "Não substitui" in m["notice"]
    s = await client.post(f"/me/attendance/{TENANT_A}/mirror/sign", headers=h("colab_a"), json={"month": month})
    assert s.status_code == 201 and len(s.json()["digest"]) == 64
    m = (await client.get(f"/tenants/{TENANT_A}/attendance/employees/{carla}/mirror", headers=h("gerente_a"),
                          params={"month": month})).json()
    assert m["signed_at"] and m["changed_since_signature"] is False

    # exportação para a folha: só RH/admin
    assert (await client.get(f"/tenants/{TENANT_A}/attendance/export.csv", headers=h("gerente_a"),
                             params={"month": month})).status_code == 403
    csv = await client.get(f"/tenants/{TENANT_A}/attendance/export.csv", headers=h("rh_a"), params={"month": month})
    assert csv.status_code == 200 and csv.text.lstrip("\ufeff").startswith("matricula;cpf;nome")
    assert "Carla Colaboradora" in csv.text


@pytest.mark.asyncio(loop_scope="session")
async def test_falta_vira_ausencia_pelo_rh(client, h, carla):
    await client.put(f"/tenants/{TENANT_A}/attendance/settings", headers=h("rh_a"), json={"enabled": True})
    day = (date.today() - timedelta(days=3)).isoformat()
    body = {"employee_id": str(carla), "work_date": day}
    assert (await client.post(f"/tenants/{TENANT_A}/attendance/absence", headers=h("gerente_a"), json=body)).status_code == 403
    r = await client.post(f"/tenants/{TENANT_A}/attendance/absence", headers=h("rh_a"), json=body)
    assert r.status_code == 201, r.text
    assert (await client.post(f"/tenants/{TENANT_A}/attendance/absence", headers=h("rh_a"), json=body)).status_code == 409
    rep = (await client.get(f"/tenants/{TENANT_A}/attendance/report", headers=h("rh_a"),
                            params={"start": day, "end": day})).json()
    d = next(e for e in rep["employees"] if e["employee_id"] == str(carla))["days"][0]
    assert d["planned_kind"] == "absence"
