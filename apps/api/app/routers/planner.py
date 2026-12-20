"""Planejamento da loja na 5x2: simular cenários, ver pendências e transformá-las em escala + vagas.

Fluxo: o RH escolhe a unidade e o mês -> a API roda os cenários (simples, revezamento, coberto) para
cada função (equipe) da unidade -> o RH decide, lacuna por lacuna, se cobre com remanejamento interno
(alguém da empresa com sobra naquele dia) ou com vaga no marketplace -> "aplicar" cria os rascunhos
de escala, os remanejamentos e as vagas. Publicar a escala continua sendo uma ação separada.
"""

import asyncio
from datetime import date, time, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..auth import current_claims
from ..billing import entitlements, require_plan
from ..db import user_tx
from ..scheduling.engine import EmployeeInput, Rules
from ..scheduling.gaps import STRUCTURAL_MAX_WEEKS, blocked_message, structural_streak
from ..scheduling.planner import PlanParams, RoleInput, dbwd, plan
from .marketplace import OpportunityIn, activation_state, create_opportunity, service_title
from .scheduling import month_bounds

router = APIRouter(tags=["planner"])


async def _require_hr(conn, tenant_id: UUID):
    if not await conn.fetchval("select identity.has_role($1, array['tenant_admin', 'hr'])", tenant_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Somente RH e administradores")


class PlanIn(BaseModel):
    month: str
    open_weekdays: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5, 6])
    shift_start: time = time(9, 0)
    shift_hours: float = Field(8.0, gt=0, le=12)
    break_minutes: int = Field(60, ge=0, le=240)
    weekly_hours_limit: float = Field(44.0, gt=0, le=60)
    previous_weekly_hours: float = Field(44.0, gt=0, le=60)
    simple_closed_day: int = Field(6, ge=0, le=6)
    preferred_gap_days: list[int] = Field(default_factory=list)
    demand: dict[str, dict[int, int]] = Field(default_factory=dict, description="team_id -> {dia: pessoas}")
    daily_rate: dict[str, float] = Field(default_factory=dict, description="team_id -> diária")
    monthly_salary: dict[str, float] = Field(default_factory=dict, description="team_id -> salário mensal")
    charges_pct: float = Field(70.0, ge=0, le=200, description="encargos e benefícios na contratação (%)")


