"""Escalas: carrega dados com a identidade do usuário (RLS), roda o motor e grava rascunhos."""

from __future__ import annotations

import asyncio
from datetime import date, time, timedelta
from uuid import UUID

from ..billing import require_plan
from fastapi import HTTPException, status

from ..db import user_tx
from .engine import EmployeeInput, Rules, solve
from .gaps import team_peaks


def forbidden() -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta equipe")


async def require_team_manager(conn, tenant_id: UUID, team_id: UUID) -> None:
    if not await conn.fetchval("select scheduling.can_manage_team($1, $2)", tenant_id, team_id):
        raise forbidden()


async def team_context(conn, tenant_id: UUID, team_id: UUID) -> dict:
    s = await conn.fetchrow(
        "select * from scheduling.team_settings where tenant_id = $1 and team_id = $2", tenant_id, team_id)
    rules = Rules(
        work_days_per_week=s["work_days_per_week"] if s else 5,
        max_consecutive_days=s["max_consecutive_days"] if s else 6,
        sunday_off_every_weeks=s["sunday_off_every_weeks"] if s else 3,
    )
    shift = None
    if s and s["default_shift_id"]:
        shift = await conn.fetchrow(
            "select id, name, start_time, end_time from scheduling.shift_templates where tenant_id = $1 and id = $2",
            tenant_id, s["default_shift_id"])
    if shift is None:
        shift = await conn.fetchrow(
            "select id, name, start_time, end_time from scheduling.shift_templates where tenant_id = $1 "
            "order by created_at limit 1", tenant_id)
    coverage = {r["weekday"]: r["min_staff"] for r in await conn.fetch(
        "select weekday, min_staff from scheduling.coverage_requirements where tenant_id = $1 and team_id = $2",
        tenant_id, team_id)}
    return {"settings": s, "rules": rules, "shift": shift, "coverage": coverage}


async def _load_inputs(conn, tenant_id: UUID, team_id: UUID, start: date, end: date, schedule_id: UUID | None):
    emps = await conn.fetch(
        """select id, full_name from workforce.employees
           where tenant_id = $1 and team_id = $2 and status = 'active' order by full_name""",
        tenant_id, team_id)
    if not emps:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A equipe não tem colaboradores ativos")
    ids = [e["id"] for e in emps]

    absences: dict[UUID, set[date]] = {i: set() for i in ids}
    for a in await conn.fetch(
        """select employee_id, greatest(start_date, $3) as s, least(end_date, $4) as e from workforce.absences
           where tenant_id = $1 and employee_id = any($2::uuid[]) and start_date <= $4 and end_date >= $3""",
        tenant_id, ids, start, end):
        d = a["s"]
        while d <= a["e"]:
            absences[a["employee_id"]].add(d)
            d += timedelta(days=1)

    # Histórico publicado antes do período: dias e domingos seguidos trabalhados.
    hist = await conn.fetch(
        """select a.employee_id, a.work_date, a.kind = 'work' as worked
           from scheduling.assignments a
           join scheduling.schedule_versions v on v.id = a.version_id and v.status = 'published'
           where a.tenant_id = $1 and a.employee_id = any($2::uuid[])
             and a.work_date between $3::date - 28 and $3::date - 1""",
        tenant_id, ids, start)
    by_emp: dict[UUID, dict[date, bool]] = {}
    for h in hist:
        by_emp.setdefault(h["employee_id"], {})[h["work_date"]] = h["worked"]

    previous: dict[UUID, dict[date, bool]] = {}
    if schedule_id:
        for r in await conn.fetch(
            """select a.employee_id, a.work_date, a.kind = 'work' as worked from scheduling.assignments a
               join scheduling.schedule_versions v on v.id = a.version_id
               where v.schedule_id = $1 and v.status = 'published'""", schedule_id):
            previous.setdefault(r["employee_id"], {})[r["work_date"]] = r["worked"]

    inputs = []
    for e in emps:
        h = by_emp.get(e["id"], {})
        trailing = 0
        d = start - timedelta(days=1)
        while h.get(d):
            trailing += 1
            d -= timedelta(days=1)
        sundays = 0
        d = start - timedelta(days=(start.weekday() + 1) % 7 or 7)   # domingo anterior
        while h.get(d):
            sundays += 1
            d -= timedelta(days=7)
        inputs.append(EmployeeInput(
            id=str(e["id"]), name=e["full_name"], absences=absences[e["id"]],
            trailing_work_days=trailing, trailing_sundays_worked=sundays, previous=previous.get(e["id"], {}),
        ))
    return inputs


