"""Financeiro, Fase 3: estornos, inclusive parciais.

Só a equipe Tavat pede, com valor e motivo. O pedido vai ao gateway e só conta como devolvido quando o gateway
confirma; estorno feito direto no painel do gateway também aparece. A fatura só vira "refunded" com o valor todo.
"""

import time

import httpx
import pytest

from app import db
from app.config import get_settings
from app.financial.adapters.gateways import registry
from app.financial.adapters.gateways.asaas import mapper

from ..conftest import TENANT_B
from .test_dec_fin_b import sub_b, subscribe
from .test_phase05 import psid_b, sandbox_b, webhook
from app.financial.adapters.gateways.asaas import AsaasClient, AsaasGateway

from .test_phase1_gateways import asaas_settings

pytestmark = pytest.mark.asyncio(loop_scope="session")


def mock_asaas(handler) -> AsaasGateway:
    s = asaas_settings(asaas_webhook_token="token-f05")
    return AsaasGateway(settings=lambda: s, client=AsaasClient(lambda: s, transport=httpx.MockTransport(handler)))


@pytest.fixture
def token():
    s = get_settings()
    s.asaas_webhook_token = "token-f05"
    yield
    s.asaas_webhook_token = ""


async def rows(sql: str, *args) -> list[dict]:
    async with db.system_tx() as conn:
        return [dict(r) for r in await conn.fetch(sql, *args)]


async def first_invoice() -> dict:
    sub = await sub_b()
    return (await rows("select * from billing.invoices where subscription_id = $1 order by created_at limit 1",
                       sub["id"]))[0]


async def refund(client, h, invoice_id, amount=None, reason="Cliente cobrado em duplicidade", who="tavat"):
    body = {"reason": reason} | ({"amount": amount} if amount is not None else {})
    return await client.post(f"/admin/billing/invoices/{invoice_id}/refunds", headers=h(who), json=body)


async def invoice_view(client, h, invoice_id) -> dict:
    ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
    return next(i for i in ov["invoices"] if i["id"] == str(invoice_id))


# ------------------------------------------------------------ simulado: confirma na hora, pelo caminho do webhook
async def test_estorno_parcial_e_depois_o_resto(client, h):
    async with sandbox_b():
        await subscribe(client, h, "starter", 47)                       # R$ 235,00
        inv = await first_invoice()
        r = await client.post(f"/tenants/{TENANT_B}/billing/simulate/{inv['id']}?event=paid", headers=h("rh_b"))
        assert r.json()["status"] == "paid", r.text

        r = await refund(client, h, inv["id"], 50)
        assert r.status_code == 200, r.text
        assert (r.json()["status"], r.json()["amount"], r.json()["origin"]) == ("done", 50, "tavat")
        view = await invoice_view(client, h, inv["id"])
        assert (view["status"], view["refunded"]) == ("paid", 50)          # parcial: continua paga

        detail = (await client.get(f"/admin/billing/invoices/{inv['id']}/refunds", headers=h("tavat"))).json()
        assert (detail["paid"], detail["refunded"], detail["available"], detail["blocked"]) == (235, 50, 185, None)
        assert detail["refunds"][0]["reason"] == "Cliente cobrado em duplicidade"

        # Sem valor = o que falta. Agora a fatura está toda devolvida.
        r = await refund(client, h, inv["id"], reason="Cancelamento a pedido do cliente")
        assert (r.json()["status"], r.json()["amount"]) == ("done", 185), r.text
        view = await invoice_view(client, h, inv["id"])
        assert (view["status"], view["refunded"]) == ("refunded", 235)

        moves = await rows("select kind, amount_cents from billing.payments where invoice_id = $1 order by created_at",
                           inv["id"])
        assert moves == [{"kind": "payment", "amount_cents": 23500}, {"kind": "refund", "amount_cents": 5000},
                         {"kind": "refund", "amount_cents": 18500}]
        r = await refund(client, h, inv["id"], 1)
        assert r.status_code == 409 and "já foi estornada" in r.json()["detail"]

        ev = await rows("select new_data from audit.events where action = 'INVOICE_REFUND_REQUESTED' "
                        "and tenant_id = $1::uuid order by created_at desc limit 2", TENANT_B)
        assert {e["new_data"]["amount_cents"] for e in ev} == {5000, 18500}


