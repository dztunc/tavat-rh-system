"""Contratos com os gateways de pagamento, separados por capacidade (ADR-002).

O domínio só conhece estes contratos. Um gateway novo é um adaptador que os implementa e se registra em
`adapters/gateways/registry.py`; nada no billing muda. Valores sempre em centavos (int, ADR-005); cada adaptador
converte para o formato do seu gateway.

Erros: GatewayRejected (recusou, nada criado) e GatewayUnavailable (resultado desconhecido: conciliar pelo
externalReference antes de repetir), de `financial.errors`.
"""

from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

# Estados de fatura da Tavat (os mesmos do frontend).
INVOICE_STATUSES = ("pending", "overdue", "paid", "refunded", "cancelled")


@dataclass(frozen=True)
class WebhookEvent:
    """Evento de cobrança já autenticado, no formato que a Tavat grava em billing.webhook_events."""
    event_id: str            # único por evento no gateway (reentrega mantém o id)
    event: str               # nome do evento no gateway (ex.: PAYMENT_RECEIVED)
    payment: dict            # cobrança no formato do gateway (guardado como veio)


@dataclass(frozen=True)
class Charge:
    """Cobrança avulsa criada no gateway."""
    id: str
    invoice_url: str | None = None
    bank_slip_url: str | None = None


@runtime_checkable
class CustomerPort(Protocol):
    async def find_customer(self, external_reference: str) -> str | None:
        """Conciliação: id do cliente criado com este externalReference, se existir."""

    async def create_customer(self, *, name: str, cpf_cnpj: str, email: str, external_reference: str) -> str: ...

    async def update_customer(self, customer_id: str, *, name: str, cpf_cnpj: str, email: str) -> None: ...


@runtime_checkable
class SubscriptionPort(Protocol):
    async def find_subscription(self, external_reference: str) -> str | None:
        """Conciliação: id da assinatura criada com este externalReference, se existir."""

    async def create_subscription(self, *, customer_id: str, value_cents: int, billing_type: str, next_due: date,
                                  description: str, external_reference: str) -> str:
        """Valores sempre em centavos (ADR-005); o adaptador converte para o formato do gateway."""

    async def update_subscription(self, subscription_id: str, *, value_cents: int, billing_type: str,
                                  description: str) -> None: ...

    async def cancel_subscription(self, subscription_id: str) -> None: ...


@runtime_checkable
class PaymentQueryPort(Protocol):
    def invoice_status(self, event: str, payment: dict) -> str:
        """Estado de fatura da Tavat (INVOICE_STATUSES) que um evento de cobrança deste gateway indica."""

    async def get_payment_status(self, payment_id: str) -> str | None:
        """Estado atual da cobrança no gateway, já traduzido; None se não dá para consultar."""


@runtime_checkable
class ChargePort(Protocol):
    """Cobrança avulsa, fora da assinatura (DEC-FIN-F: diferença de upgrade; DEC-PONTO-A: add-on)."""

    async def find_charge(self, external_reference: str) -> Charge | None:
        """Conciliação: cobrança criada com este externalReference, se existir."""

    async def create_charge(self, *, customer_id: str, value_cents: int, billing_type: str, due: date,
                            description: str, external_reference: str) -> Charge: ...

    async def cancel_charge(self, charge_id: str) -> None: ...


@runtime_checkable
class RefundPort(Protocol):
    """Estorno de uma cobrança paga, total ou parcial (Fase 3)."""

    def refund_blocked(self, billing_type: str | None) -> str | None:
        """Motivo para não estornar esta forma de pagamento pela API (ex.: boleto pede dados bancários de quem
        pagou); None se dá para estornar."""

    async def refund_charge(self, charge_id: str, *, value_cents: int, description: str) -> None:
        """Pede o estorno. O dinheiro só conta como devolvido quando refunded_cents confirmar."""

    async def refunded_cents(self, charge_id: str) -> int | None:
        """Total já devolvido desta cobrança, confirmado no gateway; None se não dá para consultar."""

    def is_refund_event(self, event: str) -> bool:
        """Evento de estorno: depois dele o billing confere quanto já voltou."""

    def refund_denied(self, event: str, payment: dict) -> str | None:
        """Motivo, se o evento diz que o estorno em andamento foi negado."""


@runtime_checkable
class FiscalPort(Protocol):
    def fiscal_enabled(self) -> bool:
        """Nota fiscal automática configurada para este gateway?"""

    async def configure_invoice(self, subscription_id: str) -> None:
        """Liga a nota fiscal de serviço a cada pagamento da assinatura. Repetir é seguro."""


@runtime_checkable
class WebhookPort(Protocol):
    def verify_webhook(self, headers: dict[str, str]) -> bool:
        """O pedido veio mesmo do gateway? (token, assinatura...)"""

    def parse_webhook(self, body: dict) -> WebhookEvent | None:
        """Evento de cobrança do corpo recebido; None para eventos que a Tavat não trata."""


@runtime_checkable
class PaymentGateway(CustomerPort, SubscriptionPort, PaymentQueryPort, ChargePort, RefundPort, FiscalPort, WebhookPort,
                     Protocol):
    """Gateway completo para assinaturas. `name` é o valor gravado na coluna provider dos registros."""

    name: str
    environment: str         # sandbox | production | simulated (gravado nas operações)
    is_simulated: bool       # sem dinheiro de verdade: a Tavat cria a primeira fatura localmente
