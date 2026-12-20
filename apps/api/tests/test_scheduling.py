"""Escalas pela API: gerar rascunho, conflitos, publicar, ciência do colaborador e lacunas viram vagas."""

import pytest

from .conftest import TEAM_A1, TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_generate_publish_acknowledge(client, h):
    r = await client.post(f"/tenants/{TENANT_A}/teams/{TEAM_A1}/schedules/generate", json={"month": "2027-01"},
                          headers=h("gerente_a"))
    assert r.status_code == 200, r.text
    vid = r.json()["version_id"]

    grid = (await client.get(f"/tenants/{TENANT_A}/versions/{vid}", headers=h("gerente_a"))).json()
    assert len(grid["employees"]) == 9
    carla = next(e for e in grid["employees"] if e["name"].startswith("Carla"))
    assert carla["days"]["2027-01-12"]["kind"] == "absence"        # férias respeitadas
    assert not [c for c in grid["conflicts"] if c["severity"] == "error"]

    # Colaborador não gera escala nem vê rascunho
    assert (await client.post(f"/tenants/{TENANT_A}/teams/{TEAM_A1}/schedules/generate", json={"month": "2027-01"},
                              headers=h("colab_a"))).status_code == 403
    assert (await client.get(f"/tenants/{TENANT_A}/versions/{vid}", headers=h("colab_a"))).status_code == 404

    r = await client.post(f"/tenants/{TENANT_A}/versions/{vid}/publish", headers=h("gerente_a"))
    assert r.status_code == 200, r.text

    mine = (await client.get("/me/schedule?start=2027-01-01&end=2027-01-31", headers=h("colab_a"))).json()
    assert mine["days"] and mine["pending_acknowledgement"], mine
    r = await client.post(f"/me/schedule/{TENANT_A}/{vid}/acknowledge", headers=h("colab_a"))
    assert r.status_code == 200, r.text

    # Turnos sem cobertura viram rascunhos de vaga (a empresa revisa e publica cada um)
    if any(d["deficit"] > 0 for d in grid["days"]):
        r = await client.post(f"/tenants/{TENANT_A}/versions/{vid}/opportunities", json={}, headers=h("rh_a"))
        assert r.status_code == 201, r.text
        assert r.json()["created"] and r.json()["drafts"]
        from app import db
        async with db.system_tx() as conn:
            st = await conn.fetch("select distinct status from marketplace.opportunities where id = any($1::uuid[])",
                                  [c["id"] for c in r.json()["created"]])
        assert [x["status"] for x in st] == ["draft"]
