"""DEC-FIN-F: upgrade de quem já paga gera uma cobrança avulsa da diferença proporcional; paga, o plano novo vale."""

import time
from datetime import date, timedelta

import pytest

from app import db
from app.config import get_settings
from app.routers.billing import upgrade_difference_cents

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


# ------------------------------------------------------------ cálculo
async def test_diferenca_proporcional_em_centavos():
    # Ciclo 15/12 → 15/01 (31 dias), faltam 10: R$ 100,00 × 10/31 = 32,258 → R$ 32,26.
    assert upgrade_difference_cents(20000, 30000, date(2027, 1, 15), date(2027, 1, 5)) == 3226
    # Vencimento dia 31: o ciclo começa no último dia de fevereiro (28/02 → 31/03, 31 dias).
    assert upgrade_difference_cents(20000, 30000, date(2027, 3, 31), date(2027, 3, 30)) == 323
    assert upgrade_difference_cents(20000, 30000, date(2027, 1, 15), date(2026, 12, 15)) == 10000   # ciclo inteiro
    assert upgrade_difference_cents(20000, 30000, date(2027, 1, 15), date(2027, 1, 15)) == 0        # vence hoje


# ------------------------------------------------------------ fluxo
async def make_active(seats: int = 40, monthly: int = 20000, due_in: int = 15):
    """Empresa B como cliente que já paga o Starter, com vencimento daqui a `due_in` dias."""
    async with db.system_tx() as conn:
        await conn.execute(
            """update billing.subscriptions set status = 'active', plan_id = 'starter', seats = $2, monthly_value_cents = $3,
                 next_due_date = $4::date, trial_ends_at = null, ends_at = null,
                 pending_plan_id = null, pending_seats = null, pending_monthly_value_cents = null
               where tenant_id = $1::uuid and status <> 'cancelled'""", TENANT_B, seats, monthly, date.today() + timedelta(days=due_in))


async def invoices(kind: str | None = None) -> list[dict]:
    async with db.system_tx() as conn:
        return [dict(r) for r in await conn.fetch(
            """select id, kind, status, amount_cents, (select a.external_id from billing.payment_attempts a where a.invoice_id = i.id order by a.created_at limit 1) as charge_id
               from billing.invoices i where tenant_id = $1::uuid and ($2::text is null or kind = $2) order by created_at""", TENANT_B, kind)]


def charge_payment(inv: dict, status: str = "RECEIVED") -> dict:
    return {"id": inv["charge_id"], "value": inv["amount_cents"] / 100, "dueDate": date.today().isoformat(),
            "billingType": "PIX", "status": status, "paymentDate": date.today().isoformat()}


async def test_upgrade_cobra_a_diferenca_e_libera_quando_pagar(client, h, token):
    async with sandbox_b():
        await subscribe(client, h, "starter", 40)                        # cliente e assinatura no gateway
        await make_active()
        out = await subscribe(client, h, "starter", 60)                  # 60 × 5,00 = 300,00 (antes 200,00)
        ch = out["upgrade_charge"]
        expected = upgrade_difference_cents(20000, 30000, date.today() + timedelta(days=15), date.today())
        assert ch and ch["amount"] == expected / 100
        assert ch["due_date"] == (date.today() + timedelta(days=get_settings().billing_charge_due_days)).isoformat()
        sub = await sub_b()
        assert (sub["seats"], sub["pending_seats"], sub["status"]) == (40, 60, "active")   # nada liberado ainda
        up = await invoices("upgrade")
        assert len(up) == 1 and up[0]["status"] == "pending" and str(up[0]["id"]) == ch["invoice_id"]
        assert sub["pending_charge_invoice_id"] == up[0]["id"]
        ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
        assert ov["subscription"]["pending_change"]["charge"]["amount"] == expected / 100
        # A empresa paga a diferença: o plano novo vale na hora, sem esperar a mensalidade.
        assert await webhook(client, "f05_f1", "PAYMENT_RECEIVED", charge_payment(up[0])) == "paid"
        sub = await sub_b()
        assert (sub["seats"], sub["monthly_value_cents"], sub["pending_plan_id"], sub["pending_charge_invoice_id"]) == \
            (60, 30000, None, None)
        assert sub["next_due_date"] == date.today() + timedelta(days=15)              # avulsa não mexe no vencimento


async def test_diferenca_vencida_nao_atrasa_a_assinatura(client, h, token):
    async with sandbox_b():
        await subscribe(client, h, "starter", 40)
        await make_active()
        await subscribe(client, h, "starter", 60)
        up = (await invoices("upgrade"))[0]
        assert await webhook(client, "f05_f2", "PAYMENT_OVERDUE", charge_payment(up, "OVERDUE")) == "overdue"
        sub = await sub_b()
        assert (sub["status"], sub["seats"], sub["pending_seats"], sub["grace_until"]) == ("active", 40, 60, None)


async def test_mudanca_nova_cancela_a_cobranca_anterior(client, h):
    async with sandbox_b():
        await subscribe(client, h, "starter", 40)
        await make_active()
        await subscribe(client, h, "starter", 60)
        first = (await invoices("upgrade"))[0]
        out = await subscribe(client, h, "starter", 80)
        up = {str(i["id"]): i for i in await invoices("upgrade")}
        assert up[str(first["id"])]["status"] == "cancelled"
        assert up[out["upgrade_charge"]["invoice_id"]]["status"] == "pending" and len(up) == 2
        async with db.system_tx() as conn:
            att = await conn.fetchval("select status from billing.payment_attempts where invoice_id = $1", first["id"])
        assert att == "cancelled"


async def test_mensalidade_nova_paga_antes_cancela_a_avulsa(client, h, token):
    async with sandbox_b():
        await subscribe(client, h, "starter", 40)
        await make_active()
        await subscribe(client, h, "starter", 60)
        up = (await invoices("upgrade"))[0]
        pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": await psid_b(), "value": 300,
               "dueDate": (date.today() + timedelta(days=15)).isoformat(), "billingType": "PIX", "status": "RECEIVED",
               "paymentDate": date.today().isoformat()}
        assert await webhook(client, "f05_f3", "PAYMENT_RECEIVED", pay) == "paid"
        sub = await sub_b()
        assert (sub["seats"], sub["pending_charge_invoice_id"]) == (60, None)
        assert next(i for i in await invoices("upgrade") if i["id"] == up["id"])["status"] == "cancelled"
        # Mensalidade paga: o próximo vencimento anda um mês.
        due = date.today() + timedelta(days=15)
        y, m = (due.year, due.month + 1) if due.month < 12 else (due.year + 1, 1)
        assert sub["next_due_date"].replace(day=1) == date(y, m, 1)


@pytest.mark.parametrize("case", ["downgrade", "demonstracao", "valor-pequeno", "vence-hoje"])
async def test_sem_cobranca_avulsa_quando_nao_cabe(client, h, case):
    async with sandbox_b():
        await subscribe(client, h, "starter", 40)
        if case == "downgrade":
            await make_active(seats=60, monthly=30000)
            out = await subscribe(client, h, "starter", 45)
        elif case == "demonstracao":
            out = await subscribe(client, h, "starter", 60)               # ainda em demonstração: nada a diferenciar
        elif case == "valor-pequeno":
            await make_active(due_in=1)                                  # 1 vida a mais por 1 dia: centavos
            out = await subscribe(client, h, "starter", 41)
        else:
            await make_active(due_in=0)
            out = await subscribe(client, h, "starter", 60)
        assert out["upgrade_charge"] is None
        assert await invoices("upgrade") == []
