"""Planejamento 5x2 da Concessionária Goiânia (37 vendedores, 2 caixas, 2 entregadores, 2 recepcionistas)."""

from datetime import date

import pytest

from app.scheduling.engine import EmployeeInput
from app.scheduling.planner import PlanParams, RoleInput, plan

from .conftest import TEAM_A1, TENANT_A

BRANCH = "13000000-0000-0000-0000-000000000002"
VENDAS = "15000000-0000-0000-0000-000000000011"
STORE = [("Vendas", 37), ("Caixa", 2), ("Entrega", 2), ("Recepção", 2)]


def _roles():
    return [RoleInput(k, k, [EmployeeInput(f"{k}{i}", f"{k} {i}") for i in range(n)], daily_rate=150) for k, n in STORE]


def test_scenarios_math_and_clt():
    # Fevereiro/2027: 4 semanas completas, seg-sáb = 24 dias de atendimento.
    out = plan(_roles(), PlanParams(date(2027, 2, 1), date(2027, 2, 28)))
    assert out["valid"], [c for r in out["roles"] for s in ("simple", "rotation")
                          for c in r["scenarios"][s]["checks"] if not c["ok"]]
    need = 43 * 24
    # Na 5x2 cada pessoa perde 1 dia por semana: 43 pessoas x 4 semanas descobertas.
    for s in ("simple", "rotation"):
        assert out["totals"][s]["need_shifts"] == need
        assert out["totals"][s]["gap_shifts"] == 43 * 4
        assert out["totals"][s]["gap_hours"] == 43 * 4 * 8
    assert out["totals"]["covered"]["coverage_pct"] == 100.0
    vendas = next(r for r in out["roles"] if r["name"] == "Vendas")["scenarios"]
    assert vendas["simple"]["gap_by_weekday"] == {"Sáb": 37 * 4}           # fecha o sábado
    rot = vendas["rotation"]["gap_by_weekday"]
    assert len(rot) >= 5 and max(rot.values()) <= 37 * 4 // 3               # revezamento espalha a falta
    assert out["hours_per_person"] == {"before_6x1": 44.0, "after_5x2": 40.0}


def test_custo_de_fechar_a_escala_sem_freela():
    roles = _roles()
    roles[0].monthly_salary = 2200.0                                         # Vendas
    out = plan(roles, PlanParams(date(2027, 2, 1), date(2027, 2, 28), charges_pct=70))
    c = next(r for r in out["roles"] if r["name"] == "Vendas")["scenarios"]["closing"]
    assert c["gap_shifts"] == 37 * 4 and c["gap_hours"] == 37 * 4 * 8
    assert c["hire"] == {"people": 8, "cost": round(8 * 2200 * 1.7, 2)}       # 37 turnos/semana ÷ 5 dias
    hourly = 2200 / 220
    assert c["intermittent"]["cost"] == pytest.approx(37 * 4 * 8 * hourly * (1 + 1/12 + 1/9 + 1/6) * 1.28, abs=0.01)
    assert c["overtime"]["cost"] == pytest.approx(37 * 4 * 8 * hourly * 1.5 * 1.28, abs=0.01)
    assert c["overtime"]["habitual"]
    # Sem salário informado, a função não tem custo, e o total avisa que está incompleto.
    caixa = next(r for r in out["roles"] if r["name"] == "Caixa")["scenarios"]["closing"]
    assert caixa["hire"]["cost"] is None and caixa["hire"]["people"] == 1
    assert out["closing"]["complete"] is False and out["closing"]["hire"] == c["hire"]["cost"]
    assert "estimated_cost" not in next(r for r in out["roles"] if r["name"] == "Vendas")["scenarios"]["covered"]


def test_preferred_days_concentrate_gaps():
    out = plan(_roles(), PlanParams(date(2027, 2, 1), date(2027, 2, 28), preferred_gap_days={6}))
    for r in out["roles"]:
        assert set(r["scenarios"]["rotation"]["gap_by_weekday"]) == {"Sáb"}


def test_clt_validator_catches_violations():
    from app.scheduling.planner import validate_clt
    e = EmployeeInput("x", "Pessoa")
    p = PlanParams(date(2027, 2, 1), date(2027, 2, 28), shift_hours=9.5, break_minutes=30)
    work = {"x": {d: True for d in [date(2027, 2, i) for i in range(1, 29)]}}
    bad = {c["rule"] for c in validate_clt(work, [e], p) if not c["ok"]}
    assert {"5x2", "jornada_semanal", "jornada_diaria", "intervalo", "dias_seguidos", "ausencias"} <= bad


@pytest.mark.asyncio(loop_scope="session")
async def test_api_simulate_and_apply(client, h):
    r = await client.post(f"/tenants/{TENANT_A}/branches/{BRANCH}/plans", headers=h("rh_a"),
                          json={"month": "2027-02", "preferred_gap_days": [6],
                                "monthly_salary": {VENDAS: 2200}, "charges_pct": 80})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["closing"]["hire"] > 0 and body["assumptions"]["charges_pct"] == 80
    assert body["valid"] and {x["name"] for x in body["roles"]} == {"Vendas", "Caixa", "Entrega de veículos", "Recepção"}
    assert body["totals"]["rotation"]["gap_shifts"] == 43 * 4
    pid = body["id"]

    # Gerente e colaborador não planejam a loja
    assert (await client.post(f"/tenants/{TENANT_A}/branches/{BRANCH}/plans", headers=h("colab_a"),
                              json={"month": "2027-02"})).status_code == 403

    # Remanejamento: Equipe 01 (vendas, Loja Goiânia) com escala de fevereiro e sobra em algum sábado
    g = await client.post(f"/tenants/{TENANT_A}/teams/{TEAM_A1}/schedules/generate", json={"month": "2027-02"},
                          headers=h("rh_a"))
    assert g.status_code == 200, g.text
    vend = next(x for x in body["roles"] if x["name"] == "Vendas")
    sats = [d["date"] for d in vend["scenarios"]["rotation"]["days"] if d["gap"]]
    cand, day = [], None
    for d in sats:
        c = await client.get(f"/tenants/{TENANT_A}/plans/{pid}/internal?team_id={VENDAS}&day={d}", headers=h("rh_a"))
        assert c.status_code == 200, c.text
        if c.json():
            cand, day = c.json(), d
            break
    decisions = [{"team_id": VENDAS, "date": sats[-1], "slots": 2, "source": "marketplace"}]
    if cand:
        decisions.append({"team_id": VENDAS, "date": day, "slots": 1, "source": "internal", "employee_ids": [cand[0]["id"]]})
    r = await client.post(f"/tenants/{TENANT_A}/plans/{pid}/apply", headers=h("rh_a"),
                          json={"scenario": "rotation", "vacancies": decisions})
    assert r.status_code == 200, r.text
    out = r.json()
    assert len(out["drafts"]) == 4 and out["opportunities"][0]["slots"] == 2
    assert len(out["transfers"]) == (1 if cand else 0)
    again = await client.post(f"/tenants/{TENANT_A}/plans/{pid}/apply", headers=h("rh_a"), json={"vacancies": []})
    assert again.status_code == 409
