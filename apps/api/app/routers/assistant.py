"""Assistente da empresa (docs/plano-ia-assistente-geral.md, fase 4): um chat só para RH, gerentes e
administradores, com escalas, marketplace, ponto, financeiro, conta e documentação.

O Claude conversa e decide quais ferramentas usar; as ferramentas rodam com a identidade de quem perguntou (RLS),
então o assistente só vê e mexe no que a pessoa já poderia. Ele só cria RASCUNHOS de escala e mostra sugestões que a
pessoa confirma na tela. O perfil e as áreas liberadas estão em app.ai.personas; as ferramentas, em app.ai.tools.
"""

import logging
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from .. import ai
from ..ai.personas import ASSISTANT_ROLES, EMPRESA
from ..ai.tools import THIRD_PARTY_NOTE, ToolContext
from ..auth import current_claims
from ..ai import limits
from ..billing import entitlements, require_plan
from ..config import get_settings
from ..db import user_tx

router = APIRouter(tags=["assistant"])
log = logging.getLogger("tavat.assistant")


class AssistantIn(ai.chat.ChatIn):
    page: str | None = Field(None, max_length=200, description="Tela aberta no app, ex.: /app/escalas")


@router.post("/tenants/{tenant_id}/assistant")
async def assistant(tenant_id: UUID, body: AssistantIn, request: Request, claims: dict = Depends(current_claims)):
    """Pergunta ao assistente. Com `Accept: text/event-stream`, a resposta vem em streaming (veja app.ai.chat).
    Usa a chave do Claude da empresa, se o admin colocou uma; senão, a da plataforma."""
    async with user_tx(claims) as conn:
        roles = frozenset(r["role"] for r in await conn.fetch(
            """select role from identity.memberships
               where tenant_id = $1 and user_id = $2::uuid and active
                 and identity.has_role(tenant_id, array[role])""", tenant_id, claims["sub"]))   # empresa ativa
        roles &= ASSISTANT_ROLES
        if roles:
            await require_plan(conn, tenant_id, "assistente_ia")
            ent = await entitlements(conn, tenant_id)
    if not roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "O assistente é para a equipe de gestão da empresa")
    key = await ai.keys.require(tenant_id)
    if not key.own:   # com a chave da própria empresa, o custo é dela e o limite do plano não vale
        await limits.check(tenant_id, claims["sub"], EMPRESA.use, ent)

    ctx = ToolContext(claims, tenant_id=tenant_id, request=request, roles=roles)
    return await ai.chat.respond(
        request, body, claims=claims, use=EMPRESA.use, tenant_id=tenant_id, actions=ctx.actions,
        refusal_reply=EMPRESA.refusal_reply, tool_labels=EMPRESA.labels(),
        run={
            "key": key,
            "system": await ai.knowledge.system(
                EMPRESA.role, THIRD_PARTY_NOTE, ai.knowledge.docs_block(await ai.knowledge.docs_text()),
                dynamic=f"Hoje é {date.today().isoformat()}. Papéis de quem pergunta nesta empresa: "
                        f"{', '.join(sorted(roles))}." + (f" Tela aberta: {body.page}." if body.page else "")),
            "tools": EMPRESA.tools(ctx),
            "max_tokens": EMPRESA.max_tokens,
            "max_iterations": EMPRESA.max_iterations,
            "effort": get_settings().assistant_effort,
        },
    )


class AiKeyIn(BaseModel):
    api_key: str = Field(min_length=1, max_length=400)


async def _require_admin(tenant_id: UUID, claims: dict) -> None:
    async with user_tx(claims) as conn:
        ok = await conn.fetchval("select identity.has_role($1, array['tenant_admin'])", tenant_id)
    if not ok:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só o administrador da empresa mexe na chave do Claude")


@router.get("/tenants/{tenant_id}/ai/key")
async def get_ai_key(tenant_id: UUID, claims: dict = Depends(current_claims)):
    """Se a empresa tem chave do Claude própria (só os 4 últimos caracteres) e qual chave está valendo."""
    await _require_admin(tenant_id, claims)
    return await ai.keys.describe(tenant_id)


@router.put("/tenants/{tenant_id}/ai/key")
async def put_ai_key(tenant_id: UUID, body: AiKeyIn, claims: dict = Depends(current_claims)):
    """Coloca ou troca a chave do Claude da empresa. Ela é testada na Anthropic antes de ser guardada (cifrada).
    Com chave própria, o assistente da empresa sai da conta dela e os limites de perguntas do plano não valem."""
    await _require_admin(tenant_id, claims)
    return await ai.keys.save(tenant_id, body.api_key, claims["sub"])


@router.delete("/tenants/{tenant_id}/ai/key")
async def delete_ai_key(tenant_id: UUID, claims: dict = Depends(current_claims)):
    """Remove a chave da empresa: o assistente volta a usar a da Tavat, com os limites do plano."""
    await _require_admin(tenant_id, claims)
    return await ai.keys.remove(tenant_id, claims["sub"])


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
