"""Núcleo da IA da Tavat (docs/plano-ia-assistente-geral.md).

- claude: cliente do Claude, reserva em caso de recusa e prompt de sistema em blocos com cache.
- keys: de qual chave sai cada pergunta (empresa, plataforma ou .env), guardadas cifradas.
- runner: execução única dos chats com ferramentas, em streaming.
- conversations: conversas guardadas no servidor por 90 dias.
- chat: o caminho comum de uma pergunta (histórico, JSON ou SSE, gravação).
- usage: registro de tokens, cache e resultado de cada pergunta.
- knowledge: fatos da plataforma e regras atuais, comuns a todos os assistentes.
"""

from . import chat, conversations, keys, knowledge
from .claude import FALLBACK_BETA, client, system_blocks, text_of
from .keys import Key, enabled
from .runner import EMPTY_REPLY, ChatResult, events
from .usage import Usage

__all__ = ["FALLBACK_BETA", "client", "enabled", "Key", "system_blocks", "text_of", "EMPTY_REPLY", "ChatResult",
           "events", "Usage", "knowledge", "chat", "conversations", "keys"]
