"""Adaptador do Asaas para assinaturas (implementa ports.PaymentGateway)."""

import hmac
from collections.abc import Callable
from datetime import date

from .....config import Settings, get_settings
from ....money import to_reais
from ....ports import Charge, WebhookEvent
from . import mapper
from .client import AsaasClient


class AsaasGateway:
    name = "asaas"
    is_simulated = False

    def __init__(self, settings: Callable[[], Settings] = get_settings, client: AsaasClient | None = None):
        self._settings = settings
        self.client = client or AsaasClient(settings)

    @property
    def environment(self) -> str:
        return self._settings().asaas_env

    # ------------------------------------------------------------ clientes
    async def find_customer(self, external_reference: str) -> str | None:
        row = await self.client.find_one("/customers", external_reference)
        return row["id"] if row else None

    async def create_customer(self, *, name: str, cpf_cnpj: str, email: str, external_reference: str) -> str:
        out = await self.client.call("POST", "/customers", {
            "name": name, "cpfCnpj": cpf_cnpj, "email": email, "externalReference": external_reference,
            "notificationDisabled": False})
        return out["id"]

    async def update_customer(self, customer_id: str, *, name: str, cpf_cnpj: str, email: str) -> None:
        await self.client.call("POST", f"/customers/{customer_id}", {"name": name, "cpfCnpj": cpf_cnpj, "email": email})

    # ------------------------------------------------------------ assinaturas
    async def find_subscription(self, external_reference: str) -> str | None:
        row = await self.client.find_one("/subscriptions", external_reference)
        return row["id"] if row else None

    async def create_subscription(self, *, customer_id: str, value_cents: int, billing_type: str, next_due: date,
                                  description: str, external_reference: str) -> str:
        out = await self.client.call("POST", "/subscriptions", {
            "customer": customer_id, "billingType": billing_type, "value": to_reais(value_cents),
            "nextDueDate": next_due.isoformat(), "cycle": "MONTHLY", "description": description,
            "externalReference": external_reference})
        return out["id"]

    async def update_subscription(self, subscription_id: str, *, value_cents: int, billing_type: str,
                                  description: str) -> None:
        await self.client.call("POST", f"/subscriptions/{subscription_id}", {
            "value": to_reais(value_cents), "billingType": billing_type, "description": description,
            "updatePendingPayments": True})

    async def cancel_subscription(self, subscription_id: str) -> None:
        await self.client.call("DELETE", f"/subscriptions/{subscription_id}")

    # ------------------------------------------------------------ cobranças avulsas
    @staticmethod
    def _charge(row: dict) -> Charge:
        return Charge(row["id"], row.get("invoiceUrl"), row.get("bankSlipUrl"))

    async def find_charge(self, external_reference: str) -> Charge | None:
        row = await self.client.find_one("/payments", external_reference)
        return self._charge(row) if row else None

    async def create_charge(self, *, customer_id: str, value_cents: int, billing_type: str, due: date,
                            description: str, external_reference: str) -> Charge:
        return self._charge(await self.client.call("POST", "/payments", {
            "customer": customer_id, "billingType": billing_type, "value": to_reais(value_cents),
            "dueDate": due.isoformat(), "description": description, "externalReference": external_reference}))

    async def cancel_charge(self, charge_id: str) -> None:
        await self.client.call("DELETE", f"/payments/{charge_id}")

    # ------------------------------------------------------------ estornos
    def refund_blocked(self, billing_type: str | None) -> str | None:
        return mapper.refund_blocked(billing_type)

    async def refund_charge(self, charge_id: str, *, value_cents: int, description: str) -> None:
        # Com "value", o Asaas estorna só esse valor; Pix aceita vários estornos parciais até o total pago.
        await self.client.call("POST", f"/payments/{charge_id}/refund",
                               {"value": to_reais(value_cents), "description": description[:500]})

    async def refunded_cents(self, charge_id: str) -> int | None:
        out = await self.client.call("GET", f"/payments/{charge_id}/refunds", params={"limit": 100})
        return mapper.refunded_cents(out.get("data", []))

    def is_refund_event(self, event: str) -> bool:
        return event in mapper.REFUND_EVENTS

    def refund_denied(self, event: str, payment: dict) -> str | None:
        return mapper.refund_denied(event, payment)

    # ------------------------------------------------------------ cobranças
    def invoice_status(self, event: str, payment: dict) -> str:
        return mapper.invoice_status(event, payment)

    async def get_payment_status(self, payment_id: str) -> str | None:
        return mapper.payment_status(await self.client.call("GET", f"/payments/{payment_id}"))

    # ------------------------------------------------------------ nota fiscal
    def fiscal_enabled(self) -> bool:
        return bool(self._settings().asaas_nfse_service_code)

    async def configure_invoice(self, subscription_id: str) -> None:
        """Nota fiscal de serviço automática a cada pagamento. Repetir é seguro: o Asaas substitui a configuração."""
        s = self._settings()
        if not self.fiscal_enabled():
            return
        await self.client.call("POST", f"/subscriptions/{subscription_id}/invoiceSettings", {
            "municipalServiceCode": s.asaas_nfse_service_code,
            "municipalServiceName": s.asaas_nfse_service_name,
            "effectiveDatePeriod": "ON_PAYMENT_CONFIRMATION",
            "receivedOnly": True,
            "observations": "Assinatura do sistema Tavat de escalas.",
            "taxes": {"retainIss": False, "iss": s.asaas_nfse_iss, "cofins": 0, "csll": 0, "inss": 0, "ir": 0, "pis": 0},
        })

    # ------------------------------------------------------------ webhook
    def verify_webhook(self, headers: dict[str, str]) -> bool:
        """O Asaas manda o token configurado no painel no cabeçalho asaas-access-token."""
        expected = self._settings().asaas_webhook_token
        got = headers.get("asaas-access-token") or ""
        return bool(expected) and hmac.compare_digest(got, expected)

    def parse_webhook(self, body: dict) -> WebhookEvent | None:
        payment = body.get("payment")
        event = str(body.get("event", ""))
        if not payment or not event.startswith("PAYMENT_"):
            return None
        if body.get("additionalInfo"):                 # ex.: motivo da negativa de um estorno (PAYMENT_REFUND_DENIED)
            payment = {**payment, "additionalInfo": body["additionalInfo"]}
        return WebhookEvent(event_id=str(body.get("id") or f"{event}:{payment['id']}"), event=event, payment=payment)
