"""Central de documentação: agente que responde sobre a documentação, pedidos e avaliação das páginas.

- O agente (Claude) recebe a documentação inteira no início da conversa, com cache de prompt, e lê o
  OpenAPI real desta API pelas ferramentas. Só responde para quem está logado, com limite diário.
- Quando algo não existe, ele não registra nada sozinho: chama sugerir_pedido, a tela mostra o botão
  "Registrar como sugestão" e é a pessoa quem confirma (POST /help/requests).
- Pedidos vão para o backoffice e, com CLICKUP_API_TOKEN e CLICKUP_LIST_ID, para o ClickUp pelo worker.
"""

import logging
from datetime import date
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from redis.asyncio import Redis

from .. import ai
from ..ai.tools import ToolContext
from ..ai.tools import docs as docs_tools
from ..auth import current_claims
from ..config import get_settings
from ..db import system_tx, user_tx
from ..ratelimit import limit
from .admin import _plain, _require

router = APIRouter(prefix="/help", tags=["docs"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])
log = logging.getLogger("tavat.help")

SYSTEM = """Você é o assistente da documentação da Tavat. Responda em português do Brasil, curto e direto, para
quem está lendo a documentação. Os fatos da plataforma vêm a seguir, e a documentação depois deles.

Regras:
- Responda só com base na documentação abaixo e no OpenAPI (ferramentas listar_endpoints e ver_endpoint).
  Nunca invente telas, botões, campos, preços ou prazos.
- Cite as páginas que usou como links markdown com o caminho exato da documentação, por exemplo
  [Gerar e publicar uma escala](/docs/escalas/gerar). Use só caminhos que aparecem na documentação.
- Seja honesto sobre o que não existe. Se a documentação diz que algo é planejado, diga "ainda não é possível
  hoje" e, se ela disser, quando está previsto. Se não está em lugar nenhum, diga que não existe e não está
  no plano publicado.
- Quando a resposta for "ainda não é possível" ou "não existe", chame sugerir_pedido com um título curto e uma
  descrição do que a pessoa quer. Isso só mostra um botão; quem registra é a pessoa. Não diga que registrou.
- Para perguntas de API, use as ferramentas para conferir o método, o caminho e os campos, e mostre um exemplo
  curto (curl, JavaScript fetch ou Python, o que a pessoa pedir; padrão curl). Caminhos começam com /api.
- Você não tem acesso a dados de empresas, colaboradores ou escalas e não executa nada no sistema.
- Fora do assunto Tavat, diga educadamente que só responde sobre a Tavat.
- Formato: parágrafos curtos e listas simples. Sem tabelas largas e sem títulos."""

_redis: Redis | None = None


async def _who(claims: dict) -> str:
    """Papel de quem pergunta (sem dados pessoais), para a resposta valer para o caso dela."""
    async with user_tx(claims) as conn:
        roles = await conn.fetch(
            """select m.role, p.name as plan from identity.memberships m
               join platform.tenants t on t.id = m.tenant_id and t.status = 'active'
               left join billing.subscriptions s on s.tenant_id = m.tenant_id and s.status <> 'cancelled'
               left join billing.plans p on p.id = s.plan_id
               where m.user_id = $1::uuid and m.active""", claims["sub"])
        staff = await conn.fetchval(
            "select role from identity.platform_admins where user_id = $1::uuid and active", claims["sub"])
        pro = await conn.fetchval("select status from professionals.profiles where user_id = $1::uuid", claims["sub"])
    parts = [f"{r['role']} (plano {r['plan'] or 'sem assinatura'})" for r in roles]
    if staff:
        parts.append(f"equipe Tavat ({staff})")
    if pro:
        parts.append(f"profissional Tavat ({pro})")
    return ", ".join(parts) or "usuário sem empresa"


async def _count_today(sub: str) -> int:
    """Conta a pergunta do dia (Redis). Sem Redis, não bloqueia."""
    global _redis
    try:
        _redis = _redis or Redis.from_url(get_settings().redis_url)
        key = f"docs-ai:{sub}:{date.today().isoformat()}"
        n = await _redis.incr(key)
        if n == 1:
            await _redis.expire(key, 26 * 3600)
        return int(n)
    except Exception:   # noqa: BLE001
        return 0


@router.get("/status")
async def help_status() -> dict:
    """Se o chat da documentação está ligado (precisa da chave do Claude). Público."""
    return {"ai": await ai.enabled(), "daily_limit": get_settings().docs_ai_daily_limit}


class HelpIn(ai.chat.ChatIn):
    page: str | None = Field(None, max_length=200, description="Caminho da página aberta, ex.: /docs/escalas/gerar")


