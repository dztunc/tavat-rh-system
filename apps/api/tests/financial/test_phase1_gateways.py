"""Financeiro, Fase 1: contratos, adaptadores, registro e roteador de gateways (docs/financial, ADR-002 e ADR-013)."""

import inspect
import json
from contextlib import contextmanager

import httpx
import pytest

from app import db
from app.config import Settings, get_settings
from app.financial import ports
from app.financial.adapters.gateways import registry, router
from app.financial.adapters.gateways.asaas import AsaasClient, AsaasGateway, mapper
from app.financial.adapters.gateways.fake import FakeGateway
from app.financial.errors import GatewayRejected, GatewayUnavailable, UnknownGateway

from ..conftest import TENANT_B, invoice_by_charge, sub_ref
from .test_phase05 import INFO, sandbox_b

pytestmark = pytest.mark.asyncio(loop_scope="session")

PORTS = (ports.CustomerPort, ports.SubscriptionPort, ports.PaymentQueryPort, ports.ChargePort, ports.RefundPort,
         ports.FiscalPort, ports.WebhookPort)


def asaas_settings(**kw) -> Settings:
    return Settings(_env_file=None, **({"asaas_api_key": "chave-teste", "asaas_env": "sandbox"} | kw))


def mock_asaas(handler) -> AsaasGateway:
    s = asaas_settings()
    return AsaasGateway(settings=lambda: s, client=AsaasClient(lambda: s, transport=httpx.MockTransport(handler)))


# ------------------------------------------------------------ contratos
@pytest.mark.parametrize("gw", [FakeGateway(), AsaasGateway()], ids=["fake", "asaas"])
async def test_adaptadores_cumprem_os_contratos(gw):
    assert isinstance(gw, ports.PaymentGateway)
    for port in PORTS:
        for name, fn in vars(port).items():
            if name.startswith("_") or not callable(fn):
                continue
            impl = getattr(gw, name)
            # mesmos parâmetros, na mesma ordem e do mesmo tipo (posicional ou só por nome)
            expected = [(p.name, p.kind) for p in inspect.signature(fn).parameters.values() if p.name != "self"]
            got = [(p.name, p.kind) for p in inspect.signature(impl).parameters.values()]
            assert got == expected, f"{type(gw).__name__}.{name}"
            assert inspect.iscoroutinefunction(fn) == inspect.iscoroutinefunction(impl), f"{type(gw).__name__}.{name}"
    assert gw.name in registry.PROVIDERS and gw.environment


# ------------------------------------------------------------ registro e roteador
@contextmanager
def configured(**kw):
    s = get_settings()
    old = {k: getattr(s, k) for k in kw}
    for k, v in kw.items():
        setattr(s, k, v)
    try:
        yield s
    finally:
        for k, v in old.items():
            setattr(s, k, v)


async def test_registro_e_roteador():
    assert registry.get("simulated") is registry.get("simulated")          # uma instância por processo
    with pytest.raises(UnknownGateway):
        registry.get("pagarme")                                           # nunca cai num gateway por engano
    assert router.current().name == "simulated"                           # testes: sem chave do Asaas
    with configured(billing_provider="asaas"):
        assert router.current().name == "asaas"
        # O que já existe continua no gateway em que nasceu, mesmo com outro configurado.
        assert router.for_record("simulated").name == "simulated"
        assert router.for_record(None).name == "asaas"                    # registro sem provider: o configurado
    with pytest.raises(UnknownGateway):
        router.for_record("gateway-que-saiu")


# ------------------------------------------------------------ Asaas: cliente, tradução e webhook
async def test_cliente_asaas_classifica_erros():
    async def run(response=None, exc=None):
        def handler(req):
            if exc:
                raise exc
            return response
        return await AsaasClient(asaas_settings, transport=httpx.MockTransport(handler)).call("GET", "/x")

    with pytest.raises(GatewayUnavailable):
        await run(exc=httpx.ReadTimeout("lento"))
    with pytest.raises(GatewayUnavailable):
        await run(exc=httpx.ConnectError("fora"))
    with pytest.raises(GatewayUnavailable):
        await run(httpx.Response(503))
    with pytest.raises(GatewayUnavailable):
        await run(httpx.Response(429))
    with pytest.raises(GatewayRejected) as e:
        await run(httpx.Response(400, json={"errors": [{"description": "CPF inválido"}]}))
    assert "CPF inválido" in e.value.detail and e.value.http_status == 502
    assert await run(httpx.Response(200, json={"ok": 1})) == {"ok": 1}

    calls = []
    client = AsaasClient(lambda: asaas_settings(asaas_api_key=""),
                         transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200)))
    with pytest.raises(GatewayRejected):
        await client.call("GET", "/x")
    assert calls == []                                                    # sem chave, nenhum pedido sai


