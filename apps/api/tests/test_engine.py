"""Motor de escalas: verifica cada regra no resultado (não confia no solver)."""

from datetime import date, timedelta

from app.scheduling.engine import EmployeeInput, Rules, solve

START, END = date(2027, 1, 4), date(2027, 1, 31)   # 4 semanas completas, seg a dom
DAYS = [START + timedelta(days=i) for i in range((END - START).days + 1)]


def _emps(n, **kw):
    return [EmployeeInput(id=f"e{i}", name=f"Pessoa {i}", **kw) for i in range(n)]


def _check_rules(res, emps, rules=Rules()):
    for e in emps:
        w = res.work[e.id]
        for k in range(0, len(DAYS), 7):
            week = DAYS[k:k + 7]
            absent = sum(1 for d in week if d in e.absences)
            assert sum(w[d] for d in week) == max(0, rules.work_days_per_week - absent), (e.id, week[0])
        run = 0
        for d in DAYS:
            run = run + 1 if w[d] else 0
            assert run <= rules.max_consecutive_days
        sundays = [w[d] for d in DAYS if d.weekday() == 6]
        n = rules.sunday_off_every_weeks
        for i in range(len(sundays) - n + 1):
            assert not all(sundays[i:i + n]), f"{e.id} trabalhou {n} domingos seguidos"
        for d in e.absences:
            assert not w[d]


def test_escala_5x2_cumpre_regras_e_cobertura():
    emps = _emps(10)
    res = solve(emps, START, END, {wd: 6 for wd in range(7)})
    assert res.status in ("optimal", "feasible")
    _check_rules(res, emps)
    assert sum(res.deficits.values()) == 0
    assert all(c >= 6 for c in res.coverage.values())


def test_ferias_viram_folga_e_reduzem_dias_da_semana():
    emps = _emps(8)
    emps[0].absences = {START + timedelta(days=i) for i in range(7)}       # semana 1 inteira
    emps[1].absences = {START + timedelta(days=9), START + timedelta(days=10)}
    res = solve(emps, START, END, {wd: 4 for wd in range(7)})
    _check_rules(res, emps)
    assert not any(res.work["e0"][d] for d in DAYS[:7])


def test_deficit_quando_nao_ha_gente_suficiente():
    emps = _emps(4)
    res = solve(emps, START, END, {wd: 4 for wd in range(7)})   # 4 pessoas x 5/7 < 4 por dia
    _check_rules(res, emps)
    total = sum(res.deficits.values())
    # 28 dias x 4 vagas = 112 diárias; 4 pessoas x 20 dias = 80 trabalhadas -> 32 descobertas
    assert total == 112 - 80
    for d, n in res.deficits.items():
        assert res.coverage[d] + n >= 4


def test_respeita_dias_trabalhados_antes_do_periodo():
    emps = _emps(3, trailing_work_days=6)   # vem de 6 dias seguidos: segunda precisa ser folga
    res = solve(emps, START, END, {})
    for e in emps:
        assert not res.work[e.id][START]


def test_estabilidade_mantem_escala_anterior():
    emps = _emps(8)
    first = solve(emps, START, END, {wd: 5 for wd in range(7)})
    for e in emps:
        e.previous = first.work[e.id]
    second = solve(emps, START, END, {wd: 5 for wd in range(7)})
    assert second.changes == 0


def test_justica_nas_folgas_de_fim_de_semana():
    emps = _emps(10)
    res = solve(emps, START, END, {wd: 6 for wd in range(7)})
    offs = res.weekend_offs.values()
    assert max(offs) - min(offs) <= 1
