"""Ferramentas de escalas (RH e gerente): leem a equipe e criam rascunho. Publicar é decisão humana, na tela."""

import json
from uuid import UUID

from ...db import user_tx
from ...routers.scheduling import _version_grid, month_bounds
from ...scheduling.service import generate_draft, require_team_manager, team_context
from . import ToolContext, tool

LABELS = {
    "list_teams": "Consultando as equipes…",
    "team_overview": "Lendo as regras e ausências da equipe…",
    "generate_schedule_suggestion": "Montando o rascunho da escala…",
    "schedule_gaps": "Conferindo as lacunas da escala…",
}


def tools(ctx: ToolContext) -> list:
    """Escalas da empresa: equipes que a pessoa gerencia, resumo do mês, rascunho e lacunas."""
    claims, tenant_id, actions = ctx.claims, ctx.tenant_id, ctx.actions

    @tool
    async def list_teams() -> str:
        """Lista as equipes que a pessoa pode gerenciar nesta empresa, com unidade e número de colaboradores ativos."""
        async with user_tx(claims) as conn:
            rows = await conn.fetch(
                """select t.id::text, t.name as team, d.name as department, b.name as branch,
                          (select count(*) from workforce.employees e
                            where e.tenant_id = t.tenant_id and e.team_id = t.id and e.status = 'active') as employees
                   from organization.teams t
                   join organization.departments d on d.tenant_id = t.tenant_id and d.id = t.department_id
                   join organization.branches b on b.tenant_id = d.tenant_id and b.id = d.branch_id
                   where t.tenant_id = $1 and scheduling.can_manage_team(t.tenant_id, t.id)
                   order by b.name, d.name, t.name""", tenant_id)
        return json.dumps([dict(r) for r in rows], ensure_ascii=False)

    @tool
    async def team_overview(team_id: str, month: str) -> str:
        """Resumo de uma equipe num mês: regras, cobertura mínima por dia da semana, ausências e escalas existentes.

        Args:
            team_id: id da equipe (de list_teams).
            month: mês no formato AAAA-MM.
        """
        start, end = month_bounds(month)
        async with user_tx(claims) as conn:
            await require_team_manager(conn, tenant_id, UUID(team_id))
            ctx = await team_context(conn, tenant_id, UUID(team_id))
            absences = await conn.fetch(
                """select e.full_name, a.kind, a.start_date, a.end_date from workforce.absences a
                   join workforce.employees e on e.tenant_id = a.tenant_id and e.id = a.employee_id
                   where a.tenant_id = $1 and e.team_id = $2 and a.start_date <= $4 and a.end_date >= $3""",
                tenant_id, UUID(team_id), start, end)
            versions = await conn.fetch(
                """select v.id::text, v.version_no, v.status, v.source, (v.stats ->> 'total_deficit')::int as total_deficit
                   from scheduling.schedules s join scheduling.schedule_versions v on v.schedule_id = s.id
                   where s.tenant_id = $1 and s.team_id = $2 and s.period_start <= $4 and s.period_end >= $3
                     and v.status <> 'discarded' order by v.version_no desc""", tenant_id, UUID(team_id), start, end)
            employees = await conn.fetchval(
                "select count(*) from workforce.employees where tenant_id = $1 and team_id = $2 and status = 'active'",
                tenant_id, UUID(team_id))
        weekdays = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"]
        r = ctx["rules"]
        return json.dumps({
            "active_employees": employees,
            "rules": {"work_days_per_week": r.work_days_per_week, "max_consecutive_days": r.max_consecutive_days,
                      "sunday_off_every_weeks": r.sunday_off_every_weeks},
            "min_staff_by_weekday": {weekdays[k]: v for k, v in sorted(ctx["coverage"].items())},
            "has_shift": ctx["shift"] is not None,
            "absences": [{"name": a["full_name"], "kind": a["kind"], "start": a["start_date"].isoformat(),
                          "end": a["end_date"].isoformat()} for a in absences],
            "versions": [dict(v) for v in versions],
        }, ensure_ascii=False)

    @tool
    async def generate_schedule_suggestion(team_id: str, month: str, notes: str = "") -> str:
        """Roda o motor de escalas e cria um RASCUNHO de escala para a equipe no mês. Não publica nada.

        Args:
            team_id: id da equipe (de list_teams).
            month: mês no formato AAAA-MM.
            notes: observação curta salva no rascunho (ex.: pedido do gerente).
        """
        start, end = month_bounds(month)
        out = await generate_draft(claims, tenant_id, UUID(team_id), start, end, "assistant",
                                   (notes or "Sugestão do assistente")[:500])
        actions.append({"type": "draft_created", "version_id": out["version_id"], "team_id": team_id,
                        "month": month, "version_no": out["version_no"]})
        s = out["summary"]
        return json.dumps({"version_id": out["version_id"], "version_no": out["version_no"],
                           "status": s.get("status"), "total_deficit": s.get("total_deficit"),
                           "deficit_days": s.get("deficit_days"), "sundays_off": s.get("sundays_off"),
                           "changes_vs_previous": s.get("changes_vs_previous"), "messages": s.get("messages")},
                          ensure_ascii=False, default=str)

    @tool
    async def schedule_gaps(version_id: str) -> str:
        """Mostra os dias com falta de gente e os conflitos (regras da CLT) de uma versão de escala.

        Args:
            version_id: id da versão de escala.
        """
        async with user_tx(claims) as conn:
            grid = await _version_grid(conn, tenant_id, UUID(version_id))
            await require_team_manager(conn, tenant_id, grid["version"]["team_id"])
        return json.dumps({
            "team": grid["version"]["team_name"], "status": grid["version"]["status"],
            "gaps": [d for d in grid["days"] if d["deficit"] > 0],
            "conflicts": grid["conflicts"][:40],
        }, ensure_ascii=False, default=str)

    return [list_teams, team_overview, generate_schedule_suggestion, schedule_gaps]
