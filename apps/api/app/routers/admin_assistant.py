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
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .. import ai
from ..auth import current_claims
from ..config import get_settings
from ..db import user_tx
from .admin import _plain, _require

router = APIRouter(prefix="/admin", tags=["admin"])
log = logging.getLogger("tavat.admin_assistant")

SYSTEM = """Você é o assistente do backoffice da Tavat, usado pela equipe interna (comercial, suporte e
financeiro). Responda em português do Brasil, em texto simples e curto. Os fatos da plataforma vêm a seguir.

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

    @beta_async_tool(eager_input_streaming=True)
    async def overview() -> str:
        """Números gerais: empresas, colaboradores, MRR estimado, profissionais, vagas, GMV e comissão em 30 dias."""
        return await q("select * from platform.admin_overview()")

    @beta_async_tool(eager_input_streaming=True)
    async def list_tenants() -> str:
        """Empresas com plano, status da assinatura, pessoas usadas e limite, fim da demonstração (ends_at) e mensal estimado."""
        return await q("select * from platform.admin_tenants()")

    @beta_async_tool(eager_input_streaming=True)
    async def list_plans() -> str:
        """Planos de assinatura: tipo, preço por pessoa, mínimo, limite de pessoas, duração e recursos."""
        return await q("""select id, name, kind, price_per_employee_cents / 100.0 as price_per_employee,
                                 min_monthly_cents / 100.0 as min_monthly, max_employees, duration_hours,
                                 contact_sales, public, active, features from billing.plans order by sort""")

    @beta_async_tool(eager_input_streaming=True)
    async def list_signups(status: str = "pending") -> str:
        """Cadastros vindos da landing.

        Args:
            status: pending (aguardando primeiro acesso), activated ou cancelled.
        """
        return await q("select kind, company, city, status, created_at from platform.admin_signups($1)", status)

    @beta_async_tool(eager_input_streaming=True)
    async def list_opportunities(status: str = "open") -> str:
        """Vagas do marketplace com empresa, data, valor da diária e candidaturas.

        Args:
            status: open, filled, cancelled ou closed.
        """
        return await q("select * from platform.admin_opportunities($1)", status)

    @beta_async_tool(eager_input_streaming=True)
    async def recent_activity(limit: int = 30) -> str:
        """O que as empresas fizeram recentemente (escalas, vagas, cadastros, assinaturas), agrupado e sem dados pessoais.

        Args:
            limit: quantos grupos de eventos (até 100).
        """
        return await q("select * from platform.admin_activity($1)", min(limit, 100))

    @beta_async_tool(eager_input_streaming=True)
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

    @beta_async_tool(eager_input_streaming=True)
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
    return {"enabled": await ai.enabled()}


TOOL_LABELS = {"suggest_extend": "Preparando a prorrogação…", "suggest_open_tenant": "Apontando a empresa…"}


@router.post("/assistant")
async def admin_assistant(body: ai.chat.ChatIn, request: Request, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
    key = await ai.keys.require()
    actions: list[dict] = []
    return await ai.chat.respond(
        request, body, claims=claims, use="admin_assistant", tenant_id=None, actions=actions,
        refusal_reply="Não consigo ajudar com esse pedido.", tool_labels=TOOL_LABELS,
        run={
            "key": key,
            "system": await ai.knowledge.system(SYSTEM, dynamic=f"Hoje é {date.today().isoformat()}."),
            "tools": _tools(claims, actions),
            "max_tokens": 6000,
            "max_iterations": 8,
            "effort": get_settings().assistant_effort,
        },
    )


@router.get("/ai-usage")
async def ai_usage(days: int = 30, claims: dict = Depends(current_claims)):
    """Uso da IA por empresa e assistente: perguntas, falhas, tokens, taxa de cache e custo estimado (em dólares, pelo
    preço de referência da configuração). Só agregado."""
    async with user_tx(claims) as conn:
        await _require(conn)
        rows = _plain(await conn.fetch("select * from platform.admin_ai_usage($1)", days))
    for r in rows:
        r["cost_usd"] = cost_usd(r)
    return rows


class AiKeyIn(BaseModel):
    api_key: str = Field(min_length=1, max_length=400)


@router.get("/ai/key")
async def get_platform_key(claims: dict = Depends(current_claims)):
    """A chave do Claude da plataforma: se há uma posta pela tela (só o final) e qual está valendo (tela ou .env)."""
    async with user_tx(claims) as conn:
        await _require(conn)
    return await ai.keys.describe(None)


@router.put("/ai/key")
async def put_platform_key(body: AiKeyIn, claims: dict = Depends(current_claims)):
    """Coloca ou troca a chave da plataforma, usada pelas empresas sem chave própria e pelos chats da documentação,
    do cadastro e do backoffice. Testada na Anthropic antes de ser guardada (cifrada)."""
    async with user_tx(claims) as conn:
        await _require(conn, "ai.key")
    return await ai.keys.save(None, body.api_key, claims["sub"])


@router.delete("/ai/key")
async def delete_platform_key(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn, "ai.key")
    return await ai.keys.remove(None, claims["sub"])


def cost_usd(r: dict) -> float:
    s = get_settings()
    total = ((r["input_tokens"] or 0) * s.ai_price_input_usd + (r["output_tokens"] or 0) * s.ai_price_output_usd
             + (r["cache_read_tokens"] or 0) * s.ai_price_cache_read_usd
             + (r["cache_write_tokens"] or 0) * s.ai_price_cache_write_usd)
    return round(total / 1_000_000, 4)
