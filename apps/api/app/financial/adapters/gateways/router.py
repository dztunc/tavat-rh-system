"""Qual gateway atende cada operação.

- Operação nova (cliente, assinatura): o gateway configurado agora (`current`).
- Registro que já existe (cliente, assinatura, operação, evento de webhook): o gateway em que ele nasceu, pela coluna
  `provider` (`for_record`). Assim um registro do modo simulado nunca é enviado ao Asaas, e trocar o gateway
  configurado não muda o que já existe. Substitui as conferências de prefixo "sim_" da Fase 0.5.
"""

from ....config import get_settings
from ...ports import PaymentGateway
from . import registry


def current() -> PaymentGateway:
    """Gateway das operações novas. Sem gateway resolvido (só acontece fora do boot normal), o simulado."""
    return registry.get(registry.resolve_provider(get_settings()) or "simulated")


def for_record(provider: str | None) -> PaymentGateway:
    """Gateway de um registro existente. Registro sem provider gravado (anterior ao Asaas) usa o configurado."""
    return registry.get(provider) if provider else current()
