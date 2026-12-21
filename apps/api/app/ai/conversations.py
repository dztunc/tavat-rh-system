"""Conversas guardadas no servidor (docs/plano-ia-assistente-geral.md, fase 3), por 90 dias.

O histórico é o que a API recebeu e devolveu, mensagem por mensagem, e só cresce: nada é editado nem apagado no
meio, porque o modelo confere se o histórico reenviado é o mesmo que ele produziu. Cada pessoa só lê e continua as
próprias conversas; a leitura passa pelo RLS (user_tx) e a gravação pelo backend.
"""

import json
from uuid import UUID

from fastapi import HTTPException, status

from ..db import system_tx, user_tx

MAX_MESSAGES = 120      # acima disso, a pessoa começa outra conversa (o histórico inteiro vai a cada pergunta)
RETENTION_DAYS = 90


async def load(claims: dict, conversation_id: UUID, use: str, tenant_id: UUID | None) -> list[dict]:
    """Histórico da conversa no formato da API. 404 se não for de quem pergunta, de outro assistente ou empresa."""
    async with user_tx(claims) as conn:
        conv = await conn.fetchrow(
            "select use, tenant_id from platform.ai_conversations where id = $1", conversation_id)
        if not conv or conv["use"] != use or conv["tenant_id"] != tenant_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversa não encontrada")
        rows = await conn.fetch(
            "select role, content from platform.ai_messages where conversation_id = $1 order by id", conversation_id)
    if len(rows) >= MAX_MESSAGES:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta conversa ficou longa. Comece uma nova conversa.")
    return [{"role": r["role"], "content": r["content"]} for r in rows]


async def save(conversation_id: UUID | None, *, user_id: str, use: str, tenant_id: UUID | None, title: str,
               messages: list[dict]) -> UUID:
    """Acrescenta as mensagens da pergunta (a pergunta, as respostas e os resultados das ferramentas)."""
    async with system_tx() as conn:
        if conversation_id is None:
            conversation_id = await conn.fetchval(
                """insert into platform.ai_conversations (user_id, tenant_id, use, title)
                   values ($1::uuid, $2, $3, $4) returning id""",
                user_id, tenant_id, use, (title.strip() or "Conversa")[:120])
        await conn.executemany(
            "insert into platform.ai_messages (conversation_id, role, content) values ($1, $2, $3)",
            [(conversation_id, m["role"], json.loads(json.dumps(m["content"], default=str))) for m in messages])
        await conn.execute(
            "update platform.ai_conversations set updated_at = now(), turns = turns + 1 where id = $1",
            conversation_id)
    return conversation_id


async def list_for(claims: dict, use: str, tenant_id: UUID | None) -> list[dict]:
    async with user_tx(claims) as conn:
        rows = await conn.fetch(
            """select id, title, created_at, updated_at, turns from platform.ai_conversations
               where use = $1 and tenant_id is not distinct from $2 order by updated_at desc limit 50""",
            use, tenant_id)
    return [{**dict(r), "id": str(r["id"])} for r in rows]


async def read(claims: dict, conversation_id: UUID) -> dict:
    """A conversa como a tela mostra. RLS: só a dona."""
    async with user_tx(claims) as conn:
        conv = await conn.fetchrow(
            "select id, use, tenant_id, title, updated_at from platform.ai_conversations where id = $1",
            conversation_id)
        if not conv:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversa não encontrada")
        rows = await conn.fetch(
            "select role, content from platform.ai_messages where conversation_id = $1 order by id", conversation_id)
    return {"id": str(conv["id"]), "use": conv["use"], "title": conv["title"], "updated_at": conv["updated_at"],
            "tenant_id": str(conv["tenant_id"]) if conv["tenant_id"] else None,
            "messages": visible([dict(r) for r in rows])}


def visible(messages: list[dict]) -> list[dict]:
    """O que a tela mostra de uma conversa: só o texto da pessoa e do assistente, sem ferramentas nem raciocínio."""
    out = []
    for m in messages:
        content = m["content"]
        text = content if isinstance(content, str) else "".join(
            b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
        if text.strip():
            out.append({"role": m["role"], "text": text.strip()})
    return out


async def delete(claims: dict, conversation_id: UUID) -> None:
    async with user_tx(claims) as conn:
        mine = await conn.fetchval("select 1 from platform.ai_conversations where id = $1", conversation_id)
    if not mine:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversa não encontrada")
    async with system_tx() as conn:
        await conn.execute("delete from platform.ai_conversations where id = $1", conversation_id)


async def purge(conn) -> int:
    return await conn.fetchval("select platform.ai_purge_conversations($1)", RETENTION_DAYS)
