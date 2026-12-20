"""Financeiro, Fase 2, etapa 3: dinheiro em centavos (ADR-005, RISK-FIN-R11, DEC-FIN-A, entrega 1)."""

import time
from decimal import Decimal

import pytest
import pytest_asyncio

from app import db
from app.config import get_settings
from app.financial.money import apply_bps, to_cents, to_reais
from app.routers.billing import monthly_value_cents

from ..conftest import TENANT_B
from .test_dec_fin_b import sub_b, subscribe
from .test_phase05 import psid_b, sandbox_b, webhook

pytestmark = pytest.mark.asyncio(loop_scope="session")


# ------------------------------------------------------------ conversões
@pytest.mark.parametrize("reais, cents", [
    (0.1 + 0.2, 30),            # 0.30000000000000004 em float
    (2.675, 268),               # em float vale 2.67499999...; pelo texto, meio para cima
    ("4.995", 500), (Decimal("1.005"), 101), (249.99, 24999), (0, 0), (1234567.89, 123456789), (None, None),
])
async def test_reais_para_centavos(reais, cents):
    assert to_cents(reais) == cents


async def test_centavos_para_reais_e_percentuais():
    assert to_reais(24999) == 249.99 and to_reais(30) == 0.3 and to_reais(None) is None
    assert apply_bps(1001, 1500) == 150            # 15% de R$ 10,01 = 1,5015 → R$ 1,50
    assert apply_bps(1010, 1500) == 152            # 1,515 → 1,52 (meio para cima)
    with pytest.raises(TypeError):
        to_cents(True)


async def test_mensalidade_sem_erro_de_float():
    plan = {"price_per_employee_cents": 499, "min_monthly_cents": 19900}
    assert monthly_value_cents(plan, 33) == 19900                  # mínimo do plano
    assert monthly_value_cents(plan, 47) == 23453                  # 47 × 4,99 (em float: 234.53000000000003)
    assert monthly_value_cents(plan, 47, negotiated_cents=450) == 21150
    assert isinstance(monthly_value_cents(plan, 47), int)


# ------------------------------------------------------------ banco: reais e centavos sempre iguais (entrega 1)
@pytest_asyncio.fixture(loop_scope="session")
async def plan_tmp(client):
    yield "zz-centavos"
    async with db.system_tx() as conn:
        await conn.execute("delete from billing.plans where id = 'zz-centavos'")


async def test_gatilho_mantem_reais_e_centavos_iguais(client, plan_tmp):
    async with db.system_tx() as conn:
        # Quem ainda grava reais (seed, telas antigas) ganha os centavos.
        await conn.execute("insert into billing.plans (id, name, price_per_employee, min_monthly) values ($1, 'T', 4.99, 199)",
                           plan_tmp)
        row = await conn.fetchrow("select * from billing.plans where id = $1", plan_tmp)
        assert (row["price_per_employee_cents"], row["min_monthly_cents"]) == (499, 19900)
        # Quem grava centavos (o financeiro) mantém os reais para quem ainda lê reais.
        await conn.execute("update billing.plans set price_per_employee_cents = 450 where id = $1", plan_tmp)
        assert await conn.fetchval("select price_per_employee from billing.plans where id = $1", plan_tmp) == Decimal("4.50")
        await conn.execute("update billing.plans set min_monthly = 250.5 where id = $1", plan_tmp)
        assert await conn.fetchval("select min_monthly_cents from billing.plans where id = $1", plan_tmp) == 25050
        # Todas as linhas existentes batem.
        for table, pairs in {"billing.plans": [("price_per_employee", "price_per_employee_cents"),
                                               ("min_monthly", "min_monthly_cents")],
                             "billing.subscriptions": [("monthly_value", "monthly_value_cents"),
                                                       ("price_per_employee", "price_per_employee_cents"),
                                                       ("pending_monthly_value", "pending_monthly_value_cents")],
                             "billing.invoices": [("amount", "amount_cents"), ("net_amount", "net_amount_cents")]}.items():
            for n, c in pairs:
                assert await conn.fetchval(f"select count(*) from {table} where {c} is distinct from round({n} * 100)") == 0


