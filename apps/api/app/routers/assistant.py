"""Assistente de escalas para RH e gerentes (Claude + motor de escalas).

O Claude conversa e decide quais ferramentas usar; as ferramentas rodam aqui, com a identidade
de quem perguntou (RLS), então o assistente só vê e mexe no que a pessoa já poderia.
Ele só cria RASCUNHOS (source='assistant'): publicar a escala e levar uma lacuna ao marketplace
continuam sendo decisão humana, na tela.
"""

import json
import logging
from datetime import date
from typing import Literal
from uuid import UUID

from anthropic.lib.tools import beta_async_tool
from fastapi import APIRouter, Depends, HTTPException, Request, status

from .. import ai
from ..auth import current_claims
from ..billing import require_plan
from ..config import get_settings
from ..db import user_tx
from ..scheduling.service import generate_draft, require_team_manager, team_context
from .scheduling import _version_grid, month_bounds

router = APIRouter(tags=["assistant"])
log = logging.getLogger("tavat.assistant")

SYSTEM = """Você é o assistente de escalas da Tavat, para RH e gerentes de loja. Responda em português do
Brasil, em texto simples e curto (sem tabelas markdown largas). Os fatos da plataforma vêm a seguir.

Regras da escala da equipe: 5 dias de trabalho e 2 folgas por semana, no máximo 6 dias seguidos, folga no
domingo pelo menos a cada N semanas (configuração da equipe); ausências (férias, atestado) viram folga
obrigatória. Dias sem gente suficiente são "déficits" (turnos sem cobertura), resolvidos na ordem das
formas de resolver lacunas dos fatos da plataforma.

Como trabalhar:
- Use as ferramentas para buscar dados reais; nunca invente nomes, números ou datas.
- Para sugerir uma escala, use generate_schedule_suggestion. Ela cria um RASCUNHO; diga claramente que
  é um rascunho e que a publicação é feita na tela de Escalas, por uma pessoa.
- Você não publica escalas, não publica trabalhos no marketplace e não altera cadastros. Se pedirem,
  explique como fazer na tela.
- Ao apresentar um rascunho, resuma: déficits por dia, domingos de folga, conflitos e o que muda em
  relação à versão anterior. Sugira ações concretas nessa ordem (ex.: trocar a folga de alguém no
  sábado 13).
- Déficit que se repete toda semana é falta de gente na equipe: sugira contratar ou rever a escala.
- Datas no formato dd/mm. Meses no formato AAAA-MM nas ferramentas."""


def _tools(claims: dict, tenant_id: UUID, actions: list[dict]):
    """Ferramentas presas à identidade e à empresa de quem chamou."""

    @beta_async_tool(eager_input_streaming=True)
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

    @beta_async_tool(eager_input_streaming=True)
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

    @beta_async_tool(eager_input_streaming=True)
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

    @beta_async_tool(eager_input_streaming=True)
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


TOOL_LABELS = {
    "list_teams": "Consultando as equipes…",
    "team_overview": "Lendo as regras e ausências da equipe…",
    "generate_schedule_suggestion": "Montando o rascunho da escala…",
    "schedule_gaps": "Conferindo as lacunas da escala…",
}


@router.post("/tenants/{tenant_id}/assistant")
async def assistant(tenant_id: UUID, body: ai.chat.ChatIn, request: Request, claims: dict = Depends(current_claims)):
    """Pergunta ao assistente. Com `Accept: text/event-stream`, a resposta vem em streaming (veja app.ai.chat)."""
    if not ai.enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Assistente indisponível: configure ANTHROPIC_API_KEY no .env da API.")
    async with user_tx(claims) as conn:
        allowed = await conn.fetchval("select identity.has_role($1, array['tenant_admin', 'hr', 'manager'])", tenant_id)
        if allowed:
            await require_plan(conn, tenant_id, "assistente_ia")
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Somente RH e gerentes")

    actions: list[dict] = []
    return await ai.chat.respond(
        request, body, claims=claims, use="assistant", tenant_id=tenant_id, actions=actions,
        refusal_reply="Não consigo ajudar com esse pedido. Posso montar ou revisar escalas da sua equipe.",
        tool_labels=TOOL_LABELS,
        run={
            "system": await ai.knowledge.system(SYSTEM, dynamic=f"Hoje é {date.today().isoformat()}."),
            "tools": _tools(claims, tenant_id, actions),
            "max_tokens": 8000,
            "max_iterations": 8,
            "effort": get_settings().assistant_effort,
        },
    )


@router.get("/ai/conversations")
async def list_conversations(use: Literal["assistant", "admin_assistant", "docs"], tenant_id: UUID | None = None,
                             claims: dict = Depends(current_claims)):
    """Conversas da própria pessoa com um assistente, das mais recentes (guardadas por 90 dias)."""
    return await ai.conversations.list_for(claims, use, tenant_id)


@router.get("/ai/conversations/{conversation_id}")
async def get_conversation(conversation_id: UUID, claims: dict = Depends(current_claims)):
    return await ai.conversations.read(claims, conversation_id)


@router.delete("/ai/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: UUID, claims: dict = Depends(current_claims)) -> None:
    await ai.conversations.delete(claims, conversation_id)
