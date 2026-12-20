"""Cliente HTTP da API v3 do Asaas: autenticação, timeout e classificação de erros. Documentação: https://docs.asaas.com

Sem resposta conclusiva (timeout, erro de rede, 5xx, 429) = GatewayUnavailable: a operação pode ter acontecido.
Resposta 4xx = GatewayRejected: o Asaas recusou e nada foi criado. O Asaas não tem cabeçalho de idempotência; a
conciliação usa o externalReference (find_one).
"""

from collections.abc import Callable

import httpx

from .....config import Settings, get_settings
from ....errors import GatewayRejected, GatewayUnavailable

BASE = {"production": "https://api.asaas.com/v3", "sandbox": "https://api-sandbox.asaas.com/v3"}
TIMEOUT = 20


class AsaasClient:
    def __init__(self, settings: Callable[[], Settings] = get_settings, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings           # lido a cada chamada: a configuração pode mudar (testes, recarga)
        self._transport = transport         # injetável nos testes (httpx.MockTransport)

    async def call(self, method: str, path: str, json: dict | None = None, params: dict | None = None) -> dict:
        s = self._settings()
        if not s.asaas_api_key:                # nunca manda pedido sem autenticação (o boot já barra isso fora do dev)
            raise GatewayRejected("Asaas não configurado: falta ASAAS_API_KEY")
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, transport=self._transport) as http:
                r = await http.request(method, f"{BASE[s.asaas_env]}{path}", json=json, params=params,
                                       headers={"access_token": s.asaas_api_key, "User-Agent": "tavat-rh-system"})
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise GatewayUnavailable("O Asaas não respondeu. Vamos confirmar a operação antes de tentar de novo.") from exc
        if r.status_code >= 500 or r.status_code == 429:
            raise GatewayUnavailable("O Asaas está indisponível agora. Vamos confirmar a operação antes de tentar de novo.")
        if r.status_code >= 400:
            try:
                errs = "; ".join(e.get("description", "") for e in r.json().get("errors", []))
            except Exception:   # noqa: BLE001
                errs = r.text[:200]
            raise GatewayRejected(f"Asaas recusou: {errs or r.status_code}")
        return r.json() if r.content else {}

    async def find_one(self, path: str, external_reference: str) -> dict | None:
        out = await self.call("GET", path, params={"externalReference": external_reference, "limit": 10})
        rows = [r for r in out.get("data", []) if not r.get("deleted")]
        return rows[0] if rows else None
