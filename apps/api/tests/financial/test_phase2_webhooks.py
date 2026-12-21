"""Financeiro, Fase 2, etapa 2: webhook grava e responde; o worker processa pela fila recuperável (ADR-008 e ADR-009)."""

import asyncio
import time

import pytest
import pytest_asyncio

from app import db
from app.config import get_settings
from app.routers import billing

from ..conftest import TENANT_B, invoice_by_charge, sub_ref
from .test_phase05 import contract, psid_b, sandbox_b

pytestmark = pytest.mark.asyncio(loop_scope="session")
TOKEN = "token-f2w"


@pytest_asyncio.fixture(loop_scope="session")
async def token():
    s = get_settings()
    s.asaas_webhook_token = TOKEN
    yield
    s.asaas_webhook_token = ""
    async with db.system_tx() as conn:
        await conn.execute("delete from billing.webhook_events where id like 'f2w_%'")


async def post(client, event_id: str, event: str, payment: dict):
    return await client.post("/billing/webhook/asaas", json={"id": event_id, "event": event, "payment": payment},
                             headers={"asaas-access-token": TOKEN})


async def ev(event_id: str) -> dict:
    async with db.system_tx() as conn:
        return dict(await conn.fetchrow("select * from billing.webhook_events where id = $1", event_id))


async def invoice_status(pid: str):
    async with db.system_tx() as conn:
        inv = await invoice_by_charge(conn, pid)
        return inv["status"] if inv else None


def orphan(n: str) -> dict:
    """Cobrança de uma assinatura que não existe aqui: fica esperando."""
    return {"id": f"pay_f2w_{n}_{time.time_ns()}", "subscription": "sub_f2w_inexistente", "value": 250,
            "dueDate": "2026-12-25", "billingType": "PIX", "status": "PENDING"}


async def test_webhook_grava_responde_e_o_worker_aplica(client, h, token, billing_queue_local):
    async with sandbox_b():
        assert (await contract(client, h)).status_code == 200
        pay = {"id": f"pay_f2w_{time.time_ns()}", "subscription": await psid_b(), "value": 250,
               "dueDate": "2026-12-25", "billingType": "PIX", "status": "RECEIVED", "paymentDate": "2026-12-24"}
        r = await post(client, "f2w_1", "PAYMENT_RECEIVED", pay)
        assert r.status_code == 200 and r.json()["result"] == billing.RECEIVED
        assert ("process_billing_webhook", "f2w_1") in billing_queue_local       # enfileirado
        assert await invoice_status(pay["id"]) is None                            # o efeito é do worker
        # Dois workers com o mesmo job (Redis entregou duas vezes): um aplica, o outro não faz nada.
        got = await asyncio.gather(billing.run_event("f2w_1"), billing.run_event("f2w_1"))
        assert sorted(got) == ["agendado", "paid"] or sorted(got) == ["paid", "repetido"]
        assert await invoice_status(pay["id"]) == "paid"
        e = await ev("f2w_1")
        assert e["processed_at"] is not None and e["locked_until"] is None and e["attempts"] == 1
        # Reentrega do Asaas depois de processado: nada novo, nem job.
        billing_queue_local.clear()
        assert (await post(client, "f2w_1", "PAYMENT_RECEIVED", pay)).json()["result"] == "repetido"
        assert billing_queue_local == []
        ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
        assert ov["subscription"]["status"] == "active"


async def test_redis_fora_a_recuperacao_aplica(client, token):
    # O job nunca chegou ao worker: a linha no banco basta.
    pay = orphan("r")
    assert (await post(client, "f2w_2", "PAYMENT_CREATED", pay)).json()["result"] == billing.RECEIVED
    async with db.system_tx() as conn:
        rows = await billing.durable.claim_due(conn, billing.WEBHOOKS, 500)
    assert "f2w_2" not in {r["id"] for r in rows}             # novo demais: o caminho rápido ainda deve pegar
    async with db.system_tx() as conn:
        await conn.execute("""update billing.webhook_events set received_at = now() - interval '1 minute',
                                next_attempt_at = timestamptz '2000-01-01' where id = 'f2w_2'""")
    out = await billing.recover_events()
    assert out.get(billing.WAITING, 0) >= 1                    # processou (e, sem assinatura, ficou esperando)
    assert (await ev("f2w_2"))["attempts"] == 1


async def test_sem_assinatura_tenta_de_novo_com_backoff(client, token):
    pay = orphan("b")
    await post(client, "f2w_3", "PAYMENT_CREATED", pay)
    assert await billing.run_event("f2w_3") == billing.WAITING
    e = await ev("f2w_3")
    assert e["processed_at"] is None and e["dead_at"] is None and e["locked_until"] is None
    assert 29 <= (e["next_attempt_at"] - e["last_attempt_at"]).total_seconds() <= 31
    assert "assinatura" in e["error"]
    assert await billing.run_event("f2w_3") == "agendado"      # antes da hora, ninguém tenta
    # Reentrega do Asaas de um evento pendente volta para a frente da fila.
    assert (await post(client, "f2w_3", "PAYMENT_CREATED", pay)).json()["result"] == billing.RECEIVED
    assert await billing.run_event("f2w_3") == billing.WAITING
    assert (await ev("f2w_3"))["attempts"] == 2


async def test_dead_letter_no_limite_e_reentrega_nao_reabre(client, token, caplog):
    pay = orphan("d")
    await post(client, "f2w_4", "PAYMENT_CREATED", pay)
    async with db.system_tx() as conn:
        await conn.execute("update billing.webhook_events set attempts = $1 where id = 'f2w_4'",
                           billing.WEBHOOKS.max_attempts - 1)
    with caplog.at_level("ERROR", logger="tavat.durable"):
        assert await billing.run_event("f2w_4") == billing.WAITING
    e = await ev("f2w_4")
    assert e["dead_at"] is not None and e["processed_at"] is None and "assinatura" in e["error"]
    assert any("dead-letter" in m for m in caplog.messages)    # alerta
    assert await billing.run_event("f2w_4") == "desistido"
    assert (await post(client, "f2w_4", "PAYMENT_CREATED", pay)).json()["result"] == "repetido"


async def test_evento_velho_expira(client, token):
    pay = orphan("e")
    await post(client, "f2w_5", "PAYMENT_CREATED", pay)
    async with db.system_tx() as conn:
        await conn.execute("update billing.webhook_events set received_at = now() - interval '15 days' where id = 'f2w_5'")
    assert await billing.run_event("f2w_5") == "expirado"
    e = await ev("f2w_5")
    assert e["dead_at"] is not None and "expirado" in e["error"]


async def test_erro_no_processamento_volta_para_a_fila(client, token, monkeypatch):
    pay = orphan("x")
    await post(client, "f2w_6", "PAYMENT_CREATED", pay)

    async def quebra(event_id):
        raise RuntimeError("banco caiu no meio")
    monkeypatch.setattr(billing, "process_event", quebra)
    assert await billing.run_event("f2w_6") == "falhou"
    e = await ev("f2w_6")
    assert e["processed_at"] is None and e["dead_at"] is None and "banco caiu" in e["error"]
    assert e["next_attempt_at"] > e["last_attempt_at"]
