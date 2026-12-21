"""Execução única dos chats com ferramentas (assistente de escalas, documentação e backoffice).

Todos passam por `events`, que cuida de: modelo e reserva em caso de recusa, cache do histórico, registro de uso,
erro, resposta vazia e as mensagens novas da conversa (para guardar). A resposta vem em streaming: o texto chega aos
pedaços e cada ferramenta consultada vira um aviso. `chat.respond` transmite os eventos (SSE) ou devolve o JSON do
fim. Os roteadores só dizem o prompt, as ferramentas e os limites.
"""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import UUID

from fastapi import HTTPException, status

from ..config import get_settings
from . import claude as _client
from .keys import Key
from .usage import Usage

log = logging.getLogger("tavat.ai")

EMPTY_REPLY = "Não consegui concluir a resposta. Tente uma pergunta mais específica."


def _jsonable(message: dict) -> dict:
    """Mensagem da API como JSON puro, do jeito que volta a ser enviada (os blocos de raciocínio vão intactos)."""
    content = message["content"]
    if not isinstance(content, str):
        content = [b.model_dump(mode="json", exclude_none=True) if hasattr(b, "model_dump") else b for b in content]
    return {"role": message["role"], "content": content}


@dataclass
class ChatResult:
    reply: str
    refused: bool = False
    stop_reason: str | None = None
    new_messages: list[dict] = field(default_factory=list)   # a pergunta e tudo o que veio depois, para guardar


async def events(*, use: str, key: Key, system: list[dict], tools: list, messages: list[dict], max_tokens: int,
                 max_iterations: int, effort: str, tenant_id: UUID | None = None, user_id: str | None = None,
                 error_message: str = "O assistente não respondeu. Tente de novo.") -> AsyncIterator[dict]:
    """Eventos da resposta: {"type": "text", "text"}, {"type": "tool", "name"} e, por último, {"type": "done",
    "result": ChatResult}. O texto do "done" é o que vale: substitui o transmitido (que pode ter vindo de uma rodada
    anterior às ferramentas, ou de um modelo trocado pela reserva no meio). Falha vira HTTPException; quem transmite
    converte em um evento de erro.

    `messages` é o histórico inteiro, terminando na pergunta nova; o histórico guardado não é alterado. `key` é a
    chave escolhida por app.ai.keys (a da empresa, a da plataforma ou a do .env)."""
    usage = Usage(use, tenant_id, user_id, own_key=key.own)
    new_messages = [_jsonable(messages[-1])]
    runner = _client.client(key.value).beta.messages.tool_runner(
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
        stream=True,
    )
    final = None
    try:
        async for stream in runner:
            async for event in stream:
                if event.type == "text" and event.text:
                    yield {"type": "text", "text": event.text}
                elif event.type == "content_block_start" and event.content_block.type == "tool_use":
                    yield {"type": "tool", "name": event.content_block.name}
            final = await stream.get_final_message()
            usage.add(final)
            new_messages.append(_jsonable(final.to_param()))
            if final.stop_reason == "tool_use":
                # O runner guarda a resposta das ferramentas: ela roda uma vez só e segue para a próxima rodada.
                response = await runner.generate_tool_call_response()
                if response is not None:
                    new_messages.append(_jsonable(response))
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
        # A recusa não entra no histórico: a conversa continua de onde estava.
        yield {"type": "done", "result": ChatResult("", refused=True, stop_reason=final.stop_reason)}
        return
    reply = _client.text_of(final).strip()
    # Sem texto: acabaram as rodadas (max_iterations) ou os tokens no meio de uma chamada de ferramenta.
    await usage.save("ok" if reply else "empty", final.stop_reason)
    # Só uma resposta terminada entra no histórico. Cortada no meio de uma ferramenta, a próxima pergunta seria
    # recusada pela API; a pessoa pergunta de novo.
    finished = reply and final.stop_reason in ("end_turn", "stop_sequence")
    yield {"type": "done", "result": ChatResult(reply or EMPTY_REPLY, stop_reason=final.stop_reason,
                                                new_messages=new_messages if finished else [])}
