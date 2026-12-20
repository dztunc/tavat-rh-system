"""Relatórios da empresa: plano, escopo do gerente, prévia e exportação."""
from datetime import date

import pytest

from app import db

from .conftest import TEAM_A1, TENANT_A, TENANT_B

pytestmark = pytest.mark.asyncio(loop_scope="session")
JAN = {"start": "2027-01-01", "end": "2027-01-31"}     # o seed tem escala publicada em janeiro de 2027


async def test_catalogo_respeita_plano_e_papel(client, h):
    a = (await client.get(f"/tenants/{TENANT_A}/reports", headers=h("rh_a"))).json()
    esc = next(r for r in a["reports"] if r["key"] == "escala")
    assert esc["available"] is True and a["teams"]
    b = (await client.get(f"/tenants/{TENANT_B}/reports", headers=h("rh_b"))).json()
    esc_b = next(r for r in b["reports"] if r["key"] == "escala")
    assert esc_b["available"] is False and "Profissional" in esc_b["reason"]          # plano Essencial
    r = await client.get(f"/tenants/{TENANT_B}/reports/escala", headers=h("rh_b"), params=JAN)
    assert r.status_code == 403
    assert (await client.get(f"/tenants/{TENANT_A}/reports/escala", headers=h("colab_a"), params=JAN)).status_code == 403
    assert (await client.get(f"/tenants/{TENANT_A}/reports/escala", headers=h("rh_b"), params=JAN)).status_code == 403


async def test_relatorios_da_escala(client, h):
    esc = (await client.get(f"/tenants/{TENANT_A}/reports/escala", headers=h("rh_a"), params=JAN)).json()
    assert esc["rows"] and {c["key"] for c in esc["columns"]} >= {"name", "date", "kind"}
    assert all("cpf" not in r for r in esc["rows"])
    # gerente: só a equipe dele
    mine = (await client.get(f"/tenants/{TENANT_A}/reports/escala", headers=h("gerente_a"), params=JAN)).json()
    assert mine["rows"] and {r["team"] for r in mine["rows"]} == {"Equipe 01"}
    assert len(mine["rows"]) <= len(esc["rows"])
    only = (await client.get(f"/tenants/{TENANT_A}/reports/escala", headers=h("rh_a"),
                             params=JAN | {"team_id": TEAM_A1})).json()
    assert len(only["rows"]) == len(mine["rows"])

    cov = (await client.get(f"/tenants/{TENANT_A}/reports/cobertura", headers=h("rh_a"), params=JAN)).json()
    assert cov["rows"] and set(cov["summary"]) == {"gap", "covered", "open"}
    for r in cov["rows"]:
        assert r["gap"] == max(0, r["need"] - r["have"]) and r["covered"] + r["open"] == r["gap"]

    fol = (await client.get(f"/tenants/{TENANT_A}/reports/folgas", headers=h("rh_a"), params=JAN)).json()
    p = fol["rows"][0]
    assert p["sun_worked"] + p["sun_off"] <= 5 and p["streak"] <= p["worked"]

    for key in ("ausencias", "ciencia"):
        r = await client.get(f"/tenants/{TENANT_A}/reports/{key}", headers=h("rh_a"), params=JAN)
        assert r.status_code == 200, (key, r.text)
    cie = (await client.get(f"/tenants/{TENANT_A}/reports/ciencia", headers=h("rh_a"), params=JAN)).json()
    assert cie["summary"]["total"] == len(cie["rows"])

    long = await client.get(f"/tenants/{TENANT_A}/reports/escala", headers=h("rh_a"),
                            params={"start": "2027-01-01", "end": "2027-04-01"})
    assert long.status_code == 422


async def test_ponto_e_marketplace(client, h):
    async with db.system_tx() as conn:
        before = await conn.fetchval("select enabled from attendance.settings where tenant_id = $1", TENANT_A)
        await conn.execute("""insert into attendance.settings (tenant_id, enabled) values ($1, false)
                              on conflict (tenant_id) do update set enabled = false""", TENANT_A)
    try:
        off = await client.get(f"/tenants/{TENANT_A}/reports/ponto", headers=h("rh_a"), params=JAN)
        assert off.status_code == 403 and "ponto" in off.json()["detail"]
        async with db.system_tx() as conn:
            await conn.execute("update attendance.settings set enabled = true where tenant_id = $1", TENANT_A)
        on = await client.get(f"/tenants/{TENANT_A}/reports/ponto", headers=h("rh_a"), params=JAN)
        assert on.status_code == 200 and on.json()["rows"]
    finally:
        async with db.system_tx() as conn:
            if before is None:
                await conn.execute("delete from attendance.settings where tenant_id = $1", TENANT_A)
            else:
                await conn.execute("update attendance.settings set enabled = $2 where tenant_id = $1", TENANT_A, before)

    y = date.today().year
    period = {"start": f"{y}-12-01", "end": f"{y}-12-31"}
    cost = await client.get(f"/tenants/{TENANT_A}/reports/custo_marketplace", headers=h("rh_a"), params=period)
    assert cost.status_code == 200, cost.text
    for r in cost.json()["rows"]:
        assert abs(r["total"] - (r["rates"] + r["fee"] + r["owes"] + r["reserves"])) < 0.01
    pros = await client.get(f"/tenants/{TENANT_A}/reports/profissionais", headers=h("rh_a"), params=period)
    assert pros.status_code == 200
    assert all(set(r) == {"name", "done", "no_show", "late", "cancelled", "rating", "last"} for r in pros.json()["rows"])


async def test_exportacao_csv(client, h):
    r = await client.get(f"/tenants/{TENANT_A}/reports/escala/export.csv", headers=h("gerente_a"), params=JAN)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    first = r.text.lstrip("\ufeff").splitlines()[0]
    assert first.startswith("Unidade;Equipe;Colaborador")
    async with db.system_tx() as conn:
        assert await conn.fetchval("select count(*) from audit.events where tenant_id = $1 and action = 'REPORT_EXPORT' "
                                   "and created_at > now() - interval '1 minute'", TENANT_A) >= 1


async def test_extrato_do_profissional(client, h):
    r = await client.get("/me/earnings", headers=h("pro"), params={"year": date.today().year})
    assert r.status_code == 200, r.text
    d = r.json()
    assert "Não é informe" in d["notice"]
    assert abs(d["total"] - sum(m["total"] for m in d["months"])) < 0.01
    assert all(i["kind"] in ("trabalho", "compensacao", "reserva") for i in d["items"])
    async with db.system_tx() as conn:   # o extrato traz todos os trabalhos concluídos dela no ano, com o nome da empresa
        done = await conn.fetchval(
            """select count(*) from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
               join identity.user_profiles p on p.user_id = g.professional_id
               where p.cpf = '54323194897' and g.status = 'completed' and extract(year from o.work_date) = $1""",
            date.today().year)
    assert sum(1 for i in d["items"] if i["kind"] == "trabalho") == done
    assert all(i["company"] for i in d["items"])
