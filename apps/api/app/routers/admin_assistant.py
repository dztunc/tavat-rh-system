"""Assistente do backoffice Tavat (Claude com ferramentas só de leitura).

Roda com a identidade de quem perguntou e usa as mesmas funções agregadas do backoffice, então vê
números das empresas e nunca dados pessoais dos colaboradores. Ele não muda nada: quando uma ação
faz sentido (prorrogar uma demonstração, abrir a ficha de uma empresa), devolve uma SUGESTÃO que
a pessoa confirma num botão da tela.
"""

import json
import logging
from datetime import date
from uuid import UUID

from anthropic.lib.tools import beta_async_tool
from fastapi import APIRouter, Depends, HTTPException, status

from .. import ai
from ..auth import current_claims
from ..config import get_settings
from ..db import user_tx
from .admin import _plain, _require
from .assistant import AssistantIn

router = APIRouter(prefix="/admin", tags=["admin"])
log = logging.getLogger("tavat.admin_assistant")

SYSTEM = """Você é o assistente do backoffice da Tavat, usado pela equipe interna (comercial, suporte e
financeiro). A Tavat vende um software de escala 5x2 para a equipe própria das empresas e, como produto
separado, um marketplace que aproxima empresas e profissionais autônomos para trabalhos pontuais (comissão
de 15%). Ao falar dos dois, trate-os como produtos independentes: o marketplace não é a forma de completar
a escala. Responda em português do Brasil, em texto simples e curto.

Como trabalhar:
- Use as ferramentas para buscar dados reais; nunca invente empresas, números ou datas.
- Você só lê. Para prorrogar uma demonstração ou POC, chame suggest_extend: isso mostra um botão que a
  pessoa confirma. Para apontar uma empresa, chame suggest_open_tenant. Não diga que fez algo que só sugeriu.
- Você não tem acesso a dados pessoais dos colaboradores das empresas, e não deve tentar obtê-los.
- Valores em reais (R$ 1.234,56). Datas como dd/mm. Diga "demonstração" para planos de teste."""


def _tools(claims: dict, actions: list[dict]):
    async def q(sql: str, *args) -> str:
        async with user_tx(claims) as conn:
            await _require(conn)
            return json.dumps(_plain(await conn.fetch(sql, *args)), ensure_ascii=False, default=str)

    @beta_async_tool
    async def overview() -> str:
        """Números gerais: empresas, colaboradores, MRR estimado, profissionais, vagas, GMV e comissão em 30 dias."""
        return await q("select * from platform.admin_overview()")

    @beta_async_tool
    async def list_tenants() -> str:
        """Empresas com plano, status da assinatura, pessoas usadas e limite, fim da demonstração (ends_at) e mensal estimado."""
        return await q("select * from platform.admin_tenants()")

    @beta_async_tool
    async def list_plans() -> str:
        """Planos de assinatura: tipo, preço por pessoa, mínimo, limite de pessoas, duração e recursos."""
        return await q("""select id, name, kind, price_per_employee_cents / 100.0 as price_per_employee,
                                 min_monthly_cents / 100.0 as min_monthly, max_employees, duration_hours,
                                 contact_sales, public, active, features from billing.plans order by sort""")

    @beta_async_tool
    async def list_signups(status: str = "pending") -> str:
        """Cadastros vindos da landing.

        Args:
            status: pending (aguardando primeiro acesso), activated ou cancelled.
        """
        return await q("select kind, company, city, status, created_at from platform.admin_signups($1)", status)

    @beta_async_tool
    async def list_opportunities(status: str = "open") -> str:
        """Vagas do marketplace com empresa, data, valor da diária e candidaturas.

        Args:
            status: open, filled, cancelled ou closed.
        """
        return await q("select * from platform.admin_opportunities($1)", status)

    @beta_async_tool
    async def recent_activity(limit: int = 30) -> str:
        """O que as empresas fizeram recentemente (escalas, vagas, cadastros, assinaturas), agrupado e sem dados pessoais.

        Args:
            limit: quantos grupos de eventos (até 100).
        """
        return await q("select * from platform.admin_activity($1)", min(limit, 100))

    @beta_async_tool
    async def suggest_extend(tenant_id: str, hours: int, reason: str) -> str:
        """Sugere prorrogar a demonstração ou POC de uma empresa. Mostra um botão; a pessoa confirma.

        Args:
            tenant_id: id da empresa (de list_tenants).
            hours: quantas horas a mais (48 = 2 dias, 720 = 30 dias).
            reason: motivo curto, mostrado junto do botão.
        """
        UUID(tenant_id)
        actions.append({"type": "extend", "tenant_id": tenant_id, "hours": max(1, min(hours, 2160)), "reason": reason[:200]})
        return "Sugestão mostrada para a pessoa confirmar."

    @beta_async_tool
    async def suggest_open_tenant(tenant_id: str, name: str) -> str:
        """Mostra um botão para abrir a ficha de uma empresa no backoffice.

        Args:
            tenant_id: id da empresa (de list_tenants).
            name: nome da empresa.
        """
        UUID(tenant_id)
        actions.append({"type": "open_tenant", "tenant_id": tenant_id, "name": name[:120]})
        return "Botão mostrado."

    return [overview, list_tenants, list_plans, list_signups, list_opportunities, recent_activity,
            suggest_extend, suggest_open_tenant]


@router.get("/assistant/status")
async def assistant_status(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
    return {"enabled": ai.enabled()}


@router.post("/assistant")
async def admin_assistant(body: AssistantIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
    if not ai.enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Assistente indisponível: configure ANTHROPIC_API_KEY no .env da API.")
    s = get_settings()
    actions: list[dict] = []
    messages = [{"role": m.role, "content": m.text} for m in body.messages]
    while messages and messages[0]["role"] != "user":
        messages = messages[1:]
    runner = ai.client().beta.messages.tool_runner(
        model=s.claude_model,
        max_tokens=6000,
        system=f"{SYSTEM}\n\nHoje é {date.today().isoformat()}.",
        tools=_tools(claims, actions),
        messages=messages,
        max_iterations=8,
        output_config={"effort": s.assistant_effort},
        betas=[ai.FALLBACK_BETA],
        fallbacks="default",
    )
    try:
        final = await runner.until_done()
    except HTTPException:
        raise
    except Exception as exc:   # noqa: BLE001
        log.exception("Falha no assistente do backoffice")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "O assistente não respondeu. Tente de novo.") from exc
    if final.stop_reason == "refusal":
        return {"reply": "Não consigo ajudar com esse pedido.", "actions": actions}
    return {"reply": ai.text_of(final).strip(), "actions": actions}
