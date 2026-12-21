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
from pydantic import Field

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
    """Pergunta ao assistente. Com `Accept: text/event-stream`, a resposta vem em streaming (veja app.ai.chat)."""
    if not ai.enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Assistente indisponível: configure ANTHROPIC_API_KEY no .env da API.")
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
    await limits.check(tenant_id, claims["sub"], EMPRESA.use, ent)

    ctx = ToolContext(claims, tenant_id=tenant_id, request=request, roles=roles)
    return await ai.chat.respond(
        request, body, claims=claims, use=EMPRESA.use, tenant_id=tenant_id, actions=ctx.actions,
        refusal_reply=EMPRESA.refusal_reply, tool_labels=EMPRESA.labels(),
        run={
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
