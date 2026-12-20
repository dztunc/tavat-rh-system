from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..auth import current_claims
from ..db import user_tx
from ..scheduling.gaps import classify_days, team_peaks
from ..scheduling.service import fmt_time, generate_draft, require_team_manager, team_context, validate

router = APIRouter(tags=["escalas"])
HR = ["tenant_admin", "hr"]


async def _require_hr(conn, tenant_id: UUID):
    if not await conn.fetchval("select identity.has_role($1, $2)", tenant_id, HR):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Somente o RH pode fazer isso")


def month_bounds(month: str) -> tuple[date, date]:
    try:
        y, m = (int(p) for p in month.split("-"))
        start = date(y, m, 1)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Mês inválido (use AAAA-MM)") from exc
    end = (date(y + (m == 12), m % 12 + 1, 1)) - timedelta(days=1)
    return start, end


# ---------------------------------------------------------------- turnos e regras
class ShiftIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    start_time: time
    end_time: time
    break_minutes: int = Field(60, ge=0, le=240)


@router.get("/tenants/{tenant_id}/shifts")
async def list_shifts(tenant_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        rows = await conn.fetch(
            "select id, name, start_time, end_time, break_minutes from scheduling.shift_templates "
            "where tenant_id = $1 order by start_time", tenant_id)
    return [{**dict(r), "start_time": fmt_time(r["start_time"]), "end_time": fmt_time(r["end_time"])} for r in rows]


@router.post("/tenants/{tenant_id}/shifts", status_code=201)
async def create_shift(tenant_id: UUID, body: ShiftIn, claims: dict = Depends(current_claims)):
    if body.end_time <= body.start_time:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "O fim do turno deve ser depois do início")
    async with user_tx(claims) as conn:
        await _require_hr(conn, tenant_id)
        sid = await conn.fetchval(
            """insert into scheduling.shift_templates (tenant_id, name, start_time, end_time, break_minutes)
               values ($1, $2, $3, $4, $5) returning id""",
            tenant_id, body.name, body.start_time, body.end_time, body.break_minutes)
    return {"id": str(sid)}


class TeamSettingsIn(BaseModel):
    default_shift_id: UUID | None = None
    work_days_per_week: int = Field(5, ge=1, le=6)
    max_consecutive_days: int = Field(6, ge=1, le=7)
    sunday_off_every_weeks: int = Field(3, ge=1, le=7)
    marketplace_area_id: int | None = None
    marketplace_daily_rate: float | None = Field(None, ge=0)
    coverage: dict[int, int] = Field(default_factory=dict, description="dia da semana (0=domingo) -> mínimo")


