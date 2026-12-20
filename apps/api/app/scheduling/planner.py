"""Planejamento da loja na 5x2: compara cenários e mostra o que fica descoberto.

A loja informa as funções (ex.: 37 vendedores, 2 caixas...), os dias em que atende e a jornada.
Antes, na 6x1, cada pessoa trabalhava todos os dias de atendimento (seg-sáb). Na 5x2 cada pessoa
perde um dia, e a pergunta é: como continuar atendendo?

Cenários (por função):
- simple:   5x2 "fechando um dia". Todos folgam no mesmo dia (ex.: sábado) + o dia fechado.
            Fácil de montar, mas o dia escolhido fica inteiro descoberto.
- rotation: 5x2 com revezamento (motor CP-SAT). As folgas são distribuídas para cobrir o máximo;
            o que não cabe na capacidade da equipe fica pendente (turnos e horas). Pode concentrar
            as pendências nos dias que a empresa prefere cobrir com vagas (ex.: sábados).
- covered:  revezamento + vagas. Cada pendência vira vaga: remanejamento interno (alguém da empresa
            que tem sobra naquele dia) ou marketplace (profissional avulso).

Toda escala passa pelo validador CLT abaixo antes de ser mostrada.
"""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from .engine import EmployeeInput, Rules, solve

WD = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"]
W_PREFERRED_GAP = 600      # peso da falta num dia "preferido para vagas" (os demais pesam 1000)


def dbwd(d: date) -> int:
    """Dia da semana no padrão do banco: 0 = domingo."""
    return (d.weekday() + 1) % 7


@dataclass
class RoleInput:
    key: str                                  # id da equipe
    name: str                                 # ex.: "Vendas"
    employees: list[EmployeeInput]
    demand: dict[int, int] | None = None      # pessoas por dia da semana; padrão = todos em todo dia aberto
    daily_rate: float | None = None           # diária oferecida no marketplace


@dataclass
class PlanParams:
    start: date
    end: date
    open_weekdays: set[int] = field(default_factory=lambda: {1, 2, 3, 4, 5, 6})   # seg-sáb
    shift_start: time = time(9, 0)
    shift_hours: float = 8.0                  # horas trabalhadas por turno (sem o intervalo)
    break_minutes: int = 60
    weekly_hours_limit: float = 44.0          # CLT art. 7º, XIII da CF; ajuste se o acordo/lei for menor
    previous_weekly_hours: float = 44.0       # jornada na 6x1, só para comparação
    simple_closed_day: int = 6                # cenário simples: dia em que todos folgam (6 = sábado)
    preferred_gap_days: set[int] = field(default_factory=set)   # onde concentrar as pendências
    rules: Rules = field(default_factory=Rules)
    time_limit_s: float = 8.0

    @property
    def shift_end(self) -> time:
        t = datetime.combine(date.today(), self.shift_start) + timedelta(hours=self.shift_hours,
                                                                         minutes=self.break_minutes)
        return t.time()


def _days(p: PlanParams) -> list[date]:
    return [p.start + timedelta(days=i) for i in range((p.end - p.start).days + 1)]


def _demand(role: RoleInput, p: PlanParams) -> dict[int, int]:
    n = len(role.employees)
    base = role.demand or {wd: n for wd in p.open_weekdays}
    return {wd: (base.get(wd, 0) if wd in p.open_weekdays else 0) for wd in range(7)}


