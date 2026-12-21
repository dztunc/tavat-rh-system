"""Núcleo da IA da Tavat (docs/plano-ia-assistente-geral.md).

- claude: cliente do Claude, reserva em caso de recusa e prompt de sistema em blocos com cache.
- runner: execução única dos chats com ferramentas, em streaming.
- conversations: conversas guardadas no servidor por 90 dias.
- chat: o caminho comum de uma pergunta (histórico, JSON ou SSE, gravação).
- usage: registro de tokens, cache e resultado de cada pergunta.
- knowledge: fatos da plataforma e regras atuais, comuns a todos os assistentes.
"""

from . import chat, conversations, knowledge
from .claude import FALLBACK_BETA, client, enabled, system_blocks, text_of
from .runner import EMPTY_REPLY, ChatResult, events
from .usage import Usage

__all__ = ["FALLBACK_BETA", "client", "enabled", "system_blocks", "text_of", "EMPTY_REPLY", "ChatResult",
           "events", "Usage", "knowledge", "chat", "conversations"]