@router.post("/assistant")
async def help_assistant(body: HelpIn, request: Request, claims: dict = Depends(current_claims)):
    """Pergunta ao agente da documentação. Só para quem está logado; limite diário por pessoa."""
    key = await ai.keys.resolve()
    if key is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "A IA da documentação está desligada.")
    s = get_settings()
    if await _count_today(claims["sub"]) > s.docs_ai_daily_limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Você chegou ao limite de {s.docs_ai_daily_limit} perguntas por hoje. A busca continua aberta.")
    who = await _who(claims)
    ctx = ToolContext(claims, request=request)
    return await ai.chat.respond(
        request, body, claims=claims, use="docs", tenant_id=None, actions=ctx.actions,
        refusal_reply="Não consigo ajudar com esse pedido.", tool_labels=docs_tools.LABELS,
        run={
            "key": key,
            "system": await ai.knowledge.system(
                SYSTEM,
                ai.knowledge.docs_block(await ai.knowledge.docs_text()),
                dynamic=f"Hoje é {date.today().isoformat()}. Quem pergunta: {who}."
                        + (f" Página aberta: {body.page}." if body.page else ""),
            ),
            "tools": docs_tools.tools(ctx),
            "max_tokens": 4000,
            "max_iterations": 6,
            "effort": s.docs_effort,
            "error_message": "A IA não respondeu. Tente de novo.",
        },
    )


class RequestIn(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=3, max_length=2000)
    question: str | None = Field(None, max_length=2000)
    page: str | None = Field(None, max_length=200)
    tenant_id: UUID | None = None
    source: Literal["docs_ai", "docs_form"] = "docs_ai"


_arq = None


async def _enqueue_clickup(request_id: UUID) -> None:
    global _arq
    from arq import create_pool
    from arq.connections import RedisSettings
    try:
        _arq = _arq or await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
        await _arq.enqueue_job("clickup_create_task", str(request_id))
        state, err = "pending", None
    except Exception as exc:   # noqa: BLE001
        log.warning("Fila indisponível para o ClickUp: %s", exc)
        state, err = "failed", "Fila indisponível ao registrar"
    async with system_tx() as conn:
        await conn.execute("update platform.product_requests set clickup_status = $2, clickup_error = $3 where id = $1",
                           request_id, state, err)


@router.post("/requests", status_code=201)
async def create_request(body: RequestIn, claims: dict = Depends(current_claims)):
    """Registra um pedido de funcionalidade (vem do botão "Registrar como sugestão")."""
    try:
        async with user_tx(claims) as conn:
            rid = await conn.fetchval("select platform.create_product_request($1, $2, $3, $4, $5, $6)",
                                      body.title, body.description, body.question, body.page, body.tenant_id,
                                      body.source)
    except asyncpg.CheckViolationError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Limite de pedidos por dia atingido.") from exc
    s = get_settings()
    if s.clickup_api_token and s.clickup_list_id:
        await _enqueue_clickup(rid)
    return {"id": str(rid)}


class FeedbackIn(BaseModel):
    page: str = Field(min_length=1, max_length=200)
    helpful: bool
    comment: str | None = Field(None, max_length=1000)


@router.post("/feedback", status_code=204, dependencies=[Depends(limit("docs-feedback", 30, 3600))])
async def feedback(body: FeedbackIn) -> None:
    """"Este guia ajudou?". Público, sem identificação, com limite por IP."""
    async with system_tx() as conn:
        await conn.execute("insert into platform.docs_feedback (page, helpful, comment) values ($1, $2, $3)",
                           body.page, body.helpful, (body.comment or "").strip() or None)


# ---------------------------------------------------------------- backoffice
@admin_router.get("/requests")
async def admin_requests(status_: str | None = Query(None, alias="status"), claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        return _plain(await conn.fetch("select * from platform.admin_product_requests($1)", status_))


class RequestStatusIn(BaseModel):
    status: Literal["new", "planned", "done", "declined"]


@admin_router.patch("/requests/{request_id}")
async def admin_request_status(request_id: UUID, body: RequestStatusIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn, "requests.manage")
        await conn.execute("select platform.admin_set_request_status($1, $2)", request_id, body.status)
    return {"ok": True}


@admin_router.post("/requests/{request_id}/clickup")
async def admin_request_retry(request_id: UUID, claims: dict = Depends(current_claims)):
    """Tenta de novo criar a tarefa no ClickUp."""
    async with user_tx(claims) as conn:
        await _require(conn, "requests.manage")
    s = get_settings()
    if not (s.clickup_api_token and s.clickup_list_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "ClickUp não configurado (CLICKUP_API_TOKEN e CLICKUP_LIST_ID).")
    await _enqueue_clickup(request_id)
    return {"ok": True}


@admin_router.get("/docs-feedback")
async def admin_docs_feedback(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        return _plain(await conn.fetch("select * from platform.admin_docs_feedback()"))