# ---------------------------------------------------------------- validador CLT
def validate_clt(work: dict[str, dict[date, bool]], employees: list[EmployeeInput], p: PlanParams) -> list[dict]:
    """Confere a escala contra as regras trabalhistas. Cada item: rule, ok, detail, violations."""
    days = _days(p)
    names = {e.id: e.name for e in employees}
    absences = {e.id: e.absences for e in employees}
    shift_span = p.shift_hours + p.break_minutes / 60
    checks: list[dict] = []

    def add(rule: str, ok: bool, detail: str, violations: list[str] | None = None):
        checks.append({"rule": rule, "ok": ok, "detail": detail, "violations": (violations or [])[:20]})

    # 1. Duas folgas por semana (5x2) nas semanas completas.
    weeks: dict[date, list[date]] = {}
    for d in days:
        weeks.setdefault(d - timedelta(days=d.weekday()), []).append(d)
    v = []
    for eid, w in work.items():
        for monday, wd in weeks.items():
            worked = sum(w[d] for d in wd)
            absent = sum(1 for d in wd if d in absences[eid])
            if len(wd) == 7 and worked > p.rules.work_days_per_week - min(absent, p.rules.work_days_per_week):
                v.append(f"{names[eid]}: {worked} dias na semana de {monday:%d/%m}")
            if len(wd) < 7 and worked > math.ceil(p.rules.work_days_per_week * len(wd) / 7):
                v.append(f"{names[eid]}: {worked} dias na semana parcial de {wd[0]:%d/%m}")
    add("5x2", not v, f"No máximo {p.rules.work_days_per_week} dias de trabalho e 2 folgas por semana.", v)

    # 2. Jornada semanal.
    weekly = p.rules.work_days_per_week * p.shift_hours
    add("jornada_semanal", weekly <= p.weekly_hours_limit,
        f"{weekly:g} h por semana (limite {p.weekly_hours_limit:g} h).")

    # 3. Jornada diária (até 8 h normais, CLT art. 58; horas extras não são planejadas na escala).
    add("jornada_diaria", p.shift_hours <= 8, f"{p.shift_hours:g} h por dia (limite 8 h).")

    # 4. Intervalo intrajornada (CLT art. 71): acima de 6 h, mínimo de 1 h.
    need_break = 60 if p.shift_hours > 6 else (15 if p.shift_hours > 4 else 0)
    add("intervalo", p.break_minutes >= need_break,
        f"Intervalo de {p.break_minutes} min (mínimo {need_break} min para {p.shift_hours:g} h).")

    # 5. Interjornada (CLT art. 66): 11 h entre o fim de um turno e o início do próximo.
    rest = 24 - shift_span
    add("interjornada", rest >= 11, f"{rest:g} h de descanso entre turnos (mínimo 11 h).")

    # 6. Descanso semanal: no máximo N dias seguidos (DSR, CLT art. 67).
    v = []
    for eid, w in work.items():
        run = 0
        for d in days:
            run = run + 1 if w[d] else 0
            if run > p.rules.max_consecutive_days:
                v.append(f"{names[eid]}: {run} dias seguidos até {d:%d/%m}")
                break
    add("dias_seguidos", not v, f"No máximo {p.rules.max_consecutive_days} dias seguidos de trabalho.", v)

    # 7. Domingos (Lei 10.101/2000, art. 6º, parágrafo único): no comércio, folga em ao menos
    #    1 domingo a cada 3 semanas. Só se aplica se a loja abre aos domingos.
    v = []
    if 0 in p.open_weekdays:
        n = p.rules.sunday_off_every_weeks
        for eid, w in work.items():
            sundays = [d for d in days if dbwd(d) == 0]
            for i in range(len(sundays) - n + 1):
                if all(w[d] for d in sundays[i:i + n]):
                    v.append(f"{names[eid]}: {n} domingos seguidos a partir de {sundays[i]:%d/%m}")
                    break
        add("domingos", not v, f"Folga em pelo menos 1 domingo a cada {n} semanas.", v)
    else:
        add("domingos", True, "A loja não abre aos domingos: todos folgam no domingo.")

    # 8. Férias e afastamentos respeitados; ninguém escalado com a loja fechada.
    v = [f"{names[eid]}: escalado(a) em {d:%d/%m}" for eid, w in work.items() for d in days
         if w[d] and (d in absences[eid] or dbwd(d) not in p.open_weekdays)]
    add("ausencias", not v, "Ninguém escalado em férias, afastamento ou com a loja fechada.", v)
    return checks


# ---------------------------------------------------------------- cenários
def _simple(role: RoleInput, p: PlanParams) -> dict[str, dict[date, bool]]:
    """5x2 'fechando um dia': todos folgam no mesmo dia + nos dias fechados."""
    out = {}
    for e in role.employees:
        w = {}
        for d in _days(p):
            wd = dbwd(d)
            w[d] = wd in p.open_weekdays and wd != p.simple_closed_day and d not in e.absences
        out[e.id] = w
    # Se a loja abre mais de 6 dias, o dia fixo de folga não basta para a 5x2: tira mais um (rodízio simples).
    if len(p.open_weekdays - {p.simple_closed_day}) > p.rules.work_days_per_week:
        extra = sorted(p.open_weekdays - {p.simple_closed_day})
        for i, e in enumerate(role.employees):
            off = extra[i % len(extra)]
            for d in _days(p):
                if dbwd(d) == off:
                    out[e.id][d] = False
    return out


def _metrics(work: dict[str, dict[date, bool]], demand: dict[int, int], p: PlanParams) -> dict:
    days = _days(p)
    per_day = []
    for d in days:
        need = demand[dbwd(d)]
        have = sum(1 for w in work.values() if w[d])
        per_day.append({"date": d.isoformat(), "need": need, "have": have, "gap": max(0, need - have),
                        "surplus": max(0, have - need)})
    need_total = sum(x["need"] for x in per_day)
    gap_total = sum(x["gap"] for x in per_day)
    weeks = len(days) / 7
    by_wd = {WD[wd]: 0 for wd in range(7)}
    for x in per_day:
        by_wd[WD[dbwd(date.fromisoformat(x["date"]))]] += x["gap"]
    return {
        "need_shifts": need_total,
        "covered_shifts": need_total - gap_total,
        "gap_shifts": gap_total,
        "gap_hours": round(gap_total * p.shift_hours, 1),
        "gap_shifts_per_week": round(gap_total / weeks, 1),
        "coverage_pct": round(100 * (need_total - gap_total) / need_total, 1) if need_total else 100.0,
        "gap_by_weekday": {k: v for k, v in by_wd.items() if v},
        "days": per_day,
    }


