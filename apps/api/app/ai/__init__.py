"""Núcleo da IA da Tavat (docs/plano-ia-assistente-geral.md).

- claude: cliente do Claude, reserva em caso de recusa e prompt de sistema em blocos com cache.
- runner: execução única dos chats com ferramentas.
- usage: registro de tokens, cache e resultado de cada pergunta.
- knowledge: fatos da plataforma e regras atuais, comuns a todos os assistentes.
"""

from . import knowledge
from .claude import FALLBACK_BETA, client, enabled, system_blocks, text_of
from .runner import EMPTY_REPLY, ChatResult, run_tools, to_messages
from .usage import Usage

__all__ = ["FALLBACK_BETA", "client", "enabled", "system_blocks", "text_of", "EMPTY_REPLY", "ChatResult",
           "run_tools", "to_messages", "Usage", "knowledge"]
