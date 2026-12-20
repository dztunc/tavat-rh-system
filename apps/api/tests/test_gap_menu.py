"""Estudo escala × marketplace, prioridade 5: menu de formas de resolver a lacuna, com as internas primeiro."""

from datetime import date, timedelta

import pytest

from app import db

from .conftest import TEAM_A1, TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_menu_de_formas_de_resolver(client, h):
    first = (date.today() + timedelta(days=125)).replace(day=1)
    wed = first + timedelta(days=(2 - first.weekday()) % 7 + 7)   # 2ª quarta do mês
    schedule_id, opps = None, []
    try:
        r = await client.put(f"/tenants/{TENANT_A}/teams/{TEAM_A1}/peaks", headers=h("gerente_a"),
                             json={"peak_date": wed.isoformat(), "extra_staff": 20, "reason": "Inventário"})
        assert r.status_code == 200, r.text
        r = await client.post(f"/tenants/{TENANT_A}/teams/{TEAM_A1}/schedules/generate",
                              json={"month": first.strftime("%Y-%m")}, headers=h("gerente_a"))
        assert r.status_code == 200, r.text
        vid = r.json()["version_id"]
        url = f"/tenants/{TENANT_A}/versions/{vid}/gaps/{wed.isoformat()}"
        grid = (await client.get(f"/tenants/{TENANT_A}/versions/{vid}", headers=h("gerente_a"))).json()
        schedule_id = grid["version"]["schedule_id"]
        before = next(d for d in grid["days"] if d["date"] == wed.isoformat())
        assert before["deficit"] > 0

        assert (await client.get(url, headers=h("colab_a"))).status_code in (403, 404)
        opt = (await client.get(url, headers=h("gerente_a"))).json()
        assert opt["swap"]["available"] and opt["marketplace"]["active"] and opt["future"]
        assert opt["deficit"] == before["deficit"]

        # Trocar folga: a pessoa passa a trabalhar no dia da lacuna e folga no outro dia (mesma semana)
        if opt["swap"]["options"]:
            s = opt["swap"]["options"][0]
            r = await client.post(url, headers=h("gerente_a"), json={"choice": "swap", "employee_id": s["employee_id"],
                                                                      "swap_date": s["swap_date"]})
            assert r.status_code == 200, r.text
            grid = (await client.get(f"/tenants/{TENANT_A}/versions/{vid}", headers=h("gerente_a"))).json()
            emp = next(e for e in grid["employees"] if e["id"] == s["employee_id"])
            assert emp["days"][wed.isoformat()]["kind"] == "work" and emp["days"][s["swap_date"]]["kind"] == "off"
            after = next(d for d in grid["days"] if d["date"] == wed.isoformat())
            assert after["have"] == before["have"] + 1
        bad = await client.post(url, headers=h("gerente_a"), json={"choice": "swap", "employee_id": TEAM_A1,
                                                                    "swap_date": wed.isoformat()})
        assert bad.status_code == 409
        bad = await client.post(url, headers=h("gerente_a"), json={"choice": "transfer", "employee_id": TEAM_A1})
        assert bad.status_code == 409

        # Decisões sem ação no sistema ficam registradas
        r = await client.post(url, headers=h("gerente_a"), json={"choice": "overtime", "note": "Carla cobre 2 h"})
        assert r.status_code == 200, r.text

        # Marketplace por último: cria rascunho e registra a escolha
        r = await client.post(url, headers=h("rh_a"), json={"choice": "marketplace"})
        assert r.status_code == 200, r.text
        opps = r.json()["detail"]["opportunities"]
        assert opps
        hist = (await client.get(url, headers=h("gerente_a"))).json()["history"]
        assert {"overtime", "marketplace"} <= {x["choice"] for x in hist}
        assert any(x["note"] == "Carla cobre 2 h" for x in hist)

        # Versão publicada: trocar folga só criando uma nova versão
        assert (await client.post(f"/tenants/{TENANT_A}/versions/{vid}/publish", headers=h("gerente_a"))).status_code == 200
        opt = (await client.get(url, headers=h("gerente_a"))).json()
        assert not opt["swap"]["available"]
    finally:
        async with db.system_tx() as conn:
            for o in opps:
                await conn.execute("delete from marketplace.opportunities where id = $1::uuid", o)
            await conn.execute("delete from scheduling.gap_resolutions where tenant_id = $1 and team_id = $2::uuid "
                               "and gap_date = $3", TENANT_A, TEAM_A1, wed)
            await conn.execute("delete from scheduling.demand_peaks where tenant_id = $1 and team_id = $2::uuid",
                               TENANT_A, TEAM_A1)
            if schedule_id:
                await conn.execute("delete from marketplace.opportunities where schedule_version_id in "
                                   "(select id from scheduling.schedule_versions where schedule_id = $1::uuid)", schedule_id)
                await conn.execute("delete from scheduling.schedules where id = $1::uuid", schedule_id)