def _grid(work: dict[str, dict[date, bool]], employees: list[EmployeeInput]) -> list[dict]:
    return [{"id": e.id, "name": e.name,
             "days": {d.isoformat(): ("absence" if d in e.absences else "work" if v else "off")
                      for d, v in work[e.id].items()}}
            for e in employees]


def _rotation(role: RoleInput, p: PlanParams, demand: dict[int, int]) -> tuple[str, dict]:
    weights = {wd: (W_PREFERRED_GAP if wd in p.preferred_gap_days else 1000) for wd in range(7)}
    res = solve(role.employees, p.start, p.end, demand, p.rules, p.time_limit_s,
                closed_weekdays=set(range(7)) - p.open_weekdays, deficit_weights=weights, workers=4,
                balance_gaps=True, balance_exclude=p.preferred_gap_days)
    return res.status, res.work


def plan(roles: list[RoleInput], p: PlanParams) -> dict:
    """Roda os três cenários para todas as funções da loja."""
    hours_before = p.previous_weekly_hours
    hours_after = p.rules.work_days_per_week * p.shift_hours
    demands = {r.key: _demand(r, p) for r in roles}

    # As funções são independentes: o motor roda em paralelo (CP-SAT libera o GIL).
    with ThreadPoolExecutor(max_workers=min(4, len(roles)) or 1) as pool:
        rotations = dict(zip([r.key for r in roles], pool.map(lambda r: _rotation(r, p, demands[r.key]), roles)))

    out_roles = []
    totals = {s: {"need_shifts": 0, "gap_shifts": 0, "gap_hours": 0.0} for s in ("simple", "rotation", "covered")}
    all_valid = True
    for r in roles:
        demand = demands[r.key]
        simple = _simple(r, p)
        status, rot = rotations[r.key]
        if status == "infeasible":
            rot = simple
        scen = {}
        for key, work in (("simple", simple), ("rotation", rot)):
            checks = validate_clt(work, r.employees, p)
            valid = all(c["ok"] for c in checks)
            all_valid &= valid
            scen[key] = {**_metrics(work, demand, p), "grid": _grid(work, r.employees), "checks": checks, "valid": valid}
        gaps = [{"date": x["date"], "slots": x["gap"], "hours": x["gap"] * p.shift_hours}
                for x in scen["rotation"]["days"] if x["gap"]]
        rate = r.daily_rate or 0
        cost = sum(g["slots"] for g in gaps) * rate * 1.15
        scen["covered"] = {
            "need_shifts": scen["rotation"]["need_shifts"], "gap_shifts": 0, "gap_hours": 0,
            "coverage_pct": 100.0, "vacancies": gaps,
            "vacancy_shifts": sum(g["slots"] for g in gaps),
            "vacancy_hours": round(sum(g["hours"] for g in gaps), 1),
            "estimated_cost": round(cost, 2) if rate else None,
            "valid": scen["rotation"]["valid"],
        }
        for s in ("simple", "rotation", "covered"):
            totals[s]["need_shifts"] += scen[s]["need_shifts"]
            totals[s]["gap_shifts"] += scen[s]["gap_shifts"]
            totals[s]["gap_hours"] += scen[s]["gap_hours"]
        out_roles.append({"key": r.key, "name": r.name, "people": len(r.employees), "daily_rate": r.daily_rate,
                          "demand": {WD[wd]: n for wd, n in demand.items() if n}, "engine_status": status,
                          "scenarios": scen})
    for s in totals.values():
        s["coverage_pct"] = round(100 * (s["need_shifts"] - s["gap_shifts"]) / s["need_shifts"], 1) if s["need_shifts"] else 100.0
        s["gap_hours"] = round(s["gap_hours"], 1)
    return {
        "period": {"start": p.start.isoformat(), "end": p.end.isoformat()},
        "params": {"open_weekdays": sorted(p.open_weekdays), "shift_start": p.shift_start.strftime("%H:%M"),
                   "shift_end": p.shift_end.strftime("%H:%M"), "shift_hours": p.shift_hours,
                   "break_minutes": p.break_minutes, "weekly_hours_limit": p.weekly_hours_limit,
                   "simple_closed_day": p.simple_closed_day, "preferred_gap_days": sorted(p.preferred_gap_days)},
        "hours_per_person": {"before_6x1": hours_before, "after_5x2": hours_after},
        "totals": totals,
        "valid": all_valid,
        "roles": out_roles,
    }
