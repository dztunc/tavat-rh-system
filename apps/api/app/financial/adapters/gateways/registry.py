"""Registro dos gateways e regras de ambiente (ADR-013).

Para um gateway novo: implemente os contratos de `financial.ports`, acrescente a fábrica em FACTORIES e as
exigências de configuração em config_errors. O billing não muda.

| Ambiente               | Gateway             | Resultado  |
|------------------------|---------------------|------------|
| development            | simulated           | sobe       |
| development / staging  | asaas (sandbox)     | sobe       |
| production             | asaas (production)  | sobe       |
| production             | asaas sem chave     | não sobe   |
| production             | simulated / sandbox | não sobe   |
| qualquer               | desconhecido        | não sobe   |
"""

from collections.abc import Callable

from ....config import Settings, get_settings
from ...errors import UnknownGateway
from ...ports import PaymentGateway
from .asaas import BASE, AsaasGateway
from .fake import FakeGateway

FACTORIES: dict[str, Callable[[], PaymentGateway]] = {"simulated": FakeGateway, "asaas": AsaasGateway}
PROVIDERS = tuple(FACTORIES)
APP_ENVS = ("development", "staging", "production")
_instances: dict[str, PaymentGateway] = {}


def get(name: str) -> PaymentGateway:
    """Instância do gateway (uma por processo). Nome desconhecido é erro: nunca cai num gateway por engano."""
    if name not in FACTORIES:
        raise UnknownGateway(f"Gateway de pagamento desconhecido: {name!r}")
    if name not in _instances:
        _instances[name] = FACTORIES[name]()
    return _instances[name]


def resolve_provider(s: Settings) -> str:
    """Gateway configurado. Só no desenvolvimento, sem BILLING_PROVIDER, a presença da chave escolhe (compatibilidade)."""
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
