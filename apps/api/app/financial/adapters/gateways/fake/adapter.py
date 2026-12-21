"""FakeGateway: gateway simulado para desenvolvimento e testes (ADR-013). Nunca roda em produção (registry).

Fala o mesmo "dialeto" de cobrança do Asaas (status e formato do payload), para que a simulação local
(/billing/simulate) passe pelo mesmo caminho do webhook real. Guarda em memória do processo o que criou por
externalReference, então a conciliação (find_*) se comporta como no gateway de verdade. Ids começam com "sim_".
"""

import secrets
from datetime import date

from ....ports import Charge, WebhookEvent
from ..asaas import mapper


class FakeGateway:
    name = "simulated"
    environment = "simulated"
    is_simulated = True

    def __init__(self):
        self.customers: dict[str, str] = {}          # externalReference -> id
        self.subscriptions: dict[str, str] = {}
        self.charges: dict[str, Charge] = {}
        self.refunds: dict[str, list[int]] = {}      # cobrança -> estornos concluídos, em centavos
        self.calls: list[tuple[str, dict]] = []      # o que foi pedido (útil nos testes)

    @staticmethod
    def _id(kind: str) -> str:
        return f"sim_{kind}_{secrets.token_hex(6)}"

    # ------------------------------------------------------------ clientes
    async def find_customer(self, external_reference: str) -> str | None:
        return self.customers.get(external_reference)

    async def create_customer(self, *, name: str, cpf_cnpj: str, email: str, external_reference: str) -> str:
        self.calls.append(("create_customer", {"external_reference": external_reference}))
        cid = self._id("cus")
        self.customers[external_reference] = cid
        return cid

    async def update_customer(self, customer_id: str, *, name: str, cpf_cnpj: str, email: str) -> None:
        self.calls.append(("update_customer", {"customer_id": customer_id}))

    # ------------------------------------------------------------ assinaturas
    async def find_subscription(self, external_reference: str) -> str | None:
        return self.subscriptions.get(external_reference)

    async def create_subscription(self, *, customer_id: str, value_cents: int, billing_type: str, next_due: date,
                                  description: str, external_reference: str) -> str:
        self.calls.append(("create_subscription", {"external_reference": external_reference, "value_cents": value_cents}))
        sid = self._id("sub")
        self.subscriptions[external_reference] = sid
        return sid

    async def update_subscription(self, subscription_id: str, *, value_cents: int, billing_type: str,
                                  description: str) -> None:
        self.calls.append(("update_subscription", {"subscription_id": subscription_id, "value_cents": value_cents}))

    async def cancel_subscription(self, subscription_id: str) -> None:
        self.calls.append(("cancel_subscription", {"subscription_id": subscription_id}))

    # ------------------------------------------------------------ cobranças avulsas
    async def find_charge(self, external_reference: str) -> Charge | None:
        return self.charges.get(external_reference)

    async def create_charge(self, *, customer_id: str, value_cents: int, billing_type: str, due: date,
                            description: str, external_reference: str) -> Charge:
        self.calls.append(("create_charge", {"external_reference": external_reference, "value_cents": value_cents,
                                             "due": due.isoformat()}))
        ch = Charge(self._id("pay"))
        self.charges[external_reference] = ch
        return ch

    async def cancel_charge(self, charge_id: str) -> None:
        self.calls.append(("cancel_charge", {"charge_id": charge_id}))

    # ------------------------------------------------------------ estornos
    def refund_blocked(self, billing_type: str | None) -> str | None:
        return None                                   # simulação: qualquer forma de pagamento

    async def refund_charge(self, charge_id: str, *, value_cents: int, description: str) -> None:
        """Estorno simulado: concluído na hora (o billing manda o evento simulado pelo mesmo caminho do webhook)."""
        self.calls.append(("refund_charge", {"charge_id": charge_id, "value_cents": value_cents}))
        self.refunds.setdefault(charge_id, []).append(value_cents)

    async def refunded_cents(self, charge_id: str) -> int | None:
        return sum(self.refunds[charge_id]) if charge_id in self.refunds else None

    def is_refund_event(self, event: str) -> bool:
        return event in mapper.REFUND_EVENTS

    def refund_denied(self, event: str, payment: dict) -> str | None:
        return mapper.refund_denied(event, payment)

    # ------------------------------------------------------------ cobranças
    def invoice_status(self, event: str, payment: dict) -> str:
        return mapper.invoice_status(event, payment)

    async def get_payment_status(self, payment_id: str) -> str | None:
        return None                                   # sem fonte externa: transição duvidosa não se confirma

    # ------------------------------------------------------------ nota fiscal
    def fiscal_enabled(self) -> bool:
        return False

    async def configure_invoice(self, subscription_id: str) -> None:
        return None

    # ------------------------------------------------------------ webhook
    def verify_webhook(self, headers: dict[str, str]) -> bool:
        return False                                  # não recebe webhook de fora: a simulação é interna

    def parse_webhook(self, body: dict) -> WebhookEvent | None:
        payment = body.get("payment")
        event = str(body.get("event", ""))
        if not payment or not event.startswith("PAYMENT_"):
            return None
        return WebhookEvent(event_id=str(body.get("id") or f"{event}:{payment['id']}"), event=event, payment=payment)
