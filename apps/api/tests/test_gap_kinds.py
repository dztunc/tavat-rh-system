"""Estudo escala × marketplace, prioridade 3: tipo de lacuna (imprevista, pico, estrutural) e corte de 3 semanas."""

from datetime import date, timedelta

import pytest

from app import db
from app.routers.marketplace import OpportunityIn, create_opportunity, service_title
from app.scheduling.gaps import peak_repeats

from .conftest import TEAM_A1, TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_pico_repetido_vira_estrutural():
    d = date(2027, 5, 26)
    peaks = {d - timedelta(days=7 * k): {"extra": 1, "reason": "x"} for k in range(4)}
    assert peak_repeats(peaks, d), "4ª semana seguida no mesmo dia da semana não é mais pico"
    assert not peak_repeats(peaks, d - timedelta(days=7)), "3ª semana ainda é pico"


def _month() -> tuple[date, date, date, str]:
    """Um mês uns 3 meses à frente: a última quarta (com 3 quartas antes no mesmo mês) e a primeira sexta."""
    first = (date.today() + timedelta(days=90)).replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    last_wed = nxt - timedelta(days=1)
    while last_wed.weekday() != 2:
        last_wed -= timedelta(days=1)
    fri = first
    while fri.weekday() != 4:
        fri += timedelta(days=1)
    return first, last_wed, fri, first.strftime("%Y-%m")


async def test_tipos_de_lacuna_e_corte_de_3_semanas(client, h):
    first, wed, fri, month = _month()
    peaks_url = f"/tenants/{TENANT_A}/teams/{TEAM_A1}/peaks"
    created: list[str] = []
    schedule_id = None
    try:
        # Dias de pico: só quem gerencia a equipe declara; motivo obrigatório
        assert (await client.put(peaks_url, headers=h("colab_a"), json={
            "peak_date": fri.isoformat(), "extra_staff": 20, "reason": "Evento"})).status_code == 403
        assert (await client.put(peaks_url, headers=h("gerente_a"), json={
            "peak_date": fri.isoformat(), "extra_staff": 20, "reason": ""})).status_code == 422
        for d, why in [(fri, "Evento na loja")] + [(wed - timedelta(days=7 * k), "Reposição") for k in range(4)]:
            r = await client.put(peaks_url, headers=h("gerente_a"),
                                 json={"peak_date": d.isoformat(), "extra_staff": 20, "reason": why})
            assert r.status_code == 200, r.text
        listed = (await client.get(f"{peaks_url}?start={first}&end={wed}", headers=h("gerente_a"))).json()
        assert len(listed) == 5

        # A escala considera o pico: o mínimo daquele dia sobe
        r = await client.post(f"/tenants/{TENANT_A}/teams/{TEAM_A1}/schedules/generate", json={"month": month},
                              headers=h("gerente_a"))
        assert r.status_code == 200, r.text
        vid = r.json()["version_id"]
        grid = (await client.get(f"/tenants/{TENANT_A}/versions/{vid}", headers=h("gerente_a"))).json()
        schedule_id = grid["version"]["schedule_id"]
        day = {d["date"]: d for d in grid["days"]}
        assert day[fri.isoformat()]["peak"]["extra"] == 20
        assert day[fri.isoformat()]["gap"]["peak"] > 0
        assert day[fri.isoformat()]["gap"]["unforeseen"] == 0, "escala nunca publicada: nada é imprevisto"
        assert day[wed.isoformat()]["gap"]["peak"] == 0, "pico na 4ª semana seguida não conta como pico"
        assert day[wed.isoformat()]["gap"]["structural"] > 0

        # 3 semanas seguidas de vaga estrutural na quarta: a 4ª não vai ao marketplace
        area = await client.get(f"/tenants/{TENANT_A}/teams/{TEAM_A1}/settings", headers=h("gerente_a"))
        area_id = area.json()["marketplace_area_id"]
        async with db.system_tx() as conn:
            rh = await conn.fetchval("select created_by from marketplace.opportunities where created_by is not null limit 1")
            for k in (1, 2, 3):
                d = wed - timedelta(days=7 * k)
                created.append(str(await create_opportunity(conn, TENANT_A, OpportunityIn(
                    title=await service_title(conn, area_id, d), area_id=area_id, work_date=d, start_time="09:00",
                    end_time="18:00", daily_rate=150, city="Goiânia", state="GO", team_id=TEAM_A1), str(rh),
                    "coverage_gap", draft=True, gap_kind="structural")))
        r = await client.post(f"/tenants/{TENANT_A}/versions/{vid}/opportunities", headers=h("rh_a"),
                              json={"dates": [fri.isoformat(), wed.isoformat()]})
        assert r.status_code == 201, r.text
        body = r.json()
        created += [c["id"] for c in body["created"]]
        assert [b["date"] for b in body["blocked"]] == [wed.isoformat()]
        assert "intermitente" in body["blocked"][0]["message"]
        assert {c["gap_kind"] for c in body["created"] if c["date"] == fri.isoformat()} >= {"peak"}
        assert wed.isoformat() not in {c["date"] for c in body["created"] if c["gap_kind"] == "structural"}
        async with db.system_tx() as conn:
            kinds = await conn.fetch("select gap_kind, status from marketplace.opportunities where id = any($1::uuid[])",
                                     body["created"] and [c["id"] for c in body["created"]])
        assert all(k["status"] == "draft" and k["gap_kind"] for k in kinds)
        detail = (await client.get(f"/tenants/{TENANT_A}/opportunities/{body['created'][0]['id']}",
                                   headers=h("rh_a"))).json()
        assert detail["opportunity"]["gap_kind"] in ("peak", "structural", "unforeseen")

        # Publicada a escala, quem falta depois (atestado registrado agora) vira lacuna imprevista
        assert (await client.post(f"/tenants/{TENANT_A}/versions/{vid}/publish", headers=h("gerente_a"))).status_code == 200
        worker = next(e for e in grid["employees"] if e["days"][fri.isoformat()]["kind"] == "work")
        async with db.system_tx() as conn:
            await conn.execute(
                """insert into workforce.absences (tenant_id, employee_id, kind, start_date, end_date, note)
                   values ($1, $2::uuid, 'leave', $3, $3, 'teste gap_kind')""", TENANT_A, worker["id"], fri)
        grid = (await client.get(f"/tenants/{TENANT_A}/versions/{vid}", headers=h("gerente_a"))).json()
        g = next(d for d in grid["days"] if d["date"] == fri.isoformat())
        assert g["gap"]["unforeseen"] == 1, g
    finally:
        async with db.system_tx() as conn:
            for o in created:
                await conn.execute("delete from marketplace.opportunities where id = $1::uuid", o)
            await conn.execute("delete from workforce.absences where tenant_id = $1 and note = 'teste gap_kind'", TENANT_A)
            await conn.execute("delete from scheduling.demand_peaks where tenant_id = $1 and team_id = $2::uuid",
                               TENANT_A, TEAM_A1)
            if schedule_id:
                await conn.execute("delete from marketplace.opportunities where schedule_version_id in "
                                   "(select id from scheduling.schedule_versions where schedule_id = $1::uuid)", schedule_id)
                await conn.execute("delete from scheduling.schedules where id = $1::uuid", schedule_id)
