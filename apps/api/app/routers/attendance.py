"""Ponto dos colaboradores: controle de presença ligado à escala publicada (não é ponto oficial, REP-P).

O colaborador marca no app (hora do servidor, dentro do raio da unidade); o gerente compara com a escala, aprova o
que ficou pendente e os ajustes, e o RH exporta o mês para a folha.
"""
import csv
import io
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import attendance as att
from ..auth import current_claims
from ..db import system_tx, user_tx
from ..notify import notify_user
from .scheduling import month_bounds

router = APIRouter(tags=["ponto"])
KIND_LABEL = {"in": "Entrada", "break_start": "Saída para o intervalo", "break_end": "Volta do intervalo", "out": "Saída"}
REASON_LABEL = {"outside": "fora do raio da unidade", "no_location": "sem a localização do celular",
                "no_site": "unidade sem endereço no mapa"}


def _err(exc: Exception) -> str:
    return (exc.args[0] if exc.args else "Não foi possível agora").split("\n")[0]


async def _settings(conn, tenant_id) -> dict:
    r = await conn.fetchrow("select enabled, radius_m, tolerance_min from attendance.settings where tenant_id = $1", tenant_id)
    return dict(r) if r else {"enabled": False, "radius_m": 200, "tolerance_min": 5}


async def _me(conn, tenant_id, claims) -> asyncpg.Record:
    e = await conn.fetchrow("select id, full_name, team_id from workforce.employees where tenant_id = $1 and user_id = $2::uuid",
                            tenant_id, claims["sub"])
    if not e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Você não é colaborador desta empresa")
    return e


async def _can_manage(conn, tenant_id) -> None:
    ok = await conn.fetchval(
        "select identity.has_role($1, array['tenant_admin','hr','manager'])", tenant_id)
    if not ok:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Somente o RH ou o gerente da equipe")


def _default_break(start, end) -> int:
    """Sem turno cadastrado, o intervalo mínimo da CLT (art. 71): 1 h acima de 6 h, 15 min acima de 4 h."""
    span = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
    return 60 if span > 360 else 15 if span > 240 else 0


async def load_days(conn, tenant_id, employee_ids: list, start: date, end: date, tolerance: int) -> dict:
    """{employee_id: [Day]} de start a end (inclusive), com o que a RLS deixa ver."""
    plan = await conn.fetch(
        """select a.employee_id, a.work_date, a.kind, a.start_time, a.end_time, s.break_minutes
           from scheduling.assignments a
           join scheduling.schedule_versions v on v.id = a.version_id and v.status = 'published'
           left join scheduling.shift_templates s on s.tenant_id = a.tenant_id and s.id = a.shift_id
           where a.tenant_id = $1 and a.employee_id = any($2::uuid[]) and a.work_date between $3 and $4""",
        tenant_id, employee_ids, start, end)
    absences = await conn.fetch(
        """select employee_id, start_date, end_date from workforce.absences
           where tenant_id = $1 and employee_id = any($2::uuid[]) and end_date >= $3 and start_date <= $4""",
        tenant_id, employee_ids, start, end)
    punches = await conn.fetch(
        """select id, employee_id, work_date, kind, punched_at, source, status, receipt, superseded_by
           from attendance.punches where tenant_id = $1 and employee_id = any($2::uuid[]) and work_date between $3 and $4""",
        tenant_id, employee_ids, start, end)
    planned: dict = {}
    for r in plan:
        if r["kind"] == "work":
            br = r["break_minutes"] if r["break_minutes"] is not None else _default_break(r["start_time"], r["end_time"])
            p = att.Planned("work", r["start_time"], r["end_time"], br)
        else:
            p = att.Planned(r["kind"])
        planned.setdefault((r["employee_id"], r["work_date"]), p)
    for a in absences:
        d = max(a["start_date"], start)
        while d <= min(a["end_date"], end):
            planned[(a["employee_id"], d)] = att.Planned("absence")
            d += timedelta(days=1)
    valid: dict = {}
    pend: dict = {}
    for x in punches:
        key = (x["employee_id"], x["work_date"])
        if x["status"] == "pending":
            pend[key] = pend.get(key, 0) + 1
        if x["status"] in ("ok", "approved") and x["superseded_by"] is None:
            valid.setdefault(key, []).append(dict(x))
    now = datetime.now(att.TZ)
    out = {}
    for e in employee_ids:
        days, d = [], start
        while d <= end:
            days.append(att.summarize(d, planned.get((e, d)), valid.get((e, d), []), pend.get((e, d), 0), tolerance, now))
            d += timedelta(days=1)
        out[e] = days
    return out