async def test_estorno_so_da_equipe_e_dentro_do_pago(client, h):
    async with sandbox_b():
        await subscribe(client, h, "starter", 47)
        inv = await first_invoice()
        r = await refund(client, h, inv["id"], 10)
        assert r.status_code == 409 and "paga" in r.json()["detail"]      # ainda não foi paga
        await client.post(f"/tenants/{TENANT_B}/billing/simulate/{inv['id']}?event=paid", headers=h("rh_b"))
        assert (await refund(client, h, inv["id"], 10, who="rh_b")).status_code == 403    # empresa não estorna
        r = await refund(client, h, inv["id"], 235.01)
        assert r.status_code == 422 and "235,00" in r.json()["detail"]
        assert (await refund(client, h, inv["id"], 10, reason="  ab  ")).status_code == 422   # motivo obrigatório
        assert (await refund(client, h, inv["id"], 0)).status_code == 422
        assert await rows("select 1 from billing.refunds where invoice_id = $1", inv["id"]) == []


# ------------------------------------------------------------ Asaas: pedido, confirmação, painel, negativa, recusa
class FakeAsaas:
    """O Asaas do ponto de vista da Tavat: aceita ou recusa o pedido e diz quanto já voltou."""

    def __init__(self):
        self.done: list[float] = []                  # estornos concluídos no Asaas (reais)
        self.reject: str | None = None
        self.requests: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/refund"):
            if self.reject:
                return httpx.Response(400, json={"errors": [{"code": "invalid", "description": self.reject}]})
            import json
            self.requests.append(json.loads(request.content))
            return httpx.Response(200, json={"status": "RECEIVED"})
        if request.method == "GET" and request.url.path.endswith("/refunds"):
            return httpx.Response(200, json={"data": [{"status": "DONE", "value": v} for v in self.done]
                                             + [{"status": "CANCELLED", "value": 999}]})
        return httpx.Response(404, json={"errors": [{"description": "não encontrado"}]})