async def test_adaptador_asaas_monta_os_pedidos():
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        if req.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "sub_apagada", "deleted": True}, {"id": "sub_viva"}]})
        return httpx.Response(200, json={"id": "sub_nova"})

    gw = mock_asaas(handler)
    from datetime import date
    sid = await gw.create_subscription(customer_id="cus_1", value_cents=24999, billing_type="PIX", next_due=date(2027, 1, 5),
                                       description="Tavat", external_reference="tavat-sub-1")
    req = seen[-1]
    body = json.loads(req.content)
    assert sid == "sub_nova" and req.url.host == "api-sandbox.asaas.com" and req.headers["access_token"] == "chave-teste"
    assert body == {"customer": "cus_1", "billingType": "PIX", "value": 249.99, "nextDueDate": "2027-01-05",
                    "cycle": "MONTHLY", "description": "Tavat", "externalReference": "tavat-sub-1"}
    assert await gw.find_subscription("tavat-sub-1") == "sub_viva"        # ignora registro apagado
    assert seen[-1].url.params["externalReference"] == "tavat-sub-1"


async def test_traducao_de_status_e_webhook():
    assert mapper.invoice_status("PAYMENT_RECEIVED", {"status": "RECEIVED"}) == "paid"
    assert mapper.invoice_status("PAYMENT_DELETED", {"status": "PENDING"}) == "cancelled"
    assert mapper.invoice_status("PAYMENT_X", {"status": "NOVO_STATUS"}) == "pending"
    assert set(mapper.PAYMENT_STATUS.values()) <= set(ports.INVOICE_STATUSES)

    gw = AsaasGateway(settings=lambda: asaas_settings(asaas_webhook_token="segredo"))
    assert gw.verify_webhook({"asaas-access-token": "segredo"})
    assert not gw.verify_webhook({"asaas-access-token": "outro"}) and not gw.verify_webhook({})
    assert not AsaasGateway(settings=lambda: asaas_settings(asaas_webhook_token="")).verify_webhook(
        {"asaas-access-token": ""})                                       # sem token configurado, nada passa
    assert gw.parse_webhook({"event": "SUBSCRIPTION_CREATED", "subscription": {}}) is None
    ev = gw.parse_webhook({"event": "PAYMENT_RECEIVED", "payment": {"id": "pay_1"}})
    assert ev.event_id == "PAYMENT_RECEIVED:pay_1" and ev.payment == {"id": "pay_1"}
    assert not FakeGateway().verify_webhook({"asaas-access-token": "segredo"})


# ------------------------------------------------------------ troca de gateway sem mudar o domínio
async def test_troca_de_gateway_encerra_a_antiga_e_cria_no_novo(client, h, monkeypatch):
    """Empresa contratada no simulado; o gateway configurado passa a ser o Asaas. A nova contratação encerra a
    assinatura antiga no gateway de origem e cria cliente e assinatura no Asaas. Rotas, tabelas e JSON iguais."""
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.method, req.url.path))
        if req.method == "GET":
            return httpx.Response(200, json={"data": []})
        if req.url.path.endswith("/customers"):
            return httpx.Response(200, json={"id": "cus_asaas_1"})
        if req.url.path.endswith("/subscriptions"):
            return httpx.Response(200, json={"id": "sub_asaas_1"})
        return httpx.Response(200, json={})

    fake = registry.get("simulated")
    async with sandbox_b():
        r = await client.post(f"/tenants/{TENANT_B}/billing/subscribe", headers=h("rh_b"),
                              json={"plan_id": "starter", "seats": 50, **INFO})
        assert r.status_code == 200 and r.json()["provider"] == "simulated"
        async with db.system_tx() as conn:
            old_id = await sub_ref(conn, TENANT_B)
        assert old_id.startswith("sim_")

        monkeypatch.setitem(registry._instances, "asaas", mock_asaas(handler))
        with configured(billing_provider="asaas"):
            r = await client.post(f"/tenants/{TENANT_B}/billing/subscribe", headers=h("rh_b"),
                                  json={"plan_id": "starter", "seats": 60, **INFO})
            assert r.status_code == 200, r.text
            assert r.json()["provider"] == "asaas"
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["provider"] == "asaas"

        assert ("cancel_subscription", {"subscription_id": old_id}) in fake.calls
        assert ("POST", "/v3/customers") in seen and ("POST", "/v3/subscriptions") in seen
        async with db.system_tx() as conn:
            sub = (await conn.fetchval("""select provider from billing.subscriptions
                                          where tenant_id = $1::uuid and status <> 'cancelled'""", TENANT_B),
                   await sub_ref(conn, TENANT_B))
            cus = await conn.fetchrow(
                """select c.provider, r.external_id from billing.customers c join billing.external_references r
                     on r.entity_type = 'customer' and r.entity_id = c.tenant_id and r.provider = c.provider
                   where c.tenant_id = $1::uuid""", TENANT_B)
            ops = {(o["operation"], o["provider"], o["status"]) for o in await conn.fetch(
                "select operation, provider, status from billing.provider_operations where tenant_id = $1::uuid", TENANT_B)}
        assert tuple(sub) == ("asaas", "sub_asaas_1") and tuple(cus) == ("asaas", "cus_asaas_1")
        assert {("cancel_subscription", "simulated", "succeeded"), ("create_customer", "asaas", "succeeded"),
                ("create_subscription", "asaas", "succeeded")} <= ops