# ================================================================ colaborador
@router.get("/me/attendance")
async def my_attendance(claims: dict = Depends(current_claims)):
    """Empresas em que a pessoa é colaboradora com o ponto ligado, e o dia de hoje em cada uma."""
    out = []
    async with user_tx(claims) as conn:
        emps = await conn.fetch(
            """select e.tenant_id, e.id, t.name as company from workforce.employees e
               join platform.tenants t on t.id = e.tenant_id
               where e.user_id = $1::uuid and e.status <> 'terminated'""", claims["sub"])
        today = await conn.fetchval("select attendance.local_date()")
        for e in emps:
            cfg = await _settings(conn, e["tenant_id"])
            if not cfg["enabled"]:
                continue
            day = (await load_days(conn, e["tenant_id"], [e["id"]], today, today, cfg["tolerance_min"]))[e["id"]][0]
            nxt = await conn.fetchval("select attendance.next_kinds($1, $2, $3)", e["tenant_id"], e["id"], today)
            all_today = await conn.fetch(
                """select id, kind, punched_at, status, reason, receipt, distance_m, source, superseded_by
                   from attendance.punches where tenant_id = $1 and employee_id = $2 and work_date = $3 order by punched_at""",
                e["tenant_id"], e["id"], today)
            adj = await conn.fetch(
                """select id, work_date, kind, proposed_at, reason, status, decision_note from attendance.adjustments
                   where tenant_id = $1 and employee_id = $2 and created_at > now() - interval '45 days'
                   order by created_at desc limit 10""", e["tenant_id"], e["id"])
            out.append({
                "tenant_id": str(e["tenant_id"]), "company": e["company"], "radius_m": cfg["radius_m"],
                "today": day.as_dict(), "next": list(nxt),
                "punches": [{"id": str(p["id"]), "kind": p["kind"], "kind_label": KIND_LABEL[p["kind"]],
                             "at": att._hm(p["punched_at"]), "status": p["status"],
                             "reason": REASON_LABEL.get(p["reason"]), "receipt": p["receipt"], "distance_m": p["distance_m"],
                             "source": p["source"], "superseded": p["superseded_by"] is not None} for p in all_today],
                "adjustments": [{"id": str(a["id"]), "date": a["work_date"].isoformat(), "kind_label": KIND_LABEL[a["kind"]],
                                 "at": att._hm(a["proposed_at"]), "reason": a["reason"], "status": a["status"],
                                 "note": a["decision_note"]} for a in adj],
            })
    return out


class PunchIn(BaseModel):
    kind: Literal["in", "break_start", "break_end", "out"]
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    accuracy: int | None = Field(None, ge=0, le=100000)


@router.post("/me/attendance/{tenant_id}/punch", status_code=201)
async def punch(tenant_id: UUID, body: PunchIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        try:
            r = await conn.fetchrow("select * from attendance.punch($1, $2, $3, $4, $5)",
                                    tenant_id, body.kind, body.lat, body.lng, body.accuracy)
        except asyncpg.InsufficientPrivilegeError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, _err(exc)) from exc
        except asyncpg.RaiseError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _err(exc)) from exc
        company = await conn.fetchval("select name from platform.tenants where id = $1", tenant_id)
        name = await conn.fetchval("select full_name from workforce.employees where id = $1", r["employee_id"])
        branch = await conn.fetchval("select name from organization.branches where id = $1", r["branch_id"])
    return {"id": str(r["id"]), "kind": r["kind"], "kind_label": KIND_LABEL[r["kind"]], "status": r["status"],
            "reason": REASON_LABEL.get(r["reason"]), "distance_m": r["distance_m"],
            # comprovante: quem, onde, quando (hora do servidor) e o código para conferir depois
            "receipt": {"code": r["receipt"], "company": company, "employee": name, "branch": branch,
                        "date": r["work_date"].isoformat(), "time": att._hm(r["punched_at"]),
                        "at": r["punched_at"].astimezone(att.TZ).isoformat()}}