@router.get("/tenants/{tenant_id}/teams/{team_id}/settings")
async def get_team_settings(tenant_id: UUID, team_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await require_team_manager(conn, tenant_id, team_id)
        ctx = await team_context(conn, tenant_id, team_id)
    s, r = ctx["settings"], ctx["rules"]
    return {
        "default_shift_id": s["default_shift_id"] if s else (ctx["shift"]["id"] if ctx["shift"] else None),
        "work_days_per_week": r.work_days_per_week, "max_consecutive_days": r.max_consecutive_days,
        "sunday_off_every_weeks": r.sunday_off_every_weeks,
        "marketplace_area_id": s["marketplace_area_id"] if s else None,
        "marketplace_daily_rate": float(s["marketplace_daily_rate"]) if s and s["marketplace_daily_rate"] else None,
        "coverage": {wd: ctx["coverage"].get(wd, 0) for wd in range(7)},
    }


@router.put("/tenants/{tenant_id}/teams/{team_id}/settings")
async def put_team_settings(tenant_id: UUID, team_id: UUID, body: TeamSettingsIn, claims: dict = Depends(current_claims)):
    if any(k not in range(7) or not 0 <= v <= 1000 for k, v in body.coverage.items()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Cobertura inválida")
    async with user_tx(claims) as conn:
        await require_team_manager(conn, tenant_id, team_id)
        await conn.execute(
            """insert into scheduling.team_settings (tenant_id, team_id, default_shift_id, work_days_per_week,
                 max_consecutive_days, sunday_off_every_weeks, marketplace_area_id, marketplace_daily_rate)
               values ($1, $2, $3, $4, $5, $6, $7, $8)
               on conflict (tenant_id, team_id) do update set default_shift_id = excluded.default_shift_id,
                 work_days_per_week = excluded.work_days_per_week, max_consecutive_days = excluded.max_consecutive_days,
                 sunday_off_every_weeks = excluded.sunday_off_every_weeks,
                 marketplace_area_id = excluded.marketplace_area_id,
                 marketplace_daily_rate = excluded.marketplace_daily_rate""",
            tenant_id, team_id, body.default_shift_id, body.work_days_per_week, body.max_consecutive_days,
            body.sunday_off_every_weeks, body.marketplace_area_id, body.marketplace_daily_rate)
        for wd, n in body.coverage.items():
            await conn.execute(
                """insert into scheduling.coverage_requirements (tenant_id, team_id, weekday, min_staff)
                   values ($1, $2, $3, $4) on conflict (tenant_id, team_id, weekday) do update set min_staff = $4""",
                tenant_id, team_id, wd, n)
    return {"ok": True}


# ---------------------------------------------------------------- dias de pico
# A empresa declara que num dia precisa de mais gente (data comemorativa, evento, inventário). O pico soma
# pessoas à cobertura daquele dia; a lacuna que nasce dele é "pico" e não "estrutural" (scheduling/gaps.py).
class PeakIn(BaseModel):
    peak_date: date
    extra_staff: int = Field(ge=1, le=1000)
    reason: str = Field(min_length=3, max_length=120)


@router.get("/tenants/{tenant_id}/teams/{team_id}/peaks")
async def list_peaks(tenant_id: UUID, team_id: UUID, start: date, end: date,
                     claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await require_team_manager(conn, tenant_id, team_id)
        rows = await conn.fetch(
            """select peak_date, extra_staff, reason from scheduling.demand_peaks
               where tenant_id = $1 and team_id = $2 and peak_date between $3 and $4 order by peak_date""",
            tenant_id, team_id, start, end)
    return [dict(r) for r in rows]


@router.put("/tenants/{tenant_id}/teams/{team_id}/peaks")
async def put_peak(tenant_id: UUID, team_id: UUID, body: PeakIn, claims: dict = Depends(current_claims)):
    if body.peak_date < date.today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "O dia de pico já passou")
    async with user_tx(claims) as conn:
        await require_team_manager(conn, tenant_id, team_id)
        try:
            await conn.execute(
                """insert into scheduling.demand_peaks (tenant_id, team_id, peak_date, extra_staff, reason, created_by)
                   values ($1, $2, $3, $4, $5, $6::uuid)
                   on conflict (tenant_id, team_id, peak_date) do update
                     set extra_staff = excluded.extra_staff, reason = excluded.reason""",
                tenant_id, team_id, body.peak_date, body.extra_staff, body.reason.strip(), claims["sub"])
        except asyncpg.CheckViolationError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Descreva o motivo do pico") from exc
    return {"ok": True}


@router.delete("/tenants/{tenant_id}/teams/{team_id}/peaks/{peak_date}")
async def delete_peak(tenant_id: UUID, team_id: UUID, peak_date: date, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await require_team_manager(conn, tenant_id, team_id)
        await conn.execute(
            "delete from scheduling.demand_peaks where tenant_id = $1 and team_id = $2 and peak_date = $3",
            tenant_id, team_id, peak_date)
    return {"ok": True}


# ---------------------------------------------------------------- ausências
class AbsenceIn(BaseModel):
    employee_id: UUID
    kind: Literal["vacation", "leave", "other"]
    start_date: date
    end_date: date
    note: str | None = None


@router.post("/tenants/{tenant_id}/absences", status_code=201)
async def create_absence(tenant_id: UUID, body: AbsenceIn, claims: dict = Depends(current_claims)):
    if body.end_date < body.start_date:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Data final antes da inicial")
    async with user_tx(claims) as conn:
        await _require_hr(conn, tenant_id)
        aid = await conn.fetchval(
            """insert into workforce.absences (tenant_id, employee_id, kind, start_date, end_date, note)
               values ($1, $2, $3, $4, $5, $6) returning id""",
            tenant_id, body.employee_id, body.kind, body.start_date, body.end_date, body.note)
    return {"id": str(aid)}


@router.get("/tenants/{tenant_id}/absences")
async def list_absences(tenant_id: UUID, month: str, claims: dict = Depends(current_claims)):
    start, end = month_bounds(month)
    async with user_tx(claims) as conn:
        rows = await conn.fetch(
            """select a.id, a.employee_id, e.full_name, a.kind, a.start_date, a.end_date, a.note
               from workforce.absences a join workforce.employees e on e.tenant_id = a.tenant_id and e.id = a.employee_id
               where a.tenant_id = $1 and a.start_date <= $3 and a.end_date >= $2 order by a.start_date""",
            tenant_id, start, end)
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- escalas
class GenerateIn(BaseModel):
    month: str | None = None
    start: date | None = None
    end: date | None = None
    notes: str | None = Field(None, max_length=500)


@router.post("/tenants/{tenant_id}/teams/{team_id}/schedules/generate")
async def generate(tenant_id: UUID, team_id: UUID, body: GenerateIn, claims: dict = Depends(current_claims)):
    start, end = month_bounds(body.month) if body.month else (body.start, body.end)
    if not start or not end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe o mês ou o período")
    return await generate_draft(claims, tenant_id, team_id, start, end, "engine", body.notes)


@router.get("/tenants/{tenant_id}/teams/{team_id}/schedules")
async def list_schedules(tenant_id: UUID, team_id: UUID, month: str, claims: dict = Depends(current_claims)):
    start, end = month_bounds(month)
    async with user_tx(claims) as conn:
        await require_team_manager(conn, tenant_id, team_id)
        rows = await conn.fetch(
            """select v.id, v.version_no, v.status, v.source, v.notes, v.created_at, v.published_at,
                      s.period_start, s.period_end, (v.stats ->> 'total_deficit')::int as total_deficit
               from scheduling.schedules s join scheduling.schedule_versions v on v.schedule_id = s.id
               where s.tenant_id = $1 and s.team_id = $2 and s.period_start <= $4 and s.period_end >= $3
                 and v.status <> 'discarded'
               order by v.version_no desc""", tenant_id, team_id, start, end)
    return [dict(r) for r in rows]


async def _version_grid(conn, tenant_id: UUID, version_id: UUID) -> dict:
    v = await conn.fetchrow(
        """select v.id, v.version_no, v.status, v.source, v.notes, v.stats, v.published_at,
                  s.id as schedule_id, s.team_id, s.period_start, s.period_end, t.name as team_name
           from scheduling.schedule_versions v
           join scheduling.schedules s on s.id = v.schedule_id
           join organization.teams t on t.tenant_id = s.tenant_id and t.id = s.team_id
           where v.tenant_id = $1 and v.id = $2""", tenant_id, version_id)
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Escala não encontrada")
    rows = await conn.fetch(
        """select a.employee_id::text, e.full_name, a.work_date, a.kind, a.start_time, a.end_time
           from scheduling.assignments a join workforce.employees e on e.tenant_id = a.tenant_id and e.id = a.employee_id
           where a.tenant_id = $1 and a.version_id = $2 order by e.full_name, a.work_date""", tenant_id, version_id)
    ctx = await team_context(conn, tenant_id, v["team_id"])
    # Ausências: dia -> quando foram registradas (para separar a lacuna imprevista da planejada).
    absent_at: dict[str, dict[date, datetime]] = {}
    for a in await conn.fetch(
        """select employee_id::text, start_date, end_date, created_at from workforce.absences
           where tenant_id = $1 and start_date <= $3 and end_date >= $2""",
        tenant_id, v["period_start"], v["period_end"]):
        d = a["start_date"]
        while d <= a["end_date"]:
            days_of = absent_at.setdefault(a["employee_id"], {})
            days_of[d] = min(days_of.get(d, a["created_at"]), a["created_at"])
            d += timedelta(days=1)
    absences = {e: set(ds) for e, ds in absent_at.items()}
    peaks = await team_peaks(conn, tenant_id, v["team_id"], v["period_start"], v["period_end"])
    extra = {d: p["extra"] for d, p in peaks.items() if v["period_start"] <= d <= v["period_end"]}
    conflicts = validate([dict(r) for r in rows], v["period_start"], v["period_end"], ctx["rules"],
                         ctx["coverage"], absences, extra)
    employees: dict[str, dict] = {}
    work_now: dict[date, set[str]] = {}
    for r in rows:
        emp = employees.setdefault(r["employee_id"], {"id": r["employee_id"], "name": r["full_name"], "days": {}})
        emp["days"][r["work_date"].isoformat()] = {
            "kind": r["kind"], "start": fmt_time(r["start_time"]), "end": fmt_time(r["end_time"])}
        if r["kind"] == "work":
            work_now.setdefault(r["work_date"], set()).add(r["employee_id"])
    # Remanejamentos: quem vem de outra equipe cobre o dia aqui; quem sai daqui para outra não cobre.
    moved_in: dict[date, int] = {}
    moved_out: dict[date, set[str]] = {}
    for t in await conn.fetch(
        """select employee_id::text, work_date, to_team_id = $2 as incoming from scheduling.transfers
           where tenant_id = $1 and status = 'planned' and (to_team_id = $2 or from_team_id = $2)
             and work_date between $3 and $4""", tenant_id, v["team_id"], v["period_start"], v["period_end"]):
        if t["incoming"]:
            moved_in[t["work_date"]] = moved_in.get(t["work_date"], 0) + 1
        else:
            moved_out.setdefault(t["work_date"], set()).add(t["employee_id"])
    days = []
    d = v["period_start"]
    while d <= v["period_end"]:
        need = ctx["coverage"].get((d.weekday() + 1) % 7, 0) + extra.get(d, 0)
        # Escalado(a) mas ausente (atestado, afastamento registrado depois) não cobre o dia.
        have = sum(1 for e in work_now.get(d, set())
                   if d not in absences.get(e, set()) and e not in moved_out.get(d, set())) + moved_in.get(d, 0)
        day = {"date": d.isoformat(), "need": need, "have": have, "deficit": max(0, need - have)}
        if d in peaks:
            day["peak"] = {"extra": peaks[d]["extra"], "reason": peaks[d]["reason"]}
        if moved_in.get(d):
            day["transfers_in"] = moved_in[d]
        days.append(day)
        d += timedelta(days=1)
    await classify_days(conn, tenant_id, dict(v), days, absent_at, peaks, work_now)
    acks = await conn.fetchval(
        "select count(*) from scheduling.acknowledgements where tenant_id = $1 and version_id = $2",
        tenant_id, version_id)
    return {
        "version": {k: v[k] for k in ("id", "version_no", "status", "source", "notes", "published_at",
                                      "schedule_id", "team_id", "team_name", "period_start", "period_end")},
        "stats": v["stats"], "employees": list(employees.values()), "days": days,
        "conflicts": conflicts, "acknowledged": acks,
        "shift": {"start": fmt_time(ctx["shift"]["start_time"]), "end": fmt_time(ctx["shift"]["end_time"])}
        if ctx["shift"] else None,
    }


@router.get("/tenants/{tenant_id}/versions/{version_id}")
async def get_version(tenant_id: UUID, version_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        return await _version_grid(conn, tenant_id, version_id)


class CellEdit(BaseModel):
    employee_id: UUID
    work_date: date
    kind: Literal["work", "off", "absence"]
    start_time: time | None = None
    end_time: time | None = None


@router.patch("/tenants/{tenant_id}/versions/{version_id}/assignments")
async def edit_assignments(tenant_id: UUID, version_id: UUID, edits: list[CellEdit],
                           claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        if not await conn.fetchval("select scheduling.can_manage_version($1, $2)", tenant_id, version_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta escala")
        st = await conn.fetchval("select status from scheduling.schedule_versions where id = $1", version_id)
        if st != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, "Somente rascunhos podem ser editados. Crie uma nova versão.")
        team_id = await conn.fetchval(
            "select s.team_id from scheduling.schedule_versions v join scheduling.schedules s on s.id = v.schedule_id "
            "where v.id = $1", version_id)
        shift = (await team_context(conn, tenant_id, team_id))["shift"]
        for e in edits:
            start = e.start_time or (shift["start_time"] if shift and e.kind == "work" else None)
            end = e.end_time or (shift["end_time"] if shift and e.kind == "work" else None)
            if e.kind != "work":
                start = end = None
            elif not start or not end:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe o horário do turno")
            await conn.execute(
                """insert into scheduling.assignments (tenant_id, version_id, employee_id, work_date, kind, start_time, end_time)
                   values ($1, $2, $3, $4, $5, $6, $7)
                   on conflict (version_id, employee_id, work_date) do update
                     set kind = excluded.kind, start_time = excluded.start_time, end_time = excluded.end_time""",
                tenant_id, version_id, e.employee_id, e.work_date, e.kind, start, end)
        return await _version_grid(conn, tenant_id, version_id)


@router.post("/tenants/{tenant_id}/versions/{version_id}/duplicate")
async def duplicate_version(tenant_id: UUID, version_id: UUID, claims: dict = Depends(current_claims)):
    """Cria um novo rascunho a partir de uma versão (para alterar uma escala já publicada)."""
    async with user_tx(claims) as conn:
        if not await conn.fetchval("select scheduling.can_manage_version($1, $2)", tenant_id, version_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta escala")
        sched = await conn.fetchval("select schedule_id from scheduling.schedule_versions where id = $1", version_id)
        new_id = await conn.fetchval(
            """insert into scheduling.schedule_versions (tenant_id, schedule_id, version_no, status, source, notes, created_by)
               select $1, $2, coalesce(max(version_no), 0) + 1, 'draft', 'manual', 'Cópia da versão ' ||
                      (select version_no from scheduling.schedule_versions where id = $3), $4::uuid
               from scheduling.schedule_versions where schedule_id = $2 returning id""",
            tenant_id, sched, version_id, claims["sub"])
        await conn.execute(
            """insert into scheduling.assignments (tenant_id, version_id, employee_id, work_date, kind, shift_id, start_time, end_time)
               select tenant_id, $2, employee_id, work_date, kind, shift_id, start_time, end_time
               from scheduling.assignments where version_id = $1""", version_id, new_id)
    return {"version_id": str(new_id)}


@router.post("/tenants/{tenant_id}/versions/{version_id}/publish")
async def publish(tenant_id: UUID, version_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        grid = await _version_grid(conn, tenant_id, version_id)
        if grid["version"]["status"] != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, "Somente rascunhos podem ser publicados")
        if not await conn.fetchval("select scheduling.can_manage_version($1, $2)", tenant_id, version_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta escala")
        errors = [c for c in grid["conflicts"] if c["severity"] == "error"]
        if errors:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                {"message": "Corrija os conflitos antes de publicar", "conflicts": errors})
        await conn.execute(
            "update scheduling.schedule_versions set status = 'superseded' where schedule_id = $1 and status = 'published'",
            grid["version"]["schedule_id"])
        await conn.execute(
            "update scheduling.schedule_versions set status = 'published', published_at = now(), published_by = $2::uuid "
            "where id = $1", version_id, claims["sub"])
        # Rascunhos antigos da mesma escala deixam de valer.
        await conn.execute(
            "update scheduling.schedule_versions set status = 'discarded' where schedule_id = $1 and status = 'draft'",
            grid["version"]["schedule_id"])
    from .. import inbox
    from ..db import system_tx
    async with system_tx() as conn:
        team = await conn.fetchval("select team_id from scheduling.schedules where id = $1", grid["version"]["schedule_id"])
        people = await inbox.team_employees(conn, tenant_id, team) if team else []
        await inbox.add(people, kind="schedule_published", tenant_id=tenant_id, path="/", conn=conn,
                        title="Sua escala foi publicada",
                        body="Confira seus dias de trabalho e folgas no app.", data={"version_id": str(version_id)})
    return {"ok": True, "warnings": [c for c in grid["conflicts"] if c["severity"] == "warning"],
            "notified": len(people)}


@router.post("/tenants/{tenant_id}/versions/{version_id}/discard")
async def discard(tenant_id: UUID, version_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        n = await conn.execute(
            "update scheduling.schedule_versions set status = 'discarded' where tenant_id = $1 and id = $2 and status = 'draft'",
            tenant_id, version_id)
    if n.endswith(" 0"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Somente rascunhos podem ser descartados")
    return {"ok": True}


# ---------------------------------------------------------------- colaborador
@router.get("/me/schedule")
async def my_schedule(start: date | None = None, end: date | None = None, claims: dict = Depends(current_claims)):
    start = start or date.today() - timedelta(days=7)
    end = end or start + timedelta(days=42)
    async with user_tx(claims) as conn:
        rows = await conn.fetch(
            """select a.tenant_id, t.name as company, a.version_id, a.work_date, a.kind, a.start_time, a.end_time,
                      exists (select 1 from scheduling.acknowledgements k
                              where k.version_id = a.version_id and k.employee_id = a.employee_id) as acknowledged,
                      a.employee_id
               from scheduling.assignments a
               join platform.tenants t on t.id = a.tenant_id
               join scheduling.schedule_versions v on v.id = a.version_id and v.status = 'published'
               where a.work_date between $1 and $2 and workforce.is_self(a.tenant_id, a.employee_id)
               order by a.work_date""", start, end)
        moves = await conn.fetch(
            """select x.work_date, t.name as team, b.name as branch from scheduling.transfers x
               join organization.teams t on t.tenant_id = x.tenant_id and t.id = x.to_team_id
               join organization.departments d on d.tenant_id = t.tenant_id and d.id = t.department_id
               join organization.branches b on b.tenant_id = d.tenant_id and b.id = d.branch_id
               where x.status = 'planned' and x.work_date between $1 and $2
                 and workforce.is_self(x.tenant_id, x.employee_id)""", start, end)
    moved = {m["work_date"]: f"Remanejado(a) para {m['branch']} · {m['team']}" for m in moves}
    pending = sorted({(str(r["tenant_id"]), str(r["version_id"])) for r in rows if not r["acknowledged"]})
    return {
        "days": [{"date": r["work_date"].isoformat(), "company": r["company"], "kind": r["kind"],
                  "start": fmt_time(r["start_time"]), "end": fmt_time(r["end_time"]),
                  "note": moved.get(r["work_date"]) if r["kind"] == "work" else None} for r in rows],
        "pending_acknowledgement": [{"tenant_id": t, "version_id": v} for t, v in pending],
    }


@router.post("/me/schedule/{tenant_id}/{version_id}/acknowledge")
async def acknowledge(tenant_id: UUID, version_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        emp = await conn.fetchval(
            "select id from workforce.employees where tenant_id = $1 and user_id = $2::uuid", tenant_id, claims["sub"])
        if not emp:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Vínculo não encontrado")
        await conn.execute(
            """insert into scheduling.acknowledgements (tenant_id, version_id, employee_id) values ($1, $2, $3)
               on conflict do nothing""", tenant_id, version_id, emp)
    return {"ok": True}