async def test_estorno_no_asaas_confirmado_pelo_webhook(client, h, token, monkeypatch):
    asaas = FakeAsaas()
    monkeypatch.setitem(registry._instances, "asaas", mock_asaas(asaas))
    async with sandbox_b():
        await subscribe(client, h, "starter", 47)
        pay = {"id": f"pay_f05_r{time.time_ns()}", "subscription": await psid_b(), "value": 235, "netValue": 231.47,
               "dueDate": "2026-12-25", "billingType": "PIX", "status": "RECEIVED", "paymentDate": "2026-12-24"}
        assert await webhook(client, "f05_r1", "PAYMENT_RECEIVED", pay) == "paid"
        inv_id = (await rows("select invoice_id from billing.payment_attempts where external_id = $1", pay["id"]))[0]["invoice_id"]

        # Pedido aceito: fica aguardando o Asaas.
        r = await refund(client, h, inv_id, 50)
        assert (r.status_code, r.json()["status"]) == (200, "pending"), r.text
        assert asaas.requests == [{"value": 50.0, "description": "Cliente cobrado em duplicidade"}]
        assert (await refund(client, h, inv_id, 10)).status_code == 409          # um em andamento por fatura
        assert (await invoice_view(client, h, inv_id))["refunded"] == 0          # ainda não conta

        # Asaas concluiu: o webhook confirma (o total vem da consulta; cancelado não conta). Repetido não duplica.
        asaas.done = [50]
        assert await webhook(client, "f05_r2", "PAYMENT_PARTIALLY_REFUNDED", pay) == "paid"
        assert await webhook(client, "f05_r2", "PAYMENT_PARTIALLY_REFUNDED", pay) == "repetido"
        assert await webhook(client, "f05_r3", "PAYMENT_PARTIALLY_REFUNDED", pay) == "paid"
        refunds = await rows("select status, amount_cents, origin from billing.refunds where invoice_id = $1", inv_id)
        assert refunds == [{"status": "done", "amount_cents": 5000, "origin": "tavat"}]

        # Estorno feito direto no painel do Asaas: entra com origem "gateway".
        asaas.done = [50, 30]
        assert await webhook(client, "f05_r4", "PAYMENT_PARTIALLY_REFUNDED", pay) == "paid"
        assert (await invoice_view(client, h, inv_id))["refunded"] == 80

        # Pedido do resto negado pelo Asaas: fica registrado com o motivo e nada volta.
        r = await refund(client, h, inv_id, reason="Encerramento do contrato")
        assert r.json()["amount"] == 155
        body = {"id": "f05_r5", "event": "PAYMENT_REFUND_DENIED", "payment": pay,
                "additionalInfo": {"denialReason": "Saldo insuficiente"}}
        r5 = await client.post("/billing/webhook/asaas", json=body, headers={"asaas-access-token": "token-f05"})
        assert r5.status_code == 200
        from app.routers import billing
        await billing.run_event("f05_r5")
        refunds = await rows("select status, amount_cents, origin, error from billing.refunds where invoice_id = $1 "
                             "order by requested_at", inv_id)
        assert [(x["status"], x["amount_cents"], x["origin"]) for x in refunds] == [
            ("done", 5000, "tavat"), ("done", 3000, "gateway"), ("denied", 15500, "tavat")]
        assert refunds[2]["error"] == "Saldo insuficiente"

        # Recusa no pedido: falha registrada, nada em andamento, dá para pedir de novo.
        asaas.reject = "Não há saldo disponível para estorno"
        r = await refund(client, h, inv_id, 10)
        assert r.status_code == 502 and "saldo" in r.json()["detail"]
        assert (await rows("select status from billing.refunds where invoice_id = $1 order by requested_at desc limit 1",
                           inv_id))[0]["status"] == "failed"

        # Concluído o resto: fatura estornada (status REFUNDED no Asaas e total igual ao pago).
        asaas.done = [50, 30, 155]
        assert await webhook(client, "f05_r6", "PAYMENT_REFUNDED", pay | {"status": "REFUNDED"}) == "refunded"
        view = await invoice_view(client, h, inv_id)
        assert (view["status"], view["refunded"]) == ("refunded", 235)
        total = await rows("select sum(amount_cents) s from billing.payments where invoice_id = $1 and kind = 'refund'",
                           inv_id)
        assert total[0]["s"] == 23500


async def test_status_refunded_com_estorno_parcial_nao_fecha_a_fatura(client, h, token, monkeypatch):
    """Se o Asaas mandar REFUNDED mas a consulta mostrar só parte devolvida, a fatura continua paga."""
    asaas = FakeAsaas()
    monkeypatch.setitem(registry._instances, "asaas", mock_asaas(asaas))
    async with sandbox_b():
        await subscribe(client, h, "starter", 47)
        pay = {"id": f"pay_f05_p{time.time_ns()}", "subscription": await psid_b(), "value": 235,
               "dueDate": "2026-12-25", "billingType": "PIX", "status": "RECEIVED", "paymentDate": "2026-12-24"}
        assert await webhook(client, "f05_p1", "PAYMENT_RECEIVED", pay) == "paid"
        asaas.done = [20]
        assert await webhook(client, "f05_p2", "PAYMENT_REFUNDED", pay | {"status": "REFUNDED"}) == "paid"


async def test_boleto_vai_pelo_painel():
    assert mapper.refund_blocked("PIX") is None and mapper.refund_blocked("CREDIT_CARD") is None
    assert "painel do Asaas" in mapper.refund_blocked("BOLETO")
    assert mapper.refund_blocked("UNDEFINED")
    assert mapper.refunded_cents([{"status": "DONE", "value": 10.1}, {"status": "PENDING", "value": 5},
                                  {"status": "DONE", "value": 0.2}]) == 1030
    assert mapper.refund_denied("PAYMENT_REFUND_DENIED", {"additionalInfo": {"denialReason": "x"}}) == "x"
    assert mapper.refund_denied("PAYMENT_REFUNDED", {}) is None