class AdjustmentIn(BaseModel):
    work_date: date
    kind: Literal["in", "break_start", "break_end", "out"]
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    reason: str = Field(min_length=5, max_length=300)
    punch_id: UUID | None = None


@router.post("/me/attendance/{tenant_id}/adjustments", status_code=201)
async def request_adjustment(tenant_id: UUID, body: AdjustmentIn, claims: dict = Depends(current_claims)):
    h, m = (int(x) for x in body.time.split(":"))
    at = datetime.combine(body.work_date, datetime.min.time(), tzinfo=att.TZ).replace(hour=h, minute=m)
    async with user_tx(claims) as conn:
        try:
            aid = await conn.fetchval("select attendance.request_adjustment($1, $2, $3, $4, $5, $6)",
                                      tenant_id, body.work_date, body.kind, at, body.reason, body.punch_id)
        except asyncpg.InsufficientPrivilegeError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, _err(exc)) from exc
        except asyncpg.RaiseError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _err(exc)) from exc
    return {"id": str(aid)}


async def _mirror(conn, tenant_id, emp, month: str) -> dict:
    start, end = month_bounds(month)
    cfg = await _settings(conn, tenant_id)
    days = (await load_days(conn, tenant_id, [emp], start, end, cfg["tolerance_min"]))[emp]
    sig = await conn.fetchrow(
        """select signed_at, digest, summary from attendance.mirror_signatures
           where tenant_id = $1 and employee_id = $2 and month = $3 order by signed_at desc limit 1""",
        tenant_id, emp, start)
    tot = att.totals(days)
    current = _summary(days, tot)
    return {"month": start.isoformat()[:7], "days": [d.as_dict() for d in days], "totals": tot,
            "signed_at": sig["signed_at"].isoformat() if sig else None,
            # assinado e depois mudou (ajuste aprovado): pede nova assinatura
            "changed_since_signature": bool(sig) and sig["summary"] != current,
            "notice": "Controle de presença da empresa pela Tavat. Não substitui o registro de ponto oficial."}


def _summary(days: list, tot: dict) -> dict:
    return {"totals": tot, "days": [[d.date.isoformat(), d.as_dict()["first_in"], d.as_dict()["last_out"], d.worked_min]
                                    for d in days if d.punches or d.planned]}


@router.get("/me/attendance/{tenant_id}/mirror")
async def my_mirror(tenant_id: UUID, month: str = Query(pattern=r"^\d{4}-\d{2}$"), claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        e = await _me(conn, tenant_id, claims)
        return await _mirror(conn, tenant_id, e["id"], month)


class SignIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")


@router.post("/me/attendance/{tenant_id}/mirror/sign", status_code=201)
async def sign_mirror(tenant_id: UUID, body: SignIn, claims: dict = Depends(current_claims)):
    start, end = month_bounds(body.month)
    async with user_tx(claims) as conn:
        e = await _me(conn, tenant_id, claims)
        cfg = await _settings(conn, tenant_id)
        days = (await load_days(conn, tenant_id, [e["id"]], start, end, cfg["tolerance_min"]))[e["id"]]
        if any(d.pending for d in days):
            raise HTTPException(status.HTTP_409_CONFLICT, "Há marcações aguardando o gerente neste mês")
        try:
            r = await conn.fetchrow("select signed_at, digest from attendance.sign_mirror($1, $2, $3)",
                                    tenant_id, start, _summary(days, att.totals(days)))
        except asyncpg.RaiseError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _err(exc)) from exc
    return {"signed_at": r["signed_at"].isoformat(), "digest": r["digest"]}


