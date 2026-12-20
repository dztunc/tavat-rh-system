"""Relatórios da empresa (fase 2, item 5).

Uma tela com filtros comuns (período, unidade, equipe), prévia na tela e exportação em CSV (`;` e BOM, abre no
Excel em português). Regras:
  * relatórios da escala exigem o recurso "relatorios" do plano; os do marketplace, o marketplace ativado (é outro
    produto, sem mensalidade); o do ponto, o ponto ligado;
  * o gerente vê só as equipes dele (scheduling.can_manage_team), o resto fica com a RLS;
  * o marketplace nunca mostra dados pessoais do profissional além do nome de exibição.
Os períodos são curtos (até 62 dias), então tudo sai na hora; geração no worker fica para quando houver volume.
"""
import csv
import io
from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response

from .. import attendance as att
from ..auth import current_claims
from ..db import system_tx, user_tx
from ..scheduling.gaps import team_peaks
from ..scheduling.service import fmt_time
from .attendance import _settings as attendance_settings, load_days

router = APIRouter(tags=["relatorios"])
WD = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
SCALE_ROLES = ["tenant_admin", "hr", "manager"]
MARKET_ROLES = ["tenant_admin", "hr", "manager", "buyer", "finance"]

CATALOG = [
    {"key": "escala", "group": "Escala", "title": "Escala publicada",
     "desc": "Quem trabalha quando, por unidade e equipe. Dá para imprimir para o mural.", "needs": "relatorios"},
    {"key": "cobertura", "group": "Escala", "title": "Cobertura por dia",
     "desc": "Mínimo pedido, escalados, falta e quanto da falta o marketplace cobriu.", "needs": "relatorios"},
    {"key": "folgas", "group": "Escala", "title": "Folgas e domingos por pessoa",
     "desc": "Dias trabalhados, folgas, domingos e a maior sequência de dias seguidos.", "needs": "relatorios"},
    {"key": "ausencias", "group": "Escala", "title": "Ausências",
     "desc": "Férias, afastamentos e faltas registradas no período.", "needs": "relatorios"},
    {"key": "ciencia", "group": "Escala", "title": "Ciência da escala",
     "desc": "Quem já confirmou que viu a escala publicada e quem ainda não.", "needs": "relatorios"},
    {"key": "ponto", "group": "Ponto", "title": "Ponto do período",
     "desc": "Previsto e realizado por pessoa: atrasos, saídas antecipadas, faltas e tempo a mais.", "needs": "ponto"},
    {"key": "custo_marketplace", "group": "Marketplace", "title": "Custo do marketplace",
     "desc": "Diárias, taxa da Tavat, cancelamentos tardios e reservas, por mês e unidade.", "needs": "marketplace"},
    {"key": "profissionais", "group": "Marketplace", "title": "Profissionais que trabalharam com a empresa",
     "desc": "Trabalhos, faltas, atrasos, cancelamentos e a nota que a empresa deu.", "needs": "marketplace"},
]
BY_KEY = {r["key"]: r for r in CATALOG}


async def _access(conn, tenant_id) -> dict:
    """O que a pessoa pode ver nesta empresa."""
    roles = await conn.fetch(
        "select role from identity.memberships where tenant_id = $1 and user_id = auth.uid() and active", tenant_id)
    roles = {r["role"] for r in roles}
    ent = await conn.fetchrow("select features, expired from billing.entitlements($1)", tenant_id)
    feats = (ent["features"] if ent else None) or {}
    market = await conn.fetchval("select exists (select 1 from marketplace.activations where tenant_id = $1 "
                                 "and deactivated_at is null)", tenant_id)
    ponto = await conn.fetchval("select coalesce((select enabled from attendance.settings where tenant_id = $1), false)",
                                tenant_id)
    return {"roles": roles, "relatorios": bool(feats.get("relatorios")) and not (ent and ent["expired"]),
            "marketplace": bool(market), "ponto": bool(ponto)}


