"""O caminho comum de uma pergunta aos chats com ferramentas: histórico guardado, resposta em JSON ou em streaming
(SSE) e a conversa gravada no fim.

A tela manda só a pergunta nova e o id da conversa; o histórico vem do servidor. Com `Accept: text/event-stream`,
a resposta chega em eventos:

    event: text   data: {"text": "pedaço"}
    event: tool   data: {"label": "Consultando as equipes…"}
    event: done   data: {"reply", "actions", "conversation_id", "refused"}
    event: error  data: {"status", "detail"}

Sem esse cabeçalho, a resposta é o JSON do "done".
"""

import json
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import conversations
from .runner import ChatResult, events

DEFAULT_TOOL_LABEL = "Consultando os dados…"


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: UUID | None = None


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


async def respond(request: Request, body: ChatIn, *, claims: dict, use: str, tenant_id: UUID | None,
                  run: dict, actions: list[dict], refusal_reply: str,
                  tool_labels: dict[str, str] | None = None):
    """`run` são os argumentos de `runner.events` sem `messages`, `use`, `tenant_id` e `user_id`."""
    question = body.message.strip()
    if not question:
        raise HTTPException(422, "Envie uma pergunta.")
    history = await conversations.load(claims, body.conversation_id, use, tenant_id) if body.conversation_id else []
    kwargs = {**run, "messages": [*history, {"role": "user", "content": question}], "use": use,
              "tenant_id": tenant_id, "user_id": claims["sub"]}
    labels = tool_labels or {}

    async def finish(result: ChatResult) -> dict:
        conversation_id = body.conversation_id
        if result.new_messages:
            conversation_id = await conversations.save(
                conversation_id, user_id=claims["sub"], use=use, tenant_id=tenant_id, title=question[:80],
                messages=result.new_messages)
        return {"reply": refusal_reply if result.refused else result.reply, "actions": actions,
                "conversation_id": str(conversation_id) if conversation_id else None, "refused": result.refused}

    if "text/event-stream" not in request.headers.get("accept", ""):
        async for event in events(**kwargs):
            if event["type"] == "done":
                return await finish(event["result"])
        raise HTTPException(502, run.get("error_message", "O assistente não respondeu."))

    async def stream():
        try:
            async for event in events(**kwargs):
                if event["type"] == "text":
                    yield _sse("text", {"text": event["text"]})
                elif event["type"] == "tool":
                    yield _sse("tool", {"label": labels.get(event["name"], DEFAULT_TOOL_LABEL)})
                elif event["type"] == "done":
                    yield _sse("done", await finish(event["result"]))
        except HTTPException as exc:
            yield _sse("error", {"status": exc.status_code, "detail": exc.detail})

    # no-transform e X-Accel-Buffering: proxies (Traefik, nginx) não seguram nem comprimem os eventos.
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