# ================================================================ empresa
class SettingsIn(BaseModel):
    enabled: bool
    radius_m: int = Field(200, ge=50, le=2000)
    tolerance_min: int = Field(5, ge=0, le=10)


@router.get("/tenants/{tenant_id}/attendance/settings")
async def get_settings_(tenant_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _can_manage(conn, tenant_id)
        cfg = await _settings(conn, tenant_id)
        sites = await conn.fetchrow("select count(*) as total, count(location) as located from organization.branches "
                                    "where tenant_id = $1", tenant_id)
    return cfg | {"branches": sites["total"], "branches_located": sites["located"]}


@router.put("/tenants/{tenant_id}/attendance/settings")
async def put_settings(tenant_id: UUID, body: SettingsIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        if not await conn.fetchval("select identity.has_role($1, array['tenant_admin','hr'])", tenant_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Somente o administrador ou o RH")
    async with system_tx() as conn:
        await conn.execute(
            """insert into attendance.settings (tenant_id, enabled, radius_m, tolerance_min, updated_by, updated_at)
               values ($1, $2, $3, $4, $5::uuid, now())
               on conflict (tenant_id) do update set enabled = excluded.enabled, radius_m = excluded.radius_m,
                 tolerance_min = excluded.tolerance_min, updated_by = excluded.updated_by, updated_at = now()""",
            tenant_id, body.enabled, body.radius_m, body.tolerance_min, claims["sub"])
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'ATTENDANCE_SETTINGS', 'attendance.settings', $1, $3)""",
            tenant_id, claims["sub"], body.model_dump())
    return {"ok": True}


async def _scoped_employees(conn, tenant_id, team_id: UUID | None) -> list:
    return await conn.fetch(
        """select e.id, e.full_name, e.cpf, e.registration, e.team_id, t.name as team
           from workforce.employees e left join organization.teams t on t.tenant_id = e.tenant_id and t.id = e.team_id
           where e.tenant_id = $1 and e.status <> 'terminated' and ($2::uuid is null or e.team_id = $2)
             and scheduling.can_manage_team(e.tenant_id, e.team_id)
           order by t.name, e.full_name""", tenant_id, team_id)


@router.get("/tenants/{tenant_id}/attendance/report")
async def report(tenant_id: UUID, start: date, end: date, team_id: UUID | None = None,
                 claims: dict = Depends(current_claims)):
    if end < start or (end - start).days > 31:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Período de até 31 dias")
    async with user_tx(claims) as conn:
        await _can_manage(conn, tenant_id)
        cfg = await _settings(conn, tenant_id)
        emps = await _scoped_employees(conn, tenant_id, team_id)
        days = await load_days(conn, tenant_id, [e["id"] for e in emps], start, end, cfg["tolerance_min"])
        can_absence = await conn.fetchval("select identity.has_role($1, array['tenant_admin','hr'])", tenant_id)
    rows = []
    for e in emps:
        ds = days[e["id"]]
        rows.append({"employee_id": str(e["id"]), "name": e["full_name"], "team": e["team"],
                     "days": [d.as_dict() for d in ds], "totals": att.totals(ds)})
    counts: dict = {}
    for r in rows:
        for d in r["days"]:
            counts[d["status"]] = counts.get(d["status"], 0) + 1
    return {"enabled": cfg["enabled"], "tolerance_min": cfg["tolerance_min"], "employees": rows, "counts": counts,
            "can_register_absence": can_absence}


@router.get("/tenants/{tenant_id}/attendance/pending")
async def pending(tenant_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _can_manage(conn, tenant_id)
        punches = await conn.fetch(
            """select p.id, p.work_date, p.kind, p.punched_at, p.reason, p.distance_m, e.full_name, b.name as branch
               from attendance.punches p join workforce.employees e on e.id = p.employee_id
               left join organization.branches b on b.id = p.branch_id
               where p.tenant_id = $1 and p.status = 'pending' and not workforce.is_self(p.tenant_id, p.employee_id)
               order by p.punched_at""", tenant_id)
        adjs = await conn.fetch(
            """select a.id, a.work_date, a.kind, a.proposed_at, a.reason, a.punch_id, e.full_name,
                      (select att.punched_at from attendance.punches att where att.id = a.punch_id) as original_at
               from attendance.adjustments a join workforce.employees e on e.id = a.employee_id
               where a.tenant_id = $1 and a.status = 'pending' and not workforce.is_self(a.tenant_id, a.employee_id)
               order by a.created_at""", tenant_id)
    return {
        "punches": [{"id": str(p["id"]), "date": p["work_date"].isoformat(), "name": p["full_name"],
                     "kind_label": KIND_LABEL[p["kind"]], "at": att._hm(p["punched_at"]), "branch": p["branch"],
                     "reason": REASON_LABEL.get(p["reason"]), "distance_m": p["distance_m"]} for p in punches],
        "adjustments": [{"id": str(a["id"]), "date": a["work_date"].isoformat(), "name": a["full_name"],
                         "kind_label": KIND_LABEL[a["kind"]], "at": att._hm(a["proposed_at"]),
                         "original_at": att._hm(a["original_at"]), "reason": a["reason"]} for a in adjs],
    }


class DecideIn(BaseModel):
    approve: bool
    note: str | None = Field(None, max_length=300)


@router.post("/tenants/{tenant_id}/attendance/punches/{punch_id}/decide")
async def decide_punch(tenant_id: UUID, punch_id: UUID, body: DecideIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        try:
            r = await conn.fetchrow("select * from attendance.decide_punch($1, $2, $3)", punch_id, body.approve, body.note)
        except asyncpg.InsufficientPrivilegeError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, _err(exc)) from exc
        except asyncpg.RaiseError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _err(exc)) from exc
        if str(r["tenant_id"]) != str(tenant_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Marcação não encontrada")
    async with system_tx() as conn:
        uid = await conn.fetchval("select user_id from workforce.employees where id = $1", r["employee_id"])
        if uid:
            what = f"{KIND_LABEL[r['kind']]} de {r['work_date'].strftime('%d/%m')} às {att._hm(r['punched_at'])}"
            await notify_user(conn, uid, template="attendance_decided", tenant_id=tenant_id, mandatory=False, path="/",
                              subject="Marcação aprovada" if body.approve else "Marcação recusada",
                              body=f"{what}: {'aprovada' if body.approve else 'recusada'} pelo gerente."
                                   + (f" Observação: {body.note}" if body.note else ""), cta="Ver o ponto")
    return {"ok": True, "status": r["status"]}


@router.post("/tenants/{tenant_id}/attendance/adjustments/{adjustment_id}/decide")
async def decide_adjustment(tenant_id: UUID, adjustment_id: UUID, body: DecideIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        try:
            a = await conn.fetchrow("select * from attendance.decide_adjustment($1, $2, $3)",
                                    adjustment_id, body.approve, body.note)
        except asyncpg.InsufficientPrivilegeError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, _err(exc)) from exc
        except asyncpg.RaiseError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _err(exc)) from exc
        if str(a["tenant_id"]) != str(tenant_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido não encontrado")
    async with system_tx() as conn:
        uid = await conn.fetchval("select user_id from workforce.employees where id = $1", a["employee_id"])
        if uid:
            await notify_user(conn, uid, template="attendance_decided", tenant_id=tenant_id, mandatory=False, path="/",
                              subject="Ajuste de ponto aprovado" if body.approve else "Ajuste de ponto recusado",
                              body=f"{KIND_LABEL[a['kind']]} de {a['work_date'].strftime('%d/%m')} às {att._hm(a['proposed_at'])}: "
                                   f"{'aprovado' if body.approve else 'recusado'}." + (f" Observação: {body.note}" if body.note else ""),
                              cta="Ver o ponto")
    return {"ok": True, "status": a["status"]}


class AbsenceIn(BaseModel):
    employee_id: UUID
    work_date: date


@router.post("/tenants/{tenant_id}/attendance/absence", status_code=201)
async def register_absence(tenant_id: UUID, body: AbsenceIn, claims: dict = Depends(current_claims)):
    """Falta sem marcação vira ausência registrada pelo RH (a sugestão aparece no relatório)."""
    async with user_tx(claims) as conn:
        if not await conn.fetchval("select identity.has_role($1, array['tenant_admin','hr'])", tenant_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Somente o RH registra ausências")
        if await conn.fetchval(
                """select exists (select 1 from workforce.absences where tenant_id = $1 and employee_id = $2
                   and $3 between start_date and end_date)""", tenant_id, body.employee_id, body.work_date):
            raise HTTPException(status.HTTP_409_CONFLICT, "Já existe ausência neste dia")
        aid = await conn.fetchval(
            """insert into workforce.absences (tenant_id, employee_id, kind, start_date, end_date, note)
               values ($1, $2, 'other', $3, $3, 'Falta sem marcação de ponto') returning id""",
            tenant_id, body.employee_id, body.work_date)
    return {"id": str(aid)}


@router.get("/tenants/{tenant_id}/attendance/employees/{employee_id}/mirror")
async def employee_mirror(tenant_id: UUID, employee_id: UUID, month: str = Query(pattern=r"^\d{4}-\d{2}$"),
                          claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _can_manage(conn, tenant_id)
        if not await conn.fetchval(
                "select scheduling.can_manage_team($1, workforce.employee_team($1, $2))", tenant_id, employee_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Colaborador não encontrado")
        return await _mirror(conn, tenant_id, employee_id, month)


@router.get("/tenants/{tenant_id}/attendance/export.csv")
async def export_csv(tenant_id: UUID, month: str = Query(pattern=r"^\d{4}-\d{2}$"), team_id: UUID | None = None,
                     claims: dict = Depends(current_claims)):
    """Mês por pessoa e dia, para a folha. Separador ';' e vírgula decimal, como o Excel em português espera."""
    start, end = month_bounds(month)
    async with user_tx(claims) as conn:
        if not await conn.fetchval("select identity.has_role($1, array['tenant_admin','hr'])", tenant_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Somente o administrador ou o RH exporta o ponto")
        cfg = await _settings(conn, tenant_id)
        emps = await _scoped_employees(conn, tenant_id, team_id)
        days = await load_days(conn, tenant_id, [e["id"] for e in emps], start, end, cfg["tolerance_min"])
        signed = {r["employee_id"]: r["signed_at"] for r in await conn.fetch(
            """select distinct on (employee_id) employee_id, signed_at from attendance.mirror_signatures
               where tenant_id = $1 and month = $2 order by employee_id, signed_at desc""", tenant_id, start)}
    async with system_tx() as conn:
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'ATTENDANCE_EXPORT', 'attendance.punches', $1, $3)""",
            tenant_id, claims["sub"], {"month": month, "team_id": str(team_id) if team_id else None, "people": len(emps)})
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["matricula", "cpf", "nome", "equipe", "data", "escala", "inicio_previsto", "fim_previsto", "entrada",
                "saida", "intervalo", "trabalhado", "atraso", "saida_antecipada", "a_mais", "situacao", "espelho_assinado"])
    for e in emps:
        for d in days[e["id"]]:
            x = d.as_dict()
            if not d.planned and not d.punches:
                continue
            w.writerow([e["registration"] or "", e["cpf"], e["full_name"], e["team"] or "", x["date"],
                        {"work": "trabalho", "off": "folga", "absence": "ausencia"}.get(x["planned_kind"] or "", ""),
                        x["planned_start"] or "", x["planned_end"] or "", x["first_in"] or "", x["last_out"] or "",
                        att.hmin(d.break_min), att.hmin(d.worked_min), att.hmin(d.late_min), att.hmin(d.early_min),
                        att.hmin(d.extra_min), x["status_label"],
                        signed[e["id"]].astimezone(att.TZ).strftime("%d/%m/%Y %H:%M") if e["id"] in signed else ""])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="ponto-{month}.csv"'})
