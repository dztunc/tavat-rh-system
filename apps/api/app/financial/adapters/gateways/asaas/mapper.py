"""Tradução entre o vocabulário do Asaas e o da Tavat. Só este arquivo conhece os status do Asaas."""

from ....money import to_cents

# Status de cobrança do Asaas -> status da fatura na Tavat. Estorno e disputa em andamento continuam "paid" até
# o desfecho (REFUNDED); a Fase 3 trata disputas como estado próprio.
PAYMENT_STATUS = {
    "PENDING": "pending", "AWAITING_RISK_ANALYSIS": "pending", "OVERDUE": "overdue",
    "RECEIVED": "paid", "CONFIRMED": "paid", "RECEIVED_IN_CASH": "paid",
    "REFUNDED": "refunded", "REFUND_REQUESTED": "paid", "REFUND_IN_PROGRESS": "paid",
    "CHARGEBACK_REQUESTED": "paid", "CHARGEBACK_DISPUTE": "paid", "AWAITING_CHARGEBACK_REVERSAL": "paid",
    "DUNNING_REQUESTED": "overdue", "DUNNING_RECEIVED": "paid",
}


REFUNDABLE = {"PIX", "CREDIT_CARD"}                    # boleto: o Asaas pede os dados bancários de quem pagou

# Eventos de estorno: depois deles a Tavat confere quanto já voltou (o evento não diz qual pedido atendeu).
REFUND_EVENTS = {"PAYMENT_REFUNDED", "PAYMENT_PARTIALLY_REFUNDED", "PAYMENT_REFUND_IN_PROGRESS",
                 "PAYMENT_REFUND_DENIED"}


def refund_blocked(billing_type: str | None) -> str | None:
    if billing_type in REFUNDABLE:
        return None
    if billing_type == "BOLETO":
        return ("Boleto pago se estorna pelo painel do Asaas: quem pagou informa os dados bancários. "
                "Quando o Asaas concluir, o estorno aparece aqui sozinho.")
    return "Esta fatura ainda não tem a forma de pagamento confirmada; não dá para estornar pela Tavat."


def refund_denied(event: str, payment: dict) -> str | None:
    if event != "PAYMENT_REFUND_DENIED":
        return None
    return str((payment.get("additionalInfo") or {}).get("denialReason") or "Estorno negado pelo Asaas")[:1000]


def refunded_cents(refunds: list[dict]) -> int:
    """Total devolvido: só estornos concluídos (DONE). Pendentes e cancelados não contam."""
    return sum(to_cents(r.get("value") or 0) for r in refunds if r.get("status") == "DONE")


def invoice_status(event: str, payment: dict) -> str:
    """Estado de fatura que um evento indica. Cobrança apagada vira "cancelled"; status desconhecido, "pending"."""
    if event == "PAYMENT_DELETED":
        return "cancelled"
    return PAYMENT_STATUS.get(payment.get("status", ""), "pending")


def payment_status(remote: dict | None) -> str | None:
    """Status traduzido de uma consulta GET /payments/{id}; None se não reconhecido."""
    return PAYMENT_STATUS.get(remote.get("status", "")) if remote else None
