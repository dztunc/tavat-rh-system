"""DEC-FIN-B (RISK-FIN-R2): o plano atual vale até o pagamento confirmar."""

import time

import pytest

from app import db
from app.config import get_settings

from ..conftest import TENANT_B
from .test_phase05 import INFO, psid_b, sandbox_b, webhook

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def sub_b() -> dict:
    async with db.system_tx() as conn:
        return dict(await conn.fetchrow("""select * from billing.subscriptions
                                           where tenant_id = $1::uuid and status <> 'cancelled'""", TENANT_B))


async def subscribe(client, h, plan: str, seats: int):
    r = await client.post(f"/tenants/{TENANT_B}/billing/subscribe", headers=h("rh_b"),
                          json={"plan_id": plan, "seats": seats, **INFO})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def token():
    s = get_settings()
    s.asaas_webhook_token = "token-f05"
    yield
    s.asaas_webhook_token = ""


async def test_demonstracao_continua_ate_pagar(client, h, token):
    async with sandbox_b() as snap:
        await subscribe(client, h, "starter", 50)
        sub = await sub_b()
        # Nada do plano vigente mudou; a contratação está guardada à parte.
        assert (sub["status"], sub["plan_id"], sub["seats"]) == (snap["status"], snap["plan_id"], snap["seats"])
        assert sub["pending_plan_id"] == "starter" and float(sub["pending_monthly_value"]) == 250.0
        ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
        assert ov["entitlements"]["expired"] is False
        pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": await psid_b(), "value": 250,
               "dueDate": "2026-12-25", "billingType": "PIX", "status": "RECEIVED", "paymentDate": "2026-12-24"}
        assert (await webhook(client, "f05_b1", "PAYMENT_RECEIVED", pay)).json()["result"] == "paid"
        sub = await sub_b()
        assert (sub["status"], sub["plan_id"], sub["seats"], float(sub["monthly_value"])) == ("active", "starter", 50, 250.0)
        assert sub["pending_plan_id"] is None and sub["trial_ends_at"] is None and sub["ends_at"] is None
        async with db.system_tx() as conn:
            assert await conn.fetchval("select sales_stage from platform.tenants where id = $1::uuid", TENANT_B) == "customer"


async def test_upgrade_so_vale_com_a_fatura_do_valor_novo(client, h, token):
    async with sandbox_b():
        await subscribe(client, h, "starter", 10)                          # R$ 199 (mínimo)
        old = {"id": f"pay_f05_{time.time_ns()}", "subscription": await psid_b(), "value": 199,
               "dueDate": "2026-12-25", "billingType": "PIX", "status": "RECEIVED", "paymentDate": "2026-12-24"}
        assert (await webhook(client, "f05_b2", "PAYMENT_RECEIVED", old)).json()["result"] == "paid"
        assert (await sub_b())["plan_id"] == "starter"

        new_value = (await subscribe(client, h, "business", 300))["monthly_value"]   # 300 × 4,50 = 1.350
        assert new_value == 1350.0
        sub = await sub_b()
        assert (sub["status"], sub["plan_id"], sub["seats"]) == ("active", "starter", 10)
        ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
        assert ov["subscription"]["pending_change"]["plan_id"] == "business"

        # Uma fatura antiga (valor do plano velho) paga depois não aplica o upgrade.
        late = old | {"id": old["id"] + "_late", "dueDate": "2027-01-25", "paymentDate": "2027-01-20"}
        assert (await webhook(client, "f05_b3", "PAYMENT_RECEIVED", late)).json()["result"] == "paid"
        sub = await sub_b()
        assert sub["plan_id"] == "starter" and sub["pending_plan_id"] == "business"

        # A fatura com o valor novo paga: aí sim.
        cur = old | {"id": old["id"] + "_new", "value": 1350, "dueDate": "2027-02-25", "paymentDate": "2027-02-20"}
        assert (await webhook(client, "f05_b4", "PAYMENT_RECEIVED", cur)).json()["result"] == "paid"
        sub = await sub_b()
        assert (sub["plan_id"], sub["seats"], float(sub["monthly_value"])) == ("business", 300, 1350.0)
        assert sub["pending_plan_id"] is None


async def test_quem_nunca_teve_plano_fica_sem_acesso_ate_pagar(client, h, token):
    async with sandbox_b() as snap:
        try:
            async with db.system_tx() as conn:
                await conn.execute("delete from billing.subscriptions where tenant_id = $1::uuid", TENANT_B)
            await subscribe(client, h, "starter", 50)
            sub = await sub_b()
            assert sub["status"] == "pending" and sub["plan_id"] == "starter"
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["entitlements"]["expired"] is True
            # Fatura vencida de quem ainda não pagou nada: continua aguardando, não vira "em atraso".
            pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": await psid_b(), "value": 250,
                   "dueDate": "2026-12-25", "billingType": "PIX", "status": "OVERDUE"}
            assert (await webhook(client, "f05_b5", "PAYMENT_OVERDUE", pay)).json()["result"] == "overdue"
            assert (await sub_b())["status"] == "pending"
            r = await webhook(client, "f05_b6", "PAYMENT_RECEIVED", pay | {"status": "RECEIVED", "paymentDate": "2026-12-27"})
            assert r.json()["result"] == "paid"
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["subscription"]["status"] == "active" and ov["entitlements"]["expired"] is False
        finally:
            async with db.system_tx() as conn:          # devolve a linha original (o sandbox restaura o resto)
                await conn.execute("delete from billing.invoices where tenant_id = $1::uuid", TENANT_B)
                await conn.execute("delete from billing.provider_operations where tenant_id = $1::uuid", TENANT_B)
                await conn.execute("delete from billing.subscriptions where tenant_id = $1::uuid", TENANT_B)
                cols = list(snap)
                await conn.execute(
                    f"insert into billing.subscriptions ({', '.join(cols)}) "
                    f"values ({', '.join(f'${i + 1}' for i in range(len(cols)))})", *snap.values())
