"""Tradução entre o vocabulário do Asaas e o da Tavat. Só este arquivo conhece os status do Asaas."""

# Status de cobrança do Asaas -> status da fatura na Tavat. Estorno e disputa em andamento continuam "paid" até
# o desfecho (REFUNDED); a Fase 3 trata disputas como estado próprio.
PAYMENT_STATUS = {
    "PENDING": "pending", "AWAITING_RISK_ANALYSIS": "pending", "OVERDUE": "overdue",
    "RECEIVED": "paid", "CONFIRMED": "paid", "RECEIVED_IN_CASH": "paid",
    "REFUNDED": "refunded", "REFUND_REQUESTED": "paid", "REFUND_IN_PROGRESS": "paid",
    "CHARGEBACK_REQUESTED": "paid", "CHARGEBACK_DISPUTE": "paid", "AWAITING_CHARGEBACK_REVERSAL": "paid",
    "DUNNING_REQUESTED": "overdue", "DUNNING_RECEIVED": "paid",
}


def invoice_status(event: str, payment: dict) -> str:
    """Estado de fatura que um evento indica. Cobrança apagada vira "cancelled"; status desconhecido, "pending"."""
    if event == "PAYMENT_DELETED":
        return "cancelled"
    return PAYMENT_STATUS.get(payment.get("status", ""), "pending")


def payment_status(remote: dict | None) -> str | None:
    """Status traduzido de uma consulta GET /payments/{id}; None se não reconhecido."""
    return PAYMENT_STATUS.get(remote.get("status", "")) if remote else None
