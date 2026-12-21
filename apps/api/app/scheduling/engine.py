"""Motor de escalas 5x2 (plano, seção 11) com Google OR-Tools CP-SAT.

Decide, para cada colaborador e dia do período, se trabalha ou folga.

Regras rígidas
- Ausências (férias, afastamento) são folga obrigatória.
- Semana completa (seg-dom): exatamente `work_days_per_week` dias de trabalho, descontados os dias de ausência.
  Semanas parciais nas bordas do período: proporcional (no máximo).
- No máximo `max_consecutive_days` dias seguidos de trabalho (considera o fim do período anterior).
- Pelo menos 1 domingo de folga a cada `sunday_off_every_weeks` domingos.

Objetivo (em ordem de peso)
1. Cumprir a cobertura mínima por dia (o que faltar vira déficit, resolvido pelo menu de lacunas).
2. Mudar o mínimo possível em relação à escala anterior, quando houver.
3. Distribuir com justiça as folgas de sábado e domingo.
4. Preferir as duas folgas da semana em dias seguidos.

As regras trabalhistas aqui são parâmetros configuráveis por equipe; a validação jurídica
das regras de cada cliente é feita com o RH responsável.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

from ortools.sat.python import cp_model

W_DEFICIT = 1000
W_CHANGE = 20
W_FAIRNESS = 10
W_SPLIT_OFF = 1


@dataclass
class Rules:
    work_days_per_week: int = 5
    max_consecutive_days: int = 6
    sunday_off_every_weeks: int = 3


@dataclass
class EmployeeInput:
    id: str
    name: str
    absences: set[date] = field(default_factory=set)
    # Dias trabalhados seguidos imediatamente antes do início do período.
    trailing_work_days: int = 0
    # Domingos trabalhados seguidos imediatamente antes do início do período.
    trailing_sundays_worked: int = 0
    previous: dict[date, bool] = field(default_factory=dict)   # escala anterior: True = trabalha


@dataclass
class EngineResult:
    status: str                              # optimal | feasible | infeasible
    work: dict[str, dict[date, bool]]        # employee_id -> date -> trabalha?
    deficits: dict[date, int]                # dia -> pessoas faltando
    coverage: dict[date, int]                # dia -> pessoas trabalhando
    sundays_off: dict[str, int]
    weekend_offs: dict[str, int]
    changes: int
    solve_seconds: float
    messages: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "status": self.status,
            "total_deficit": sum(self.deficits.values()),
            "deficit_days": {d.isoformat(): n for d, n in sorted(self.deficits.items()) if n > 0},
            "coverage": {d.isoformat(): n for d, n in sorted(self.coverage.items())},
            "sundays_off": self.sundays_off,
            "weekend_offs": self.weekend_offs,
            "changes_vs_previous": self.changes,
            "solve_seconds": round(self.solve_seconds, 2),
            "messages": self.messages,
        }


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def solve(
    employees: list[EmployeeInput],
    start: date,
    end: date,
    min_staff: dict[int, int],          # weekday (0 = domingo) -> mínimo de pessoas
    rules: Rules | None = None,
    time_limit_s: float = 10.0,
    closed_weekdays: set[int] | frozenset[int] = frozenset(),   # dias em que a loja não abre (0 = domingo)
    deficit_weights: dict[int, int] | None = None,               # peso da falta por dia da semana (0 = domingo)
    balance_gaps: bool = False,                                  # espalhar as faltas entre os dias (revezamento)
    balance_exclude: set[int] | frozenset[int] = frozenset(),    # dias fora do equilíbrio (onde se quer concentrar)
    workers: int = 8,
    extra_need: dict[date, int] | None = None,                   # dias de pico: pessoas a mais naquele dia
) -> EngineResult:
    rules = rules or Rules()
    days = _days(start, end)
    m = cp_model.CpModel()
    t0 = time.monotonic()
    messages: list[str] = []

    x = {(e.id, d): m.new_bool_var(f"w_{e.id}_{d}") for e in employees for d in days}

    # Semanas seg-dom que tocam o período.
    weeks: dict[date, list[date]] = {}
    for d in days:
        weeks.setdefault(d - timedelta(days=d.weekday()), []).append(d)

    for e in employees:
        for d in days:
            if d in e.absences or (d.weekday() + 1) % 7 in closed_weekdays:
                m.add(x[e.id, d] == 0)

        for monday, wdays in weeks.items():
            absent = sum(1 for d in wdays if d in e.absences)
            if len(wdays) == 7:
                target = max(0, rules.work_days_per_week - absent)
                target = min(target, 7 - absent)
                m.add(sum(x[e.id, d] for d in wdays) == target)
            else:
                cap = math.ceil(rules.work_days_per_week * len(wdays) / 7)
                m.add(sum(x[e.id, d] for d in wdays) <= min(cap, len(wdays) - absent))

        # Dias seguidos: janelas de (max+1) dias precisam de ao menos 1 folga.
        k = rules.max_consecutive_days
        seq = [1] * min(e.trailing_work_days, k) + [x[e.id, d] for d in days]
        offset = len(seq) - len(days)
        for i in range(0, len(seq) - k):
            window = seq[i:i + k + 1]
            if i + k >= offset:   # janela toca o período
                m.add(sum(window) <= k)

        # Domingos: a cada N domingos, ao menos um de folga.
        n = rules.sunday_off_every_weeks
        sundays = [d for d in days if d.weekday() == 6]
        sseq = [1] * min(e.trailing_sundays_worked, n - 1) + [x[e.id, d] for d in sundays]
        for i in range(0, len(sseq) - n + 1):
            window = sseq[i:i + n]
            if any(not isinstance(v, int) for v in window):
                m.add(sum(window) <= n - 1)

    # Cobertura mínima (flexível: o que faltar é déficit).
    deficit = {}
    for d in days:
        need = min_staff.get((d.weekday() + 1) % 7, 0)   # Python: seg=0; banco: dom=0
        if extra_need:
            need += extra_need.get(d, 0)
        deficit[d] = m.new_int_var(0, max(need, 0), f"def_{d}")
        if need > 0:
            m.add(sum(x[e.id, d] for e in employees) + deficit[d] >= need)

    # Pesos por dia: permite concentrar as faltas nos dias que a empresa prefere cobrir com vagas.
    dw = deficit_weights or {}
    objective = [dw.get((d.weekday() + 1) % 7, W_DEFICIT) * v for d, v in deficit.items()]
    if balance_gaps:
        # Minimiza a maior falta de um dia: em vez de 1 dia vazio, vários dias com poucas pessoas a menos.
        spread = [v for d, v in deficit.items() if (d.weekday() + 1) % 7 not in balance_exclude
                  and min_staff.get((d.weekday() + 1) % 7, 0) > 0]
        if spread:
            peak = m.new_int_var(0, max(max(min_staff.values()) + max((extra_need or {0: 0}).values()), 0),
                                 "peak_deficit")
            m.add_max_equality(peak, spread)
            objective.append(W_DEFICIT // 2 * peak)

    # Estabilidade em relação à escala anterior.
    change_vars = []
    for e in employees:
        for d, worked in e.previous.items():
            if (e.id, d) in x:
                c = m.new_bool_var(f"chg_{e.id}_{d}")
                m.add(c == (1 - x[e.id, d]) if worked else c == x[e.id, d])
                change_vars.append(c)
    objective += [W_CHANGE * c for c in change_vars]

    # Justiça nas folgas de fim de semana.
    weekend = [d for d in days if d.weekday() >= 5]
    woff = {}
    if weekend and len(employees) > 1:
        for e in employees:
            avail = [d for d in weekend if d not in e.absences]
            woff[e.id] = m.new_int_var(0, len(weekend), f"woff_{e.id}")
            m.add(woff[e.id] == sum(1 - x[e.id, d] for d in avail))
        hi = m.new_int_var(0, len(weekend), "woff_hi")
        lo = m.new_int_var(0, len(weekend), "woff_lo")
        m.add_max_equality(hi, list(woff.values()))
        m.add_min_equality(lo, list(woff.values()))
        objective.append(W_FAIRNESS * (hi - lo))

    # Folgas da semana preferencialmente juntas: penaliza folga isolada.
    for e in employees:
        for i, d in enumerate(days):
            if d in e.absences or (d.weekday() + 1) % 7 in closed_weekdays:
                continue
            prev_off = (1 - x[e.id, days[i - 1]]) if i > 0 else 0
            next_off = (1 - x[e.id, days[i + 1]]) if i + 1 < len(days) else 0
            iso = m.new_bool_var(f"iso_{e.id}_{d}")
            # iso >= off_hoje - off_ontem - off_amanhã
            m.add(iso >= (1 - x[e.id, d]) - prev_off - next_off)
            objective.append(W_SPLIT_OFF * iso)

    m.minimize(sum(objective))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_workers = workers
    code = solver.solve(m)
    elapsed = time.monotonic() - t0

    if code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        messages.append("Não há escala possível com estas regras (verifique ausências e regras da equipe).")
        return EngineResult("infeasible", {}, {}, {}, {}, {}, 0, elapsed, messages)

    work = {e.id: {d: bool(solver.value(x[e.id, d])) for d in days} for e in employees}
    coverage = {d: sum(work[e.id][d] for e in employees) for d in days}
    deficits = {d: int(solver.value(v)) for d, v in deficit.items()}
    sundays_off = {e.id: sum(1 for d in days if d.weekday() == 6 and not work[e.id][d] and d not in e.absences)
                   for e in employees}
    weekend_offs = {e.id: sum(1 for d in weekend if not work[e.id][d] and d not in e.absences) for e in employees}
    changes = sum(int(solver.value(c)) for c in change_vars)
    total_def = sum(deficits.values())
    if total_def:
        messages.append(f"Faltam {total_def} diária(s) para cumprir a cobertura mínima no período.")
    return EngineResult(
        "optimal" if code == cp_model.OPTIMAL else "feasible",
        work, deficits, coverage, sundays_off, weekend_offs, changes, elapsed, messages,
    )