async def test_backoffice_grava_preco_em_centavos(client, h, plan_tmp):
    body = {"id": plan_tmp, "name": "Teste centavos", "kind": "paid", "price_per_employee": 4.99, "min_monthly": 0.1 + 0.2}
    assert (await client.post("/admin/plans", headers=h("tavat"), json=body)).status_code == 201
    async with db.system_tx() as conn:
        row = await conn.fetchrow("select * from billing.plans where id = $1", plan_tmp)
    assert (row["price_per_employee_cents"], row["min_monthly_cents"], row["min_monthly"]) == (499, 30, Decimal("0.30"))


# ------------------------------------------------------------ fluxo: webhook, mudança pendente e JSON da tela
@pytest.fixture
def token():
    s = get_settings()
    s.asaas_webhook_token = "token-f05"
    yield
    s.asaas_webhook_token = ""


async def test_valor_do_gateway_vira_centavos_e_a_tela_continua_em_reais(client, h, token):
    async with sandbox_b():
        out = await subscribe(client, h, "starter", 47)                  # 47 × 5,00 = 235,00
        assert out["monthly_value"] == 235.0                             # JSON igual ao de antes
        pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": await psid_b(), "value": 235, "netValue": 231.47,
               "dueDate": "2026-12-25", "billingType": "PIX", "status": "RECEIVED", "paymentDate": "2026-12-24"}
        assert await webhook(client, "f05_c1", "PAYMENT_RECEIVED", pay) == "paid"
        async with db.system_tx() as conn:
            inv = await conn.fetchrow("select amount_cents, net_amount_cents, amount from billing.invoices "
                                      "where provider_payment_id = $1", pay["id"])
        assert (inv["amount_cents"], inv["net_amount_cents"], inv["amount"]) == (23500, 23147, Decimal("235.00"))
        sub = await sub_b()
        assert (sub["monthly_value_cents"], sub["status"]) == (23500, "active")
        ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
        assert ov["subscription"]["monthly_value"] == 235.0
        assert any(i["amount"] == 235.0 for i in ov["invoices"])
        assert not any(k.endswith("_cents") for k in ov["subscription"])                 # nada novo no JSON
        assert not any(k.endswith("_cents") for p in ov["plans"] for k in p)
        assert all(isinstance(p["price_per_employee"], float) for p in ov["plans"] if p["price_per_employee"] is not None)


async def test_mudanca_pendente_compara_centavos_exatos(client, h, token):
    async with sandbox_b():
        await subscribe(client, h, "starter", 47)
        async with db.system_tx() as conn:                               # cliente que já paga (mudança espera a fatura)
            await conn.execute("""update billing.subscriptions set status = 'active', plan_id = 'starter', seats = 40,
                                    monthly_value_cents = 20000 where tenant_id = $1::uuid and status <> 'cancelled'""",
                               TENANT_B)
        base = {"subscription": await psid_b(), "dueDate": "2026-12-25", "billingType": "PIX", "status": "RECEIVED",
                "paymentDate": "2026-12-24"}
        # Um centavo a menos que o valor novo: não aplica (antes havia tolerância de R$ 0,01 em float).
        assert await webhook(client, "f05_c2", "PAYMENT_RECEIVED",
                             base | {"id": f"pay_f05_{time.time_ns()}", "value": 234.99}) == "paid"
        sub = await sub_b()
        assert (sub["seats"], sub["pending_monthly_value_cents"]) == (40, 23500)
        # O valor exato aplica.
        assert await webhook(client, "f05_c3", "PAYMENT_RECEIVED",
                             base | {"id": f"pay_f05_{time.time_ns()}", "value": 235.0}) == "paid"
        sub = await sub_b()
        assert (sub["seats"], sub["monthly_value_cents"], sub["monthly_value"], sub["pending_monthly_value_cents"]) == \
            (47, 23500, Decimal("235.00"), None)