def _allowed(rep: dict, acc: dict) -> tuple[bool, str | None]:
    roles = acc["roles"]
    need = rep["needs"]
    if need == "marketplace":
        if not roles & set(MARKET_ROLES):
            return False, "Sem acesso aos dados do marketplace"
        return (True, None) if acc["marketplace"] else (False, "O marketplace não está ativado nesta empresa")
    if not roles & set(SCALE_ROLES):
        return False, "Somente RH, administrador ou gerente"
    if need == "ponto":
        return (True, None) if acc["ponto"] else (False, "O ponto não está ligado nesta empresa")
    return (True, None) if acc["relatorios"] else (False, "Disponível nos planos Profissional e Rede")


@router.get("/tenants/{tenant_id}/reports")
async def catalog(tenant_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        acc = await _access(conn, tenant_id)
        if not acc["roles"]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem acesso a esta empresa")
        teams = await conn.fetch(
            """select t.id, t.name, d.branch_id, b.name as branch from organization.teams t
               join organization.departments d on d.tenant_id = t.tenant_id and d.id = t.department_id
               join organization.branches b on b.tenant_id = d.tenant_id and b.id = d.branch_id
               where t.tenant_id = $1 and scheduling.can_manage_team(t.tenant_id, t.id) order by b.name, t.name""", tenant_id)
    out = []
    for r in CATALOG:
        ok, why = _allowed(r, acc)
        out.append(r | {"available": ok, "reason": why})
    branches = {}
    for t in teams:
        branches[str(t["branch_id"])] = t["branch"]
    return {"reports": out, "teams": [{"id": str(t["id"]), "name": t["name"], "branch_id": str(t["branch_id"])} for t in teams],
            "branches": [{"id": k, "name": v} for k, v in branches.items()]}


async def _teams(conn, tenant_id, branch_id, team_id) -> list:
    return await conn.fetch(
        """select t.id, t.name, b.id as branch_id, b.name as branch from organization.teams t
           join organization.departments d on d.tenant_id = t.tenant_id and d.id = t.department_id
           join organization.branches b on b.tenant_id = d.tenant_id and b.id = d.branch_id
           where t.tenant_id = $1 and scheduling.can_manage_team(t.tenant_id, t.id)
             and ($2::uuid is null or b.id = $2) and ($3::uuid is null or t.id = $3)
           order by b.name, t.name""", tenant_id, branch_id, team_id)


def _days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


# ---------------------------------------------------------------- relatórios
async def r_escala(conn, tenant_id, start, end, teams, **_) -> dict:
    rows = await conn.fetch(
        """select a.work_date, a.kind, a.start_time, a.end_time, e.full_name, e.registration, s.team_id
           from scheduling.assignments a
           join scheduling.schedule_versions v on v.id = a.version_id and v.status = 'published'
           join scheduling.schedules s on s.id = v.schedule_id
           join workforce.employees e on e.id = a.employee_id
           where a.tenant_id = $1 and s.team_id = any($2::uuid[]) and a.work_date between $3 and $4
           order by s.team_id, e.full_name, a.work_date""", tenant_id, [t["id"] for t in teams], start, end)
    tn = {t["id"]: t for t in teams}
    kind = {"work": "Trabalho", "off": "Folga", "absence": "Ausência"}
    return {"columns": [("branch", "Unidade"), ("team", "Equipe"), ("name", "Colaborador"), ("registration", "Matrícula"),
                        ("date", "Data"), ("weekday", "Dia"), ("kind", "Escala"), ("start", "Início"), ("end", "Fim")],
            "rows": [{"branch": tn[r["team_id"]]["branch"], "team": tn[r["team_id"]]["name"], "name": r["full_name"],
                      "registration": r["registration"] or "", "date": r["work_date"].isoformat(),
                      "weekday": WD[r["work_date"].weekday()], "kind": kind[r["kind"]],
                      "start": fmt_time(r["start_time"]) or "", "end": fmt_time(r["end_time"]) or ""} for r in rows],
            "printable": True}


async def r_cobertura(conn, tenant_id, start, end, teams, **_) -> dict:
    ids = [t["id"] for t in teams]
    cov = {(r["team_id"], r["weekday"]): r["min_staff"] for r in await conn.fetch(
        "select team_id, weekday, min_staff from scheduling.coverage_requirements where tenant_id = $1 and team_id = any($2::uuid[])",
        tenant_id, ids)}
    have = {(r["team_id"], r["work_date"]): r["n"] for r in await conn.fetch(
        """select s.team_id, a.work_date, count(*) as n from scheduling.assignments a
           join scheduling.schedule_versions v on v.id = a.version_id and v.status = 'published'
           join scheduling.schedules s on s.id = v.schedule_id
           where a.tenant_id = $1 and s.team_id = any($2::uuid[]) and a.work_date between $3 and $4 and a.kind = 'work'
           group by 1, 2""", tenant_id, ids, start, end)}
    moved = {(r["to_team_id"], r["work_date"]): r["n"] for r in await conn.fetch(
        """select to_team_id, work_date, count(*) as n from scheduling.transfers
           where tenant_id = $1 and to_team_id = any($2::uuid[]) and work_date between $3 and $4 and status = 'planned'
           group by 1, 2""", tenant_id, ids, start, end)}
    market = {(r["team_id"], r["work_date"]): r["n"] for r in await conn.fetch(
        """select o.team_id, o.work_date, count(g.id) as n from marketplace.opportunities o
           join engagements.engagements g on g.opportunity_id = o.id and g.status in ('confirmed', 'checked_in', 'completed')
           where o.tenant_id = $1 and o.team_id = any($2::uuid[]) and o.work_date between $3 and $4 group by 1, 2""",
        tenant_id, ids, start, end)}
    rows = []
    for t in teams:
        peaks = await team_peaks(conn, tenant_id, t["id"], start, end)
        for d in _days(start, end):
            need = cov.get((t["id"], (d.weekday() + 1) % 7), 0) + (peaks.get(d) or {}).get("extra", 0)
            h = have.get((t["id"], d), 0) + moved.get((t["id"], d), 0)
            m = market.get((t["id"], d), 0)
            gap = max(0, need - h)
            if not need and not h and not m:
                continue
            rows.append({"branch": t["branch"], "team": t["name"], "date": d.isoformat(), "weekday": WD[d.weekday()],
                         "need": need, "have": h, "gap": gap, "market": m, "covered": min(gap, m),
                         "open": max(0, gap - m), "peak": (peaks.get(d) or {}).get("reason", "") or ""})
    return {"columns": [("branch", "Unidade"), ("team", "Equipe"), ("date", "Data"), ("weekday", "Dia"),
                        ("need", "Mínimo"), ("have", "Escalados"), ("gap", "Falta"), ("market", "Do marketplace"),
                        ("covered", "Falta coberta"), ("open", "Ainda descoberto"), ("peak", "Pico")],
            "rows": rows,
            "summary": {"gap": sum(r["gap"] for r in rows), "covered": sum(r["covered"] for r in rows),
                        "open": sum(r["open"] for r in rows)}}


async def r_folgas(conn, tenant_id, start, end, teams, **_) -> dict:
    tn = {t["id"]: t for t in teams}
    rows = await conn.fetch(
        """select e.id, e.full_name, e.team_id, a.work_date, a.kind from workforce.employees e
           left join (select a.* from scheduling.assignments a
                      join scheduling.schedule_versions v on v.id = a.version_id and v.status = 'published'
                      where a.tenant_id = $1 and a.work_date between $3 and $4) a on a.employee_id = e.id
           where e.tenant_id = $1 and e.team_id = any($2::uuid[]) and e.status <> 'terminated'
           order by e.full_name, a.work_date""", tenant_id, list(tn), start, end)
    people: dict = {}
    for r in rows:
        p = people.setdefault(r["id"], {"name": r["full_name"], "team": r["team_id"], "days": {}})
        if r["work_date"]:
            p["days"][r["work_date"]] = r["kind"]
    out = []
    for p in people.values():
        days = p["days"]
        streak = best = 0
        for d in _days(start, end):
            streak = streak + 1 if days.get(d) == "work" else 0
            best = max(best, streak)
        sundays = [d for d in _days(start, end) if d.weekday() == 6 and d in days]
        out.append({"branch": tn[p["team"]]["branch"], "team": tn[p["team"]]["name"], "name": p["name"],
                    "worked": sum(1 for k in days.values() if k == "work"), "off": sum(1 for k in days.values() if k == "off"),
                    "absence": sum(1 for k in days.values() if k == "absence"),
                    "sun_worked": sum(1 for d in sundays if days[d] == "work"),
                    "sun_off": sum(1 for d in sundays if days[d] != "work"), "streak": best,
                    "unscheduled": sum(1 for d in _days(start, end) if d not in days)})
    return {"columns": [("branch", "Unidade"), ("team", "Equipe"), ("name", "Colaborador"), ("worked", "Dias trabalhados"),
                        ("off", "Folgas"), ("absence", "Ausências"), ("sun_worked", "Domingos trabalhados"),
                        ("sun_off", "Domingos de folga"), ("streak", "Maior sequência de trabalho"),
                        ("unscheduled", "Dias sem escala")],
            "rows": out,
            "note": "Só escalas publicadas. A CLT pede um domingo de folga a cada 7 semanas no comércio (Lei 10.101, "
                    "art. 6º); a convenção coletiva pode pedir mais."}


async def r_ausencias(conn, tenant_id, start, end, teams, **_) -> dict:
    tn = {t["id"]: t for t in teams}
    rows = await conn.fetch(
        """select a.kind, a.start_date, a.end_date, a.note, e.full_name, e.team_id from workforce.absences a
           join workforce.employees e on e.id = a.employee_id
           where a.tenant_id = $1 and e.team_id = any($2::uuid[]) and a.end_date >= $3 and a.start_date <= $4
           order by a.start_date, e.full_name""", tenant_id, list(tn), start, end)
    kind = {"vacation": "Férias", "leave": "Afastamento", "other": "Outra"}
    return {"columns": [("branch", "Unidade"), ("team", "Equipe"), ("name", "Colaborador"), ("kind", "Tipo"),
                        ("start", "Início"), ("end", "Fim"), ("days", "Dias no período"), ("note", "Observação")],
            "rows": [{"branch": tn[r["team_id"]]["branch"], "team": tn[r["team_id"]]["name"], "name": r["full_name"],
                      "kind": kind.get(r["kind"], r["kind"]), "start": r["start_date"].isoformat(),
                      "end": r["end_date"].isoformat(),
                      "days": (min(r["end_date"], end) - max(r["start_date"], start)).days + 1,
                      "note": r["note"] or ""} for r in rows]}


async def r_ciencia(conn, tenant_id, start, end, teams, **_) -> dict:
    tn = {t["id"]: t for t in teams}
    rows = await conn.fetch(
        """with vs as materialized (
             select v.id, s.team_id, s.period_start, s.period_end, v.version_no, v.published_at
             from scheduling.schedule_versions v join scheduling.schedules s on s.id = v.schedule_id
             where v.tenant_id = $1 and v.status = 'published' and s.team_id = any($2::uuid[])
               and s.period_end >= $3 and s.period_start <= $4),
           a as materialized (
             select distinct version_id, employee_id from scheduling.assignments
             where tenant_id = $1 and version_id in (select id from vs))
           select vs.team_id, vs.period_start, vs.period_end, vs.version_no, vs.published_at, e.full_name, k.acknowledged_at
           from vs join a on a.version_id = vs.id
           join workforce.employees e on e.id = a.employee_id
           left join scheduling.acknowledgements k on k.version_id = vs.id and k.employee_id = a.employee_id
           order by vs.period_start, vs.team_id, (k.acknowledged_at is not null), e.full_name""", tenant_id, list(tn), start, end)
    out = [{"branch": tn[r["team_id"]]["branch"], "team": tn[r["team_id"]]["name"],
            "period": f"{r['period_start'].strftime('%d/%m')} a {r['period_end'].strftime('%d/%m/%Y')}",
            "version": r["version_no"], "published": r["published_at"].astimezone(att.TZ).strftime("%d/%m/%Y %H:%M") if r["published_at"] else "",
            "name": r["full_name"],
            "ack": r["acknowledged_at"].astimezone(att.TZ).strftime("%d/%m/%Y %H:%M") if r["acknowledged_at"] else "Pendente"}
           for r in rows]
    return {"columns": [("branch", "Unidade"), ("team", "Equipe"), ("period", "Período"), ("version", "Versão"),
                        ("published", "Publicada em"), ("name", "Colaborador"), ("ack", "Ciência")],
            "rows": out, "summary": {"pending": sum(1 for r in out if r["ack"] == "Pendente"), "total": len(out)}}


async def r_ponto(conn, tenant_id, start, end, teams, **_) -> dict:
    tn = {t["id"]: t for t in teams}
    cfg = await attendance_settings(conn, tenant_id)
    emps = await conn.fetch("select id, full_name, team_id from workforce.employees where tenant_id = $1 "
                            "and team_id = any($2::uuid[]) and status <> 'terminated' order by full_name", tenant_id, list(tn))
    days = await load_days(conn, tenant_id, [e["id"] for e in emps], start, end, cfg["tolerance_min"])
    out = []
    for e in emps:
        t = att.totals(days[e["id"]])
        out.append({"branch": tn[e["team_id"]]["branch"], "team": tn[e["team_id"]]["name"], "name": e["full_name"],
                    "planned": att.hmin(t["planned_min"]), "worked": att.hmin(t["worked_min"]), "late": att.hmin(t["late_min"]),
                    "early": att.hmin(t["early_min"]), "extra": att.hmin(t["extra_min"]), "absent": t["absent_days"],
                    "pending": t["pending"]})
    return {"columns": [("branch", "Unidade"), ("team", "Equipe"), ("name", "Colaborador"), ("planned", "Previsto"),
                        ("worked", "Realizado"), ("late", "Atrasos"), ("early", "Saídas antecipadas"), ("extra", "A mais"),
                        ("absent", "Faltas sem marcação"), ("pending", "Pendentes")],
            "rows": out, "note": "Controle de presença. Não substitui o registro de ponto oficial."}


async def r_custo(conn, tenant_id, start, end, branch_id, team_id, **_) -> dict:
    rows = await conn.fetch(
        """with g as (
             select to_char(o.work_date, 'YYYY-MM') as month, coalesce(b.name, 'Sem unidade') as branch,
                    count(*) filter (where g.status = 'completed') as done,
                    coalesce(sum(g.agreed_rate) filter (where g.status = 'completed'), 0) as rates,
                    coalesce(sum(g.agreed_rate * g.commission_rate) filter (where g.status = 'completed'), 0) as fee,
                    coalesce(sum(g.company_owes), 0) as owes,
                    count(*) filter (where g.status = 'no_show') as no_show,
                    count(*) filter (where g.status = 'cancelled') as cancelled
             from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
             left join organization.branches b on b.id = o.branch_id
             where g.tenant_id = $1 and o.work_date between $2 and $3
               and ($4::uuid is null or o.branch_id = $4) and ($5::uuid is null or o.team_id = $5)
             group by 1, 2),
           r as (
             select to_char(o.work_date, 'YYYY-MM') as month, coalesce(b.name, 'Sem unidade') as branch,
                    coalesce(sum(marketplace.reserve_fee_due(x.status, x.fee)), 0) as reserves
             from marketplace.reserves x join marketplace.opportunities o on o.id = x.opportunity_id
             left join organization.branches b on b.id = o.branch_id
             where x.tenant_id = $1 and o.work_date between $2 and $3
               and ($4::uuid is null or o.branch_id = $4) and ($5::uuid is null or o.team_id = $5)
             group by 1, 2)
           select coalesce(g.month, r.month) as month, coalesce(g.branch, r.branch) as branch,
                  coalesce(g.done, 0) as done, coalesce(g.rates, 0) as rates, coalesce(g.fee, 0) as fee,
                  coalesce(g.owes, 0) as owes, coalesce(r.reserves, 0) as reserves,
                  coalesce(g.no_show, 0) as no_show, coalesce(g.cancelled, 0) as cancelled
           from g full join r on r.month = g.month and r.branch = g.branch order by 1, 2""",
        tenant_id, start, end, branch_id, team_id)
    out = [{"month": r["month"], "branch": r["branch"], "done": r["done"], "rates": float(r["rates"]),
            "fee": round(float(r["fee"]), 2), "owes": float(r["owes"]), "reserves": float(r["reserves"]),
            "total": round(float(r["rates"] + r["fee"] + r["owes"] + r["reserves"]), 2),
            "no_show": r["no_show"], "cancelled": r["cancelled"]} for r in rows]
    return {"columns": [("month", "Mês"), ("branch", "Unidade"), ("done", "Trabalhos concluídos"), ("rates", "Diárias (R$)"),
                        ("fee", "Taxa Tavat (R$)"), ("owes", "Cancelamentos e dispensas (R$)"), ("reserves", "Reservas (R$)"),
                        ("total", "Total (R$)"), ("no_show", "Faltas"), ("cancelled", "Cancelados")],
            "rows": out, "money": ["rates", "fee", "owes", "reserves", "total"],
            "summary": {"total": round(sum(r["total"] for r in out), 2)},
            "note": "Valores registrados na plataforma. A cobrança pela Tavat ainda está em construção."}


async def r_profissionais(conn, tenant_id, start, end, branch_id, team_id, **_) -> dict:
    rows = await conn.fetch(
        """select g.professional_id, count(*) filter (where g.status = 'completed') as done,
                  count(*) filter (where g.status = 'no_show') as no_show,
                  count(*) filter (where g.late) as late,
                  count(*) filter (where g.status = 'cancelled' and g.cancelled_by = 'professional') as cancelled,
                  max(o.work_date) filter (where g.status = 'completed') as last_job,
                  round(avg(rv.rating)::numeric, 1) as rating
           from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
           left join reputation.reviews rv on rv.engagement_id = g.id and rv.reviewer = 'company'
           where g.tenant_id = $1 and o.work_date between $2 and $3
             and ($4::uuid is null or o.branch_id = $4) and ($5::uuid is null or o.team_id = $5)
           group by g.professional_id order by done desc""", tenant_id, start, end, branch_id, team_id)
    async with system_tx() as sc:
        names = {r["id"]: r["n"] for r in await sc.fetch(
            "select id, matching.display_name(id) as n from unnest($1::uuid[]) as id", [r["professional_id"] for r in rows])}
    return {"columns": [("name", "Profissional"), ("done", "Trabalhos concluídos"), ("no_show", "Faltas"),
                        ("late", "Chegadas com atraso"), ("cancelled", "Cancelou"), ("rating", "Nota da empresa"),
                        ("last", "Último trabalho")],
            "rows": [{"name": names.get(r["professional_id"], "Profissional"), "done": r["done"], "no_show": r["no_show"],
                      "late": r["late"], "cancelled": r["cancelled"],
                      "rating": float(r["rating"]) if r["rating"] is not None else "",
                      "last": r["last_job"].isoformat() if r["last_job"] else ""} for r in rows],
            "note": "Mostra só o nome de exibição. Os limites de recorrência valem para cada profissional com a empresa."}


RUNNERS = {"escala": r_escala, "cobertura": r_cobertura, "folgas": r_folgas, "ausencias": r_ausencias,
           "ciencia": r_ciencia, "ponto": r_ponto, "custo_marketplace": r_custo, "profissionais": r_profissionais}


async def build(claims, tenant_id, key, start, end, branch_id, team_id) -> dict:
    rep = BY_KEY.get(key)
    if not rep:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Relatório não encontrado")
    if end < start or (end - start).days > 62:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Período de até 62 dias")
    async with user_tx(claims) as conn:
        acc = await _access(conn, tenant_id)
        ok, why = _allowed(rep, acc)
        if not ok:
            raise HTTPException(status.HTTP_403_FORBIDDEN, why)
        teams = await _teams(conn, tenant_id, branch_id, team_id)
        data = await RUNNERS[key](conn, tenant_id, start=start, end=end, teams=teams, branch_id=branch_id, team_id=team_id)
    data["columns"] = [{"key": k, "label": label} for k, label in data["columns"]]
    return {"key": key, "title": rep["title"], "start": start.isoformat(), "end": end.isoformat(), **data}


@router.get("/tenants/{tenant_id}/reports/{key}")
async def run(tenant_id: UUID, key: str, start: date, end: date, branch_id: UUID | None = None,
              team_id: UUID | None = None, claims: dict = Depends(current_claims)):
    return await build(claims, tenant_id, key, start, end, branch_id, team_id)


def _cell(v, money: bool) -> str:
    if isinstance(v, float):
        return f"{v:.2f}".replace(".", ",") if money else str(v).replace(".", ",")
    if isinstance(v, str) and len(v) == 10 and v[4] == "-" and v[7] == "-":   # data ISO -> dd/mm/aaaa da planilha
        return f"{v[8:]}/{v[5:7]}/{v[:4]}"
    if isinstance(v, str) and len(v) == 7 and v[4] == "-" and v[:4].isdigit():   # mês ISO -> mm/aaaa
        return f"{v[5:]}/{v[:4]}"
    return str(v)


@router.get("/tenants/{tenant_id}/reports/{key}/export.csv")
async def export(tenant_id: UUID, key: str, start: date, end: date, branch_id: UUID | None = None,
                 team_id: UUID | None = None, claims: dict = Depends(current_claims)):
    data = await build(claims, tenant_id, key, start, end, branch_id, team_id)
    money = set(data.get("money", []))
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([c["label"] for c in data["columns"]])
    for r in data["rows"]:
        w.writerow([_cell(r.get(c["key"], ""), c["key"] in money) for c in data["columns"]])
    async with system_tx() as conn:
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'REPORT_EXPORT', 'reports', $1, $3)""",
            tenant_id, claims["sub"], {"report": key, "start": str(start), "end": str(end), "rows": len(data["rows"])})
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{key}-{start}-{end}.csv"'})


# ================================================================ profissional: extrato
@router.get("/me/earnings")
async def my_earnings(year: int = Query(ge=2020, le=2100), claims: dict = Depends(current_claims)):
    """Valores do profissional no ano: trabalhos concluídos, compensações (cancelamento tardio ou dispensa pela
    empresa) e reservas pagas. Não é informe de rendimentos oficial."""
    # O profissional não lê empresas e vagas encerradas pela RLS: lê pelo sistema, sempre filtrado pelo id dele.
    me = claims["sub"]
    company = """coalesce((select c.trade_name from organization.companies c where c.tenant_id = t.id
                            order by c.created_at limit 1), t.name)"""
    async with system_tx() as conn:
        jobs = await conn.fetch(
            f"""select o.work_date, {company} as company, o.title, g.status, g.agreed_rate, g.company_owes
               from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
               join platform.tenants t on t.id = g.tenant_id
               where g.professional_id = $2::uuid and extract(year from o.work_date) = $1
                 and (g.status = 'completed' or g.company_owes > 0) order by o.work_date""", year, me)
        res = await conn.fetch(
            f"""select o.work_date, {company} as company, o.title, marketplace.reserve_fee_due(x.status, x.fee) as due
               from marketplace.reserves x join marketplace.opportunities o on o.id = x.opportunity_id
               join platform.tenants t on t.id = x.tenant_id
               where x.professional_id = $2::uuid and extract(year from o.work_date) = $1
                 and marketplace.reserve_fee_due(x.status, x.fee) > 0 and o.work_date <= current_date
               order by o.work_date""", year, me)
    items = [{"date": r["work_date"].isoformat(), "company": r["company"], "title": r["title"],
              "kind": "trabalho" if r["status"] == "completed" else "compensacao",
              "amount": float(r["agreed_rate"] if r["status"] == "completed" else r["company_owes"])} for r in jobs]
    items += [{"date": r["work_date"].isoformat(), "company": r["company"], "title": r["title"], "kind": "reserva",
               "amount": float(r["due"])} for r in res]
    items.sort(key=lambda x: x["date"])
    months: dict = {}
    companies: dict = {}
    for i in items:
        m = months.setdefault(i["date"][:7], {"month": i["date"][:7], "trabalho": 0.0, "compensacao": 0.0, "reserva": 0.0, "total": 0.0})
        m[i["kind"]] += i["amount"]
        m["total"] += i["amount"]
        companies[i["company"]] = companies.get(i["company"], 0.0) + i["amount"]
    return {"year": year, "items": items, "months": list(months.values()),
            "companies": [{"company": k, "total": round(v, 2)} for k, v in sorted(companies.items(), key=lambda x: -x[1])],
            "total": round(sum(i["amount"] for i in items), 2),
            "notice": "Resumo dos valores registrados na Tavat. Não é informe de rendimentos oficial."}
