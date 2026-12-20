"""Financeiro, Fase 2, etapa 4 (ADR-006): fatura, tentativa, pagamento e referências externas."""

import time

import asyncpg
import pytest

from app import db
from app.config import get_settings

from ..conftest import TENANT_B
from .test_dec_fin_b import sub_b, subscribe
from .test_phase05 import psid_b, sandbox_b, webhook

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def token():
    s = get_settings()
    s.asaas_webhook_token = "token-f05"
    yield
    s.asaas_webhook_token = ""


async def rows(sql: str, *args) -> list[dict]:
    async with db.system_tx() as conn:
        return [dict(r) for r in await conn.fetch(sql, *args)]


async def test_contratacao_grava_tentativa_e_referencias(client, h):
    async with sandbox_b():
        await subscribe(client, h, "starter", 47)
        sub = await sub_b()
        inv = (await rows("select id, provider_payment_id, amount_cents from billing.invoices where subscription_id = $1",
                          sub["id"]))[0]
        att = await rows("select * from billing.payment_attempts where invoice_id = $1", inv["id"])
        assert len(att) == 1
        assert (att[0]["external_id"], att[0]["status"], att[0]["amount_cents"], att[0]["provider"],
                att[0]["environment"]) == (inv["provider_payment_id"], "pending", 23500, "simulated", "simulated")
        refs = {(r["entity_type"], r["external_id"]) for r in await rows(
            "select entity_type, external_id from billing.external_references where tenant_id = $1::uuid", TENANT_B)}
        cust = (await rows("select provider_customer_id from billing.customers where tenant_id = $1::uuid", TENANT_B))[0]
        assert {("customer", cust["provider_customer_id"]), ("subscription", sub["provider_subscription_id"]),
                ("payment_attempt", inv["provider_payment_id"])} <= refs


async def test_pagamento_e_estorno_viram_movimentacoes_unicas(client, h, token):
    async with sandbox_b():
        await subscribe(client, h, "starter", 47)
        pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": await psid_b(), "value": 235, "netValue": 231.47,
               "dueDate": "2026-12-25", "billingType": "PIX", "status": "RECEIVED", "paymentDate": "2026-12-24",
               "invoiceUrl": "https://sandbox.asaas.com/i/abc"}
        assert await webhook(client, "f05_t1", "PAYMENT_RECEIVED", pay) == "paid"
        # Outro evento do mesmo pagamento (ex.: CONFIRMED e depois RECEIVED): nenhuma movimentação a mais.
        assert await webhook(client, "f05_t2", "PAYMENT_CONFIRMED", pay | {"status": "CONFIRMED"}) == "paid"
        att = (await rows("select * from billing.payment_attempts where external_id = $1", pay["id"]))[0]
        assert (att["status"], att["invoice_url"], att["amount_cents"]) == ("paid", "https://sandbox.asaas.com/i/abc", 23500)
        moves = await rows("select kind, amount_cents, net_amount_cents, source_event_id from billing.payments "
                           "where attempt_id = $1 order by created_at", att["id"])
        assert moves == [{"kind": "payment", "amount_cents": 23500, "net_amount_cents": 23147, "source_event_id": "f05_t1"}]
        # Estorno: uma movimentação de volta, mesmo com o evento repetido.
        assert await webhook(client, "f05_t3", "PAYMENT_REFUNDED", pay | {"status": "REFUNDED"}) == "refunded"
        assert await webhook(client, "f05_t3", "PAYMENT_REFUNDED", pay | {"status": "REFUNDED"}) == "repetido"
        moves = await rows("select kind, amount_cents from billing.payments where attempt_id = $1 order by kind", att["id"])
        assert moves == [{"kind": "payment", "amount_cents": 23500}, {"kind": "refund", "amount_cents": 23500}]
        assert (await rows("select status from billing.payment_attempts where id = $1", att["id"]))[0]["status"] == "refunded"
        # Movimentação não se altera: correção é outro registro.
        async with db.system_tx() as conn:
            with pytest.raises(asyncpg.RaiseError, match="imutável"):
                await conn.execute("update billing.payments set amount_cents = 1 where attempt_id = $1", att["id"])


async def test_webhook_acha_a_assinatura_pela_referencia_externa(client, h, token):
    async with sandbox_b():
        await subscribe(client, h, "starter", 47)
        psid = await psid_b()
        async with db.system_tx() as conn:       # sem a coluna antiga, só a referência externa liga o evento
            await conn.execute("update billing.subscriptions set provider_subscription_id = null "
                               "where tenant_id = $1::uuid and status <> 'cancelled'", TENANT_B)
        pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": psid, "value": 235, "dueDate": "2026-12-25",
               "billingType": "PIX", "status": "RECEIVED", "paymentDate": "2026-12-24"}
        assert await webhook(client, "f05_t4", "PAYMENT_RECEIVED", pay) == "paid"
        sub = await sub_b()
        inv = (await rows("select subscription_id from billing.invoices where provider_payment_id = $1", pay["id"]))[0]
        assert inv["subscription_id"] == sub["id"] and sub["status"] == "active"


async def test_fatura_pode_ter_mais_de_uma_tentativa(client, h):
    # Ex.: cobrança refeita ou troca de gateway. A fatura continua uma só; cada cobrança é uma tentativa.
    async with sandbox_b():
        await subscribe(client, h, "starter", 47)
        sub = await sub_b()
        async with db.system_tx() as conn:
            inv = await conn.fetchrow("select id, tenant_id from billing.invoices where subscription_id = $1", sub["id"])
            await conn.execute(
                """insert into billing.payment_attempts (invoice_id, tenant_id, provider, environment, external_id, status,
                     amount_cents) values ($1, $2, 'asaas', 'sandbox', $3, 'pending', 23500)""",
                inv["id"], inv["tenant_id"], f"pay_f05_{time.time_ns()}")
            n = await conn.fetchval("select count(*) from billing.payment_attempts where invoice_id = $1", inv["id"])
        assert n == 2
        ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
        assert sum(1 for i in ov["invoices"] if i["id"] == str(inv["id"])) == 1    # a tela vê a fatura uma vez