async def generate_draft(claims: dict, tenant_id: UUID, team_id: UUID, start: date, end: date,
                         source: str = "engine", notes: str | None = None) -> dict:
    if end < start or (end - start).days > 62:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Período inválido (máximo 2 meses)")

    async with user_tx(claims) as conn:
        await require_team_manager(conn, tenant_id, team_id)
        await require_plan(conn, tenant_id, "escala")
        ctx = await team_context(conn, tenant_id, team_id)
        if ctx["shift"] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Cadastre ao menos um turno antes de gerar a escala")
        schedule_id = await conn.fetchval(
            "select id from scheduling.schedules where tenant_id = $1 and team_id = $2 "
            "and period_start = $3 and period_end = $4", tenant_id, team_id, start, end)
        inputs = await _load_inputs(conn, tenant_id, team_id, start, end, schedule_id)
        peaks = await team_peaks(conn, tenant_id, team_id, start, end)

    # O solver roda fora da transação (pode levar alguns segundos).
    extra = {d: p["extra"] for d, p in peaks.items() if start <= d <= end}
    result = await asyncio.to_thread(solve, inputs, start, end, ctx["coverage"], ctx["rules"], 10.0,
                                     extra_need=extra)
    if result.status == "infeasible":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, result.messages[0])

    shift = ctx["shift"]
    async with user_tx(claims) as conn:
        schedule_id = await conn.fetchval(
            """insert into scheduling.schedules (tenant_id, team_id, period_start, period_end)
               values ($1, $2, $3, $4)
               on conflict (tenant_id, team_id, period_start, period_end) do update set period_end = excluded.period_end
               returning id""", tenant_id, team_id, start, end)
        version_no = await conn.fetchval(
            "select coalesce(max(version_no), 0) + 1 from scheduling.schedule_versions where schedule_id = $1",
            schedule_id)
        summary = result.summary()
        version_id = await conn.fetchval(
            """insert into scheduling.schedule_versions
                 (tenant_id, schedule_id, version_no, status, source, notes, stats, created_by)
               values ($1, $2, $3, 'draft', $4, $5, $6, $7::uuid) returning id""",
            tenant_id, schedule_id, version_no, source, notes, summary, claims["sub"])
        emp_ids, dates, kinds, starts, ends, shifts = [], [], [], [], [], []
        for inp in inputs:
            for d, works in result.work[inp.id].items():
                kind = "work" if works else ("absence" if d in inp.absences else "off")
                emp_ids.append(UUID(inp.id)); dates.append(d); kinds.append(kind)
                starts.append(shift["start_time"] if works else None)
                ends.append(shift["end_time"] if works else None)
                shifts.append(shift["id"] if works else None)
        await conn.execute(
            """insert into scheduling.assignments
                 (tenant_id, version_id, employee_id, work_date, kind, start_time, end_time, shift_id)
               select $1, $2, * from unnest($3::uuid[], $4::date[], $5::text[], $6::time[], $7::time[], $8::uuid[])""",
            tenant_id, version_id, emp_ids, dates, kinds, starts, ends, shifts)
    names = {i.id: i.name for i in inputs}
    return {
        "schedule_id": str(schedule_id), "version_id": str(version_id), "version_no": version_no,
        "summary": {**summary,
                    "sundays_off": {names[k]: v for k, v in summary["sundays_off"].items()},
                    "weekend_offs": {names[k]: v for k, v in summary["weekend_offs"].items()}},
    }


def validate(rows: list[dict], start: date, end: date, rules: Rules, coverage: dict[int, int],
             absences: dict[str, set[date]], extra_need: dict[date, int] | None = None) -> list[dict]:
    """Conflitos de uma versão (usado após edições manuais). severity: error | warning."""
    by_emp: dict[str, dict[date, dict]] = {}
    names: dict[str, str] = {}
    for r in rows:
        by_emp.setdefault(r["employee_id"], {})[r["work_date"]] = r
        names[r["employee_id"]] = r["full_name"]
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    out = []
    for eid, cells in by_emp.items():
        name = names[eid]
        run = 0
        for d in days:
            c = cells.get(d)
            works = bool(c and c["kind"] == "work")
            if works and d in absences.get(eid, set()):
                out.append({"severity": "error", "employee": name, "date": d.isoformat(),
                            "message": "Escalado(a) durante férias/afastamento"})
            run = run + 1 if works else 0
            if run == rules.max_consecutive_days + 1:
                out.append({"severity": "error", "employee": name, "date": d.isoformat(),
                            "message": f"Mais de {rules.max_consecutive_days} dias seguidos de trabalho"})
        for k in range(0, len(days)):
            week = days[k:k + 7]
            if len(week) == 7 and week[0].weekday() == 0:
                worked = sum(1 for d in week if cells.get(d, {}).get("kind") == "work")
                absent = sum(1 for d in week if d in absences.get(eid, set()))
                expected = max(0, rules.work_days_per_week - absent)
                if worked != expected:
                    out.append({"severity": "warning", "employee": name, "date": week[0].isoformat(),
                                "message": f"Semana com {worked} dia(s) de trabalho (esperado {expected})"})
        sundays = [cells.get(d, {}).get("kind") == "work" for d in days if d.weekday() == 6]
        n = rules.sunday_off_every_weeks
        for i in range(len(sundays) - n + 1):
            if all(sundays[i:i + n]):
                out.append({"severity": "warning", "employee": name, "date": None,
                            "message": f"{n} domingos seguidos sem folga"})
                break
    for d in days:
        need = coverage.get((d.weekday() + 1) % 7, 0) + (extra_need or {}).get(d, 0)
        have = sum(1 for eid, cells in by_emp.items()
                   if cells.get(d, {}).get("kind") == "work" and d not in absences.get(eid, set()))
        if have < need:
            out.append({"severity": "warning", "employee": None, "date": d.isoformat(),
                        "message": f"Cobertura {have}/{need}: faltam {need - have}"})
    return out


def fmt_time(t: time | None) -> str | None:
    return t.strftime("%H:%M") if t else None
