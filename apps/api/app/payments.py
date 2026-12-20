"""Adaptador do Asaas (API v3) para as assinaturas.

Sem ASAAS_API_KEY, tudo roda em modo simulado: os identificadores são locais (sim_...) e nenhuma
cobrança sai de verdade. Com a chave de sandbox (ASAAS_ENV=sandbox), as cobranças são de teste.
Documentação: https://docs.asaas.com
"""

import secrets
from datetime import date

import httpx
from fastapi import HTTPException, status

from .config import get_settings

BASE = {"production": "https://api.asaas.com/v3", "sandbox": "https://api-sandbox.asaas.com/v3"}

# Status de cobrança do Asaas -> status da fatura na Tavat.
PAYMENT_STATUS = {
    "PENDING": "pending", "AWAITING_RISK_ANALYSIS": "pending", "OVERDUE": "overdue",
    "RECEIVED": "paid", "CONFIRMED": "paid", "RECEIVED_IN_CASH": "paid",
    "REFUNDED": "refunded", "REFUND_REQUESTED": "paid", "REFUND_IN_PROGRESS": "paid",
    "CHARGEBACK_REQUESTED": "paid", "CHARGEBACK_DISPUTE": "paid", "AWAITING_CHARGEBACK_REVERSAL": "paid",
    "DUNNING_REQUESTED": "overdue", "DUNNING_RECEIVED": "paid",
}


def provider() -> str:
    return "asaas" if get_settings().asaas_api_key else "simulated"


async def _call(method: str, path: str, json: dict | None = None, params: dict | None = None) -> dict:
    s = get_settings()
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.request(method, f"{BASE[s.asaas_env]}{path}", json=json, params=params,
                               headers={"access_token": s.asaas_api_key, "User-Agent": "tavat-rh-system"})
    if r.status_code >= 400:
        try:
            errs = "; ".join(e.get("description", "") for e in r.json().get("errors", []))
        except Exception:   # noqa: BLE001
            errs = r.text[:200]
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Asaas recusou: {errs or r.status_code}")
    return r.json() if r.content else {}


async def create_customer(*, name: str, cpf_cnpj: str, email: str, tenant_id: str) -> str:
    if provider() == "simulated":
        return f"sim_cus_{secrets.token_hex(6)}"
    out = await _call("POST", "/customers", {"name": name, "cpfCnpj": cpf_cnpj, "email": email,
                                             "externalReference": tenant_id, "notificationDisabled": False})
    return out["id"]


async def update_customer(customer_id: str, *, name: str, cpf_cnpj: str, email: str) -> None:
    if provider() == "simulated":
        return
    await _call("POST", f"/customers/{customer_id}", {"name": name, "cpfCnpj": cpf_cnpj, "email": email})


async def create_subscription(*, customer_id: str, value: float, billing_type: str, next_due: date,
                              description: str, tenant_id: str) -> str:
    if provider() == "simulated":
        return f"sim_sub_{secrets.token_hex(6)}"
    out = await _call("POST", "/subscriptions", {
        "customer": customer_id, "billingType": billing_type, "value": round(value, 2),
        "nextDueDate": next_due.isoformat(), "cycle": "MONTHLY", "description": description,
        "externalReference": tenant_id})
    await _invoice_settings(out["id"])
    return out["id"]


async def update_subscription(subscription_id: str, *, value: float, billing_type: str, description: str) -> None:
    if provider() == "simulated":
        return
    await _call("POST", f"/subscriptions/{subscription_id}", {
        "value": round(value, 2), "billingType": billing_type, "description": description,
        "updatePendingPayments": True})


async def cancel_subscription(subscription_id: str) -> None:
    if provider() == "simulated" or subscription_id.startswith("sim_"):
        return
    await _call("DELETE", f"/subscriptions/{subscription_id}")


async def _invoice_settings(subscription_id: str) -> None:
    """Nota fiscal de serviço automática a cada pagamento (só se o código de serviço municipal estiver configurado)."""
    s = get_settings()
    if not s.asaas_nfse_service_code:
        return
    await _call("POST", f"/subscriptions/{subscription_id}/invoiceSettings", {
        "municipalServiceCode": s.asaas_nfse_service_code,
        "municipalServiceName": s.asaas_nfse_service_name,
        "effectiveDatePeriod": "ON_PAYMENT_CONFIRMATION",
        "receivedOnly": True,
        "observations": "Assinatura do sistema Tavat de escalas.",
        "taxes": {"retainIss": False, "iss": s.asaas_nfse_iss, "cofins": 0, "csll": 0, "inss": 0, "ir": 0, "pis": 0},
    })
