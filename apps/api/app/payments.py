"""Adaptador do Asaas (API v3) para as assinaturas.

O gateway é escolhido explicitamente (BILLING_PROVIDER = simulated | asaas) e conferido na inicialização
(check_config): em produção a API não sobe com o modo simulado, com o sandbox, sem a chave ou com um gateway
desconhecido (ADR-013). A falta da chave nunca decide sozinha o gateway fora do ambiente de desenvolvimento.

Erros: GatewayRejected = o Asaas respondeu e recusou (nada foi criado). GatewayUnavailable = sem resposta
conclusiva (timeout, rede, 5xx): o resultado é desconhecido e precisa ser conciliado antes de repetir (ADR-007).
O Asaas não tem cabeçalho de idempotência; a conciliação usa o externalReference (find_*).
Documentação: https://docs.asaas.com
"""

import secrets
from datetime import date

import httpx
from fastapi import HTTPException, status

from .config import Settings, get_settings

BASE = {"production": "https://api.asaas.com/v3", "sandbox": "https://api-sandbox.asaas.com/v3"}
PROVIDERS = ("simulated", "asaas")
APP_ENVS = ("development", "staging", "production")

# Status de cobrança do Asaas -> status da fatura na Tavat.
PAYMENT_STATUS = {
    "PENDING": "pending", "AWAITING_RISK_ANALYSIS": "pending", "OVERDUE": "overdue",
    "RECEIVED": "paid", "CONFIRMED": "paid", "RECEIVED_IN_CASH": "paid",
    "REFUNDED": "refunded", "REFUND_REQUESTED": "paid", "REFUND_IN_PROGRESS": "paid",
    "CHARGEBACK_REQUESTED": "paid", "CHARGEBACK_DISPUTE": "paid", "AWAITING_CHARGEBACK_REVERSAL": "paid",
    "DUNNING_REQUESTED": "overdue", "DUNNING_RECEIVED": "paid",
}


class GatewayRejected(HTTPException):
    """O gateway respondeu e recusou a operação: nada foi criado do lado dele."""

    def __init__(self, detail: str):
        super().__init__(status.HTTP_502_BAD_GATEWAY, detail)


class GatewayUnavailable(HTTPException):
    """Sem resposta conclusiva: a operação pode ter acontecido ou não. Conciliar antes de repetir."""

    def __init__(self, detail: str = "O Asaas não respondeu. Vamos confirmar a operação antes de tentar de novo."):
        super().__init__(status.HTTP_503_SERVICE_UNAVAILABLE, detail)


def resolve_provider(s: Settings) -> str:
    """Gateway em uso. Só no desenvolvimento, sem BILLING_PROVIDER, a presença da chave escolhe (compatibilidade)."""
    if s.billing_provider:
        return s.billing_provider
    if s.app_env == "development":
        return "asaas" if s.asaas_api_key else "simulated"
    return ""


def config_errors(s: Settings) -> list[str]:
    """Combinações proibidas de ambiente e gateway. Lista vazia = pode subir."""
    errs = []
    if s.app_env not in APP_ENVS:
        errs.append(f"APP_ENV inválido: {s.app_env!r} (use {', '.join(APP_ENVS)})")
        return errs
    p = resolve_provider(s)
    if not p:
        errs.append("Defina BILLING_PROVIDER (asaas ou simulated) fora do ambiente de desenvolvimento")
    elif p not in PROVIDERS:
        errs.append(f"BILLING_PROVIDER desconhecido: {p!r} (use {', '.join(PROVIDERS)})")
    elif p == "asaas":
        if s.asaas_env not in BASE:
            errs.append(f"ASAAS_ENV inválido: {s.asaas_env!r} (use sandbox ou production)")
        if not s.asaas_api_key:
            errs.append("BILLING_PROVIDER=asaas exige ASAAS_API_KEY")
        if not s.asaas_webhook_token:
            errs.append("BILLING_PROVIDER=asaas exige ASAAS_WEBHOOK_TOKEN")
    if s.app_env == "production":
        if p == "simulated":
            errs.append("O modo simulado de cobrança não pode rodar em produção")
        if p == "asaas" and s.asaas_env != "production":
            errs.append("Em produção, ASAAS_ENV precisa ser production (o sandbox não cobra de verdade)")
    return errs


def check_config(s: Settings | None = None) -> None:
    """Chamada na inicialização da API e do worker: falha alto em vez de cobrar errado em silêncio."""
    errs = config_errors(s or get_settings())
    if errs:
        raise RuntimeError("Configuração de cobrança inválida: " + "; ".join(errs))


def provider() -> str:
    return "asaas" if resolve_provider(get_settings()) == "asaas" else "simulated"


