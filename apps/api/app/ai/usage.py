"""Registro do uso da IA: uma linha por pergunta, com tokens, cache e resultado. Nunca o conteúdo da conversa.

Serve para saber quanto cada empresa custa, se o cache está funcionando e quantas respostas falham. Se o banco
falhar, a resposta segue normalmente: perder um registro é melhor do que perder a resposta.
"""

import logging
import time
from dataclasses import dataclass, field
from uuid import UUID

from ..db import system_tx

log = logging.getLogger("tavat.ai")

USES = ("assistant", "admin_assistant", "docs", "onboarding")
OUTCOMES = ("ok", "empty", "refusal", "error")


@dataclass
class Usage:
    use: str
    tenant_id: UUID | None = None
    user_id: str | None = None
    own_key: bool = False          # chave da própria empresa: custo dela, fora do limite do plano
    model: str = ""
    iterations: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    started: float = field(default_factory=time.monotonic)

    def add(self, message) -> None:
        """Soma uma resposta do modelo (cada rodada do tool runner é uma resposta)."""
        u = message.usage
        self.iterations += 1
        self.model = message.model or self.model
        self.input_tokens += u.input_tokens or 0
        self.output_tokens += u.output_tokens or 0
        self.cache_read_tokens += u.cache_read_input_tokens or 0
        self.cache_write_tokens += u.cache_creation_input_tokens or 0

    async def save(self, outcome: str, stop_reason: str | None = None) -> None:
        duration_ms = int((time.monotonic() - self.started) * 1000)
        try:
            async with system_tx() as conn:
                await conn.execute(
                    """insert into platform.ai_usage (use, tenant_id, user_id, model, iterations, input_tokens,
                                                      output_tokens, cache_read_tokens, cache_write_tokens,
                                                      duration_ms, outcome, stop_reason, own_key)
                       values ($1, $2, $3::uuid, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)""",
                    self.use, self.tenant_id, self.user_id, self.model or None, self.iterations, self.input_tokens,
                    self.output_tokens, self.cache_read_tokens, self.cache_write_tokens, duration_ms, outcome,
                    stop_reason, self.own_key)
        except Exception:   # noqa: BLE001
            log.warning("Uso da IA não registrado (%s, %s)", self.use, outcome, exc_info=True)
