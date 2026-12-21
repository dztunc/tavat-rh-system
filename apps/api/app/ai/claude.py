"""Cliente do Claude (Anthropic SDK) compartilhado pela API."""

from functools import lru_cache

import anthropic

# Se o modelo principal recusar por política, a API repete no modelo de reserva indicado pela Anthropic.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


@lru_cache(maxsize=64)
def client(api_key: str) -> anthropic.AsyncAnthropic:
    """Um cliente por chave (a da empresa, a da plataforma ou a do .env; veja app.ai.keys)."""
    return anthropic.AsyncAnthropic(api_key=api_key, timeout=60.0, max_retries=2)


def text_of(message) -> str:
    return "".join(b.text for b in message.content if b.type == "text")


def system_blocks(*static: str, dynamic: str = "") -> list[dict]:
    """Prompt de sistema em blocos, pronto para o cache.

    Os blocos fixos vêm primeiro e o último deles leva a marca de cache: tudo até ali (ferramentas e textos
    fixos) é lido do cache nas próximas perguntas. O que muda a cada pergunta (data, quem pergunta, página
    aberta) vem depois da marca, para não invalidar o que está guardado.
    """
    blocks: list[dict] = [{"type": "text", "text": t} for t in static if t]
    blocks[-1]["cache_control"] = {"type": "ephemeral"}
    if dynamic:
        blocks.append({"type": "text", "text": dynamic})
    return blocks