@router.get("/tenants/{tenant_id}/entitlements")
async def tenant_entitlements(tenant_id: UUID, claims: dict = Depends(current_claims)):
    """Plano da empresa, limite de pessoas, uso e validade (para o aviso no topo do painel)."""
    async with user_tx(claims) as conn:
        if not await conn.fetchval("select identity.is_member($1)", tenant_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem acesso a esta empresa")
        return await entitlements(conn, tenant_id)


@router.get("/tenants/{tenant_id}/planner/branches")
async def planner_branches(tenant_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require_hr(conn, tenant_id)
        rows = await conn.fetch(
            """select b.id as branch_id, b.name as branch, t.id as team_id, t.name as team, t.job_role,
                      (select count(*)::int from workforce.employees e where e.tenant_id = t.tenant_id
                        and e.team_id = t.id and e.status = 'active') as people,
                      ts.marketplace_daily_rate as daily_rate
               from organization.branches b
               join organization.departments d on d.tenant_id = b.tenant_id and d.branch_id = b.id
               join organization.teams t on t.tenant_id = d.tenant_id and t.department_id = d.id
               left join scheduling.team_settings ts on ts.tenant_id = t.tenant_id and ts.team_id = t.id
               where b.tenant_id = $1 order by b.name, t.name""", tenant_id)
    out: dict = {}
    for r in rows:
        b = out.setdefault(str(r["branch_id"]), {"id": str(r["branch_id"]), "name": r["branch"], "teams": []})
        b["teams"].append({"id": str(r["team_id"]), "name": r["team"], "job_role": r["job_role"], "people": r["people"],
                           "daily_rate": float(r["daily_rate"]) if r["daily_rate"] is not None else None})
    return list(out.values())


@router.post("/tenants/{tenant_id}/branches/{branch_id}/plans", status_code=201)
async def simulate(tenant_id: UUID, branch_id: UUID, body: PlanIn, claims: dict = Depends(current_claims)):
    start, end = month_bounds(body.month)
    open_days = {d for d in body.open_weekdays if 0 <= d <= 6}
    if not open_days:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha ao menos um dia de atendimento")
    async with user_tx(claims) as conn:
        await _require_hr(conn, tenant_id)
        await require_plan(conn, tenant_id, "planejamento")
        teams = await conn.fetch(
            """select t.id, t.name, ts.marketplace_daily_rate, ts.sunday_off_every_weeks, ts.max_consecutive_days
               from organization.teams t
               join organization.departments d on d.tenant_id = t.tenant_id and d.id = t.department_id
               left join scheduling.team_settings ts on ts.tenant_id = t.tenant_id and ts.team_id = t.id
               where t.tenant_id = $1 and d.branch_id = $2 order by t.name""", tenant_id, branch_id)
        emps = await conn.fetch(
            """select id, full_name, team_id from workforce.employees
               where tenant_id = $1 and status = 'active' and team_id = any($2::uuid[]) order by full_name""",
            tenant_id, [t["id"] for t in teams])
        abs_rows = await conn.fetch(
            """select employee_id, start_date, end_date from workforce.absences
               where tenant_id = $1 and start_date <= $3 and end_date >= $2""", tenant_id, start, end)
    absences: dict = {}
    for a in abs_rows:
        d = max(a["start_date"], start)
        while d <= min(a["end_date"], end):
            absences.setdefault(a["employee_id"], set()).add(d)
            d += timedelta(days=1)
    roles = []
    rules = Rules()
    for t in teams:
        people = [EmployeeInput(str(e["id"]), e["full_name"], absences.get(e["id"], set()))
                  for e in emps if e["team_id"] == t["id"]]
        if not people:
            continue
        if t["sunday_off_every_weeks"]:
            rules = Rules(sunday_off_every_weeks=t["sunday_off_every_weeks"],
                          max_consecutive_days=t["max_consecutive_days"])
        rate = body.daily_rate.get(str(t["id"]))
        if rate is None and t["marketplace_daily_rate"] is not None:
            rate = float(t["marketplace_daily_rate"])
        salary = body.monthly_salary.get(str(t["id"]))
        roles.append(RoleInput(str(t["id"]), t["name"], people, body.demand.get(str(t["id"])), rate,
                               salary if salary and salary > 0 else None))
    if not roles:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Esta unidade não tem equipes com colaboradores ativos")
    params = PlanParams(start, end, open_days, body.shift_start, body.shift_hours, body.break_minutes,
                        body.weekly_hours_limit, body.previous_weekly_hours, body.simple_closed_day,
                        set(body.preferred_gap_days), rules, charges_pct=body.charges_pct)
    result = await asyncio.to_thread(plan, roles, params)
    async with user_tx(claims) as conn:
        pid = await conn.fetchval(
            """insert into scheduling.plans (tenant_id, branch_id, period_start, period_end, params, result, created_by)
               values ($1, $2, $3, $4, $5, $6, $7::uuid) returning id""",
            tenant_id, branch_id, start, end, body.model_dump(mode="json"), result, claims["sub"])
    return {"id": str(pid), **result}


@router.get("/tenants/{tenant_id}/plans")
async def list_plans(tenant_id: UUID, branch_id: UUID | None = None, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require_hr(conn, tenant_id)
        rows = await conn.fetch(
            """select p.id, p.branch_id, b.name as branch, p.period_start, p.status, p.created_at,
                      p.result -> 'totals' as totals, p.params -> 'preferred_gap_days' as preferred_gap_days
               from scheduling.plans p join organization.branches b on b.tenant_id = p.tenant_id and b.id = p.branch_id
               where p.tenant_id = $1 and ($2::uuid is null or p.branch_id = $2)
               order by p.created_at desc limit 30""", tenant_id, branch_id)
    return [dict(r) for r in rows]


@router.get("/tenants/{tenant_id}/plans/{plan_id}")
async def get_plan(tenant_id: UUID, plan_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require_hr(conn, tenant_id)
        p = await conn.fetchrow("select * from scheduling.plans where tenant_id = $1 and id = $2", tenant_id, plan_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Planejamento não encontrado")
    return {"id": str(p["id"]), "status": p["status"], "params": p["params"], **p["result"]}


async def internal_candidates(conn, tenant_id: UUID, team_id: UUID, day: date) -> list[dict]:
    """Quem pode ser remanejado(a) para a equipe naquele dia sem ferir a 5x2 nem descobrir a própria equipe.

    Regras: mesma função (job_role), outra equipe, escalado(a) para TRABALHAR naquele dia numa escala
    publicada (ou no rascunho mais recente) e a equipe de origem com sobra (tem mais gente do que precisa).
    """
    role = await conn.fetchval("select job_role from organization.teams where tenant_id = $1 and id = $2",
                               tenant_id, team_id)
    if not role:
        return []
    rows = await conn.fetch(
        """with v as (
             select distinct on (s.team_id) s.team_id, v.id as version_id, v.status
             from scheduling.schedules s join scheduling.schedule_versions v on v.schedule_id = s.id
             join organization.teams t on t.tenant_id = s.tenant_id and t.id = s.team_id
             where s.tenant_id = $1 and t.job_role = $2 and s.team_id <> $3
               and $4 between s.period_start and s.period_end and v.status in ('published', 'draft')
             order by s.team_id, (v.status = 'published') desc, v.version_no desc
           ), working as (
             select v.team_id, v.status, a.employee_id from v
             join scheduling.assignments a on a.version_id = v.version_id and a.work_date = $4 and a.kind = 'work'
           ), surplus as (
             select w.team_id, count(*) - coalesce(c.min_staff, 0) as spare
             from working w left join scheduling.coverage_requirements c
               on c.tenant_id = $1 and c.team_id = w.team_id and c.weekday = extract(dow from $4::date)
             group by w.team_id, c.min_staff
           )
           select e.id, e.full_name, e.job_title, t.name as team, b.name as branch, w.status as schedule_status,
                  s.spare
           from working w join surplus s on s.team_id = w.team_id and s.spare > 0
           join workforce.employees e on e.tenant_id = $1 and e.id = w.employee_id
           join organization.teams t on t.tenant_id = $1 and t.id = w.team_id
           join organization.departments d on d.tenant_id = $1 and d.id = t.department_id
           join organization.branches b on b.tenant_id = $1 and b.id = d.branch_id
           where not exists (select 1 from scheduling.transfers x where x.employee_id = e.id and x.work_date = $4
                             and x.status = 'planned')
           order by b.name, t.name, e.full_name""", tenant_id, role, team_id, day)
    return [{**dict(r), "id": str(r["id"])} for r in rows]


@router.get("/tenants/{tenant_id}/plans/{plan_id}/internal")
async def plan_internal(tenant_id: UUID, plan_id: UUID, team_id: UUID, day: date,
                        claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require_hr(conn, tenant_id)
        return await internal_candidates(conn, tenant_id, team_id, day)


class VacancyDecision(BaseModel):
    team_id: UUID
    date: date
    slots: int = Field(ge=1, le=500)
    source: Literal["marketplace", "internal", "none"]
    employee_ids: list[UUID] = Field(default_factory=list)


class ApplyIn(BaseModel):
    scenario: Literal["rotation", "simple"] = "rotation"
    vacancies: list[VacancyDecision] = Field(default_factory=list)


@router.post("/tenants/{tenant_id}/plans/{plan_id}/apply")
async def apply_plan(tenant_id: UUID, plan_id: UUID, body: ApplyIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require_hr(conn, tenant_id)
        await require_plan(conn, tenant_id, "planejamento")
        p = await conn.fetchrow("select * from scheduling.plans where tenant_id = $1 and id = $2 for update",
                                tenant_id, plan_id)
        if p is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Planejamento não encontrado")
        if p["status"] == "applied":
            raise HTTPException(status.HTTP_409_CONFLICT, "Este planejamento já foi aplicado. Simule de novo.")
        result, params = p["result"], p["result"]["params"]
        start, end = p["period_start"], p["period_end"]
        shift_start = time.fromisoformat(params["shift_start"])
        shift_end = time.fromisoformat(params["shift_end"])
        roles = {r["key"]: r for r in result["roles"]}

        # 1) Rascunhos de escala, um por equipe.
        drafts = []
        for key, r in roles.items():
            team_id = UUID(key)
            sched = await conn.fetchval(
                """insert into scheduling.schedules (tenant_id, team_id, period_start, period_end) values ($1, $2, $3, $4)
                   on conflict (tenant_id, team_id, period_start, period_end) do update set period_end = excluded.period_end
                   returning id""", tenant_id, team_id, start, end)
            vno = await conn.fetchval(
                "select coalesce(max(version_no), 0) + 1 from scheduling.schedule_versions where schedule_id = $1", sched)
            sc = r["scenarios"][body.scenario]
            stats = {"total_deficit": sc["gap_shifts"], "coverage_pct": sc["coverage_pct"], "plan_id": str(plan_id)}
            label = "5x2 simples" if body.scenario == "simple" else "revezamento"
            vid = await conn.fetchval(
                """insert into scheduling.schedule_versions (tenant_id, schedule_id, version_no, status, source, notes, stats, created_by)
                   values ($1, $2, $3, 'draft', 'engine', $4, $5, $6::uuid) returning id""",
                tenant_id, sched, vno, f"Planejamento ({label})", stats, claims["sub"])
            ids, dates, kinds, starts, ends = [], [], [], [], []
            for emp in sc["grid"]:
                for d, k in emp["days"].items():
                    ids.append(UUID(emp["id"])); dates.append(date.fromisoformat(d)); kinds.append(k)
                    starts.append(shift_start if k == "work" else None)
                    ends.append(shift_end if k == "work" else None)
            await conn.execute(
                """insert into scheduling.assignments (tenant_id, version_id, employee_id, work_date, kind, start_time, end_time)
                   select $1, $2, * from unnest($3::uuid[], $4::date[], $5::text[], $6::time[], $7::time[])""",
                tenant_id, vid, ids, dates, kinds, starts, ends)
            drafts.append({"team_id": key, "team": r["name"], "version_id": str(vid), "version_no": vno})
        version_of = {d["team_id"]: UUID(d["version_id"]) for d in drafts}

        # 2) Lacunas: remanejamento interno ou vaga no marketplace (só com o marketplace ativado).
        if any(v.source == "marketplace" for v in body.vacancies) and not (await activation_state(conn, tenant_id))["active"]:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "O marketplace não está ativado para a sua empresa. Escolha outra forma de resolver.")
        transfers, opportunities, blocked, skipped = [], [], [], 0
        branch = p["branch_id"]
        for v in sorted(body.vacancies, key=lambda x: x.date):   # em ordem: o corte conta os rascunhos anteriores
            key = str(v.team_id)
            if key not in roles:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Equipe fora deste planejamento")
            gap = next((x for x in roles[key]["scenarios"][body.scenario]["days"] if x["date"] == v.date.isoformat()), None)
            if gap is None or v.slots > gap["gap"]:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    f"{roles[key]['name']} em {v.date:%d/%m}: no máximo {gap['gap'] if gap else 0} vaga(s)")
            if v.source == "none":
                skipped += v.slots
                continue
            if v.source == "internal":
                allowed = {c["id"]: c for c in await internal_candidates(conn, tenant_id, v.team_id, v.date)}
                if not v.employee_ids or len(v.employee_ids) > v.slots:
                    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha quem será remanejado(a)")
                for eid in v.employee_ids:
                    c = allowed.get(str(eid))
                    if c is None:
                        raise HTTPException(status.HTTP_409_CONFLICT,
                                            "Essa pessoa não pode ser remanejada nesse dia (folga dela ou a equipe dela ficaria descoberta)")
                    from_team = await conn.fetchval("select team_id from workforce.employees where id = $1", eid)
                    await conn.execute(
                        """insert into scheduling.transfers (tenant_id, employee_id, from_team_id, to_team_id, work_date, plan_id, created_by)
                           values ($1, $2, $3, $4, $5, $6, $7::uuid)""",
                        tenant_id, eid, from_team, v.team_id, v.date, plan_id, claims["sub"])
                    transfers.append({"employee": c["full_name"], "from": f"{c['branch']} · {c['team']}",
                                      "to": roles[key]["name"], "date": v.date.isoformat()})
                continue
            settings = await conn.fetchrow(
                "select marketplace_area_id, marketplace_daily_rate from scheduling.team_settings where tenant_id = $1 and team_id = $2",
                tenant_id, v.team_id)
            rate = roles[key]["daily_rate"] or (float(settings["marketplace_daily_rate"]) if settings and settings["marketplace_daily_rate"] else None)
            area = settings["marketplace_area_id"] if settings else None
            if not rate or not area:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    f"Defina a área e a diária da equipe {roles[key]['name']} (Regras da equipe)")
            if v.date < date.today():
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Não é possível abrir vaga em data passada")
            # Lacuna do planejamento já nasce na escala planejada: é estrutural e passa pelo corte das 3 semanas.
            if await structural_streak(conn, tenant_id, v.team_id, v.date) > STRUCTURAL_MAX_WEEKS:
                blocked.append({"team": roles[key]["name"], "date": v.date.isoformat(), "slots": v.slots,
                                "message": blocked_message(v.date)})
                continue
            oid = await create_opportunity(conn, tenant_id, OpportunityIn(
                title=await service_title(conn, area, v.date), area_id=area, work_date=v.date,
                start_time=shift_start, end_time=shift_end, slots=v.slots, daily_rate=rate, branch_id=branch,
                team_id=v.team_id, description="Demanda pontual de atendimento neste dia."),
                claims["sub"], "coverage_gap", version_of[key], draft=True, gap_kind="structural")
            opportunities.append({"id": str(oid), "team": roles[key]["name"], "date": v.date.isoformat(), "slots": v.slots})
        await conn.execute("update scheduling.plans set status = 'applied', applied_at = now() where id = $1", plan_id)
    return {"drafts": drafts, "transfers": transfers, "opportunities": opportunities, "blocked": blocked,
            "left_open": skipped}
