"""Execução única dos chats com ferramentas (assistente de escalas, documentação e backoffice).

Antes, cada chat montava o próprio tool runner e tratava erro e recusa do seu jeito. Agora todos passam por
`run_tools`, que cuida de: modelo e reserva em caso de recusa, cache do histórico, registro de uso, erro e resposta
vazia. Os roteadores só dizem o prompt, as ferramentas e os limites.
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, status

from ..config import get_settings
from . import claude as _client
from .usage import Usage

log = logging.getLogger("tavat.ai")

EMPTY_REPLY = "Não consegui concluir a resposta. Tente uma pergunta mais específica."


def to_messages(history) -> list[dict]:
    """Histórico do chat (role e text) no formato da API. A conversa precisa começar por uma pergunta: as falas
    iniciais do assistente (a saudação da tela) saem."""
    messages = [{"role": m.role, "content": m.text} for m in history]
    while messages and messages[0]["role"] != "user":
        messages = messages[1:]
    if not messages:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Envie uma pergunta.")
    return messages


@dataclass
class ChatResult:
    reply: str
    refused: bool = False
    stop_reason: str | None = None


async def run_tools(*, use: str, system: list[dict], tools: list, messages: list[dict], max_tokens: int,
                    max_iterations: int, effort: str, tenant_id: UUID | None = None, user_id: str | None = None,
                    error_message: str = "O assistente não respondeu. Tente de novo.") -> ChatResult:
    usage = Usage(use, tenant_id, user_id)
    runner = _client.client().beta.messages.tool_runner(
        model=get_settings().claude_model,
        max_tokens=max_tokens,
        system=system,
        tools=tools,
        messages=messages,
        max_iterations=max_iterations,
        output_config={"effort": effort},
        # Cache automático do histórico: a cada rodada de ferramentas, o que já foi enviado é lido do cache.
        cache_control={"type": "ephemeral"},
        betas=[_client.FALLBACK_BETA],
        fallbacks="default",
    )
    final = None
    try:
        async for message in runner:
            usage.add(message)
            final = message
    except HTTPException:
        # Erro de permissão vindo de uma ferramenta (403, 404): segue para a pessoa como está.
        await usage.save("error")
        raise
    except Exception as exc:   # noqa: BLE001
        log.exception("Falha da IA (%s)", use)
        await usage.save("error")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, error_message) from exc
    if final is None:
        await usage.save("error")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, error_message)
    if final.stop_reason == "refusal":
        await usage.save("refusal", final.stop_reason)
        return ChatResult("", refused=True, stop_reason=final.stop_reason)
    reply = _client.text_of(final).strip()
    # Sem texto: acabaram as rodadas (max_iterations) ou os tokens no meio de uma chamada de ferramenta.
    await usage.save("ok" if reply else "empty", final.stop_reason)
    return ChatResult(reply or EMPTY_REPLY, stop_reason=final.stop_reason)