async def _call(method: str, path: str, json: dict | None = None, params: dict | None = None) -> dict:
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.request(method, f"{BASE[s.asaas_env]}{path}", json=json, params=params,
                                   headers={"access_token": s.asaas_api_key, "User-Agent": "tavat-rh-system"})
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        raise GatewayUnavailable() from exc
    if r.status_code >= 500 or r.status_code == 429:
        raise GatewayUnavailable()
    if r.status_code >= 400:
        try:
            errs = "; ".join(e.get("description", "") for e in r.json().get("errors", []))
        except Exception:   # noqa: BLE001
            errs = r.text[:200]
        raise GatewayRejected(f"Asaas recusou: {errs or r.status_code}")
    return r.json() if r.content else {}


async def _find_one(path: str, external_reference: str) -> dict | None:
    out = await _call("GET", path, params={"externalReference": external_reference, "limit": 10})
    rows = [r for r in out.get("data", []) if not r.get("deleted")]
    return rows[0] if rows else None


async def find_customer(external_reference: str) -> str | None:
    """Conciliação: cliente já criado no Asaas com este externalReference?"""
    if provider() == "simulated":
        return None
    row = await _find_one("/customers", external_reference)
    return row["id"] if row else None


async def find_subscription(external_reference: str) -> str | None:
    """Conciliação: assinatura já criada no Asaas com este externalReference?"""
    if provider() == "simulated":
        return None
    row = await _find_one("/subscriptions", external_reference)
    return row["id"] if row else None


async def get_payment(payment_id: str) -> dict | None:
    """Estado atual de uma cobrança no gateway (usado quando um webhook traz uma transição duvidosa)."""
    if provider() == "simulated" or payment_id.startswith("sim_"):
        return None
    return await _call("GET", f"/payments/{payment_id}")


async def create_customer(*, name: str, cpf_cnpj: str, email: str, external_reference: str) -> str:
    if provider() == "simulated":
        return f"sim_cus_{secrets.token_hex(6)}"
    out = await _call("POST", "/customers", {"name": name, "cpfCnpj": cpf_cnpj, "email": email,
                                             "externalReference": external_reference, "notificationDisabled": False})
    return out["id"]


async def update_customer(customer_id: str, *, name: str, cpf_cnpj: str, email: str) -> None:
    if provider() == "simulated" or customer_id.startswith("sim_"):
        return
    await _call("POST", f"/customers/{customer_id}", {"name": name, "cpfCnpj": cpf_cnpj, "email": email})


async def create_subscription(*, customer_id: str, value: float, billing_type: str, next_due: date,
                              description: str, external_reference: str) -> str:
    if provider() == "simulated":
        return f"sim_sub_{secrets.token_hex(6)}"
    out = await _call("POST", "/subscriptions", {
        "customer": customer_id, "billingType": billing_type, "value": round(value, 2),
        "nextDueDate": next_due.isoformat(), "cycle": "MONTHLY", "description": description,
        "externalReference": external_reference})
    return out["id"]


async def update_subscription(subscription_id: str, *, value: float, billing_type: str, description: str) -> None:
    if provider() == "simulated" or subscription_id.startswith("sim_"):
        return
    await _call("POST", f"/subscriptions/{subscription_id}", {
        "value": round(value, 2), "billingType": billing_type, "description": description,
        "updatePendingPayments": True})


async def cancel_subscription(subscription_id: str) -> None:
    if provider() == "simulated" or subscription_id.startswith("sim_"):
        return
    await _call("DELETE", f"/subscriptions/{subscription_id}")


def invoice_settings_enabled() -> bool:
    return provider() == "asaas" and bool(get_settings().asaas_nfse_service_code)


async def configure_invoice(subscription_id: str) -> None:
    """Nota fiscal de serviço automática a cada pagamento (só se o código de serviço municipal estiver configurado).

    Repetir é seguro: o Asaas substitui a configuração da assinatura."""
    s = get_settings()
    if not invoice_settings_enabled() or subscription_id.startswith("sim_"):
        return
    await _call("POST", f"/subscriptions/{subscription_id}/invoiceSettings", {
        "municipalServiceCode": s.asaas_nfse_service_code,
        "municipalServiceName": s.asaas_nfse_service_name,
        "effectiveDatePeriod": "ON_PAYMENT_CONFIRMATION",
        "receivedOnly": True,
        "observations": "Assinatura do sistema Tavat de escalas.",
        "taxes": {"retainIss": False, "iss": s.asaas_nfse_iss, "cofins": 0, "csll": 0, "inss": 0, "ir": 0, "pis": 0},
    })
