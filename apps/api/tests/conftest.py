"""Testes de integração contra o Supabase local (`npx supabase start` na raiz).

Usam os usuários do supabase/seed.sql. Rodar a partir de apps/api:
  pytest
"""

import os

import httpx
import pytest
import pytest_asyncio

# Chaves padrão do Supabase local (públicas, iguais em toda instalação).
# A api roda como nos containers: tavat_app, com papel por transação (senha local do supabase/seed.sql).
os.environ.setdefault("DATABASE_URL", "postgresql://tavat_app:tavat_app_local@127.0.0.1:55322/postgres")
# A preparação e a conferência dos testes (`db.system_tx()` dentro dos testes) roda como postgres.
ADMIN_DATABASE_URL = os.environ.get("TEST_ADMIN_DATABASE_URL",
                                    "postgresql://postgres:postgres@127.0.0.1:55322/postgres")
os.environ.setdefault("SUPABASE_URL", "http://127.0.0.1:55321")
os.environ.setdefault(
    "SUPABASE_ANON_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZS1kZW1vIiwicm9sZSI6ImFub24iLCJleHAiOjE5ODM4MTI5OTZ9.CRXP1A7WOeoJeXxjNni43kdQwgnWNReilDMblYTn_I0",
)
os.environ.setdefault(
    "SUPABASE_SERVICE_ROLE_KEY",
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZS1kZW1vIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImV4cCI6MTk4MzgxMjk5Nn0.EGIM96RAZx35lJzdJsyH-qQwv8Hdp7fsn3W0YpN81IU",
)
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
# Testes nunca chamam o Claude de verdade (custa dinheiro); o atendimento cai no roteiro local.
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["APP_ENV"] = "development"
os.environ["RATE_LIMIT"] = "false"
os.environ["STAFF_REQUIRE_2FA"] = "false"   # o teste de 2 etapas liga na hora
os.environ["ASAAS_API_KEY"] = ""            # cobrança sempre simulada nos testes
os.environ["CEP_LOOKUP"] = "simulated"      # busca de CEP sem internet
os.environ["CNPJ_LOOKUP"] = "simulated"      # sem chamar a Receita nos testes
os.environ["VAPID_PRIVATE_KEY"] = ""         # push simulado nos testes
os.environ["VAPID_PUBLIC_KEY"] = ""

from contextlib import asynccontextmanager  # noqa: E402

import asyncpg  # noqa: E402

from app import db  # noqa: E402
from app.main import app  # noqa: E402

# O código da api importa `system_tx` e `billing_tx` direto do app.db e segue com os papéis restritos. Os testes
# chamam `db.system_tx()` para preparar e conferir dados: isso passa a usar o postgres. O original fica em
# APP_SYSTEM_TX, para os testes que conferem o próprio papel (test_db_roles).
APP_SYSTEM_TX = db.system_tx
_admin_pool: asyncpg.Pool | None = None


@asynccontextmanager
async def _admin_tx():
    global _admin_pool
    if _admin_pool is None:
        _admin_pool = await asyncpg.create_pool(ADMIN_DATABASE_URL, min_size=1, max_size=4, init=db._init_conn,
                                                statement_cache_size=0)
    async with _admin_pool.acquire() as conn, conn.transaction():
        yield conn


db.system_tx = _admin_tx

TENANT_A = "10000000-0000-0000-0000-000000000001"
TENANT_B = "20000000-0000-0000-0000-000000000002"
TEAM_A1 = "15000000-0000-0000-0000-000000000001"
USERS = {
    "rh_a": "52601815906",
    "gerente_a": "08301661305",
    "colab_a": "18609139034",
    "rh_b": "99603082430",
    "pro": "54323194897",
    "tavat": "75749118606",
}
PASSWORD = "tavat123"


@pytest_asyncio.fixture(loop_scope="session", scope="session")
async def client():
    await db.open_pool()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c
    await db.close_pool()
    if _admin_pool is not None:
        await _admin_pool.close()


@pytest_asyncio.fixture(loop_scope="session", scope="session")
async def tokens(client):
    out = {}
    for name, cpf in USERS.items():
        r = await client.post("/auth/login", json={"cpf": cpf, "password": PASSWORD})
        assert r.status_code == 200, r.text
        out[name] = r.json()["access_token"]
    return out


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def h(tokens):
    return lambda name: auth(tokens[name])


# Webhook de cobrança assíncrono (Fase 2, ADR-008): nos testes o endpoint não manda o job para o Redis (o worker em
# Docker usa o mesmo Redis e o mesmo banco e disputaria o evento). O teste roda o job ele mesmo, como faria o worker.
@pytest.fixture(autouse=True)
def billing_queue_local(monkeypatch):
    from app.routers import billing
    sent: list[tuple] = []

    async def fake_enqueue(job, *args, defer_s=None):
        sent.append((job, *args))
        return True
    monkeypatch.setattr(billing, "enqueue", fake_enqueue)
    return sent


# ---------------------------------------------------------------- cobrança: estado de uma empresa e ids do gateway
# Os ids do gateway ficam em billing.external_references e billing.payment_attempts (ADR-006).
async def billing_snapshot(conn, tenant: str) -> dict:
    snap = dict(await conn.fetchrow("select * from billing.subscriptions where tenant_id = $1::uuid", tenant))
    snap["_refs"] = [dict(r) for r in await conn.fetch(
        "select * from billing.external_references where tenant_id = $1::uuid", tenant)]
    return snap


async def billing_restore(conn, snap: dict) -> None:
    """Volta a assinatura, os ids do gateway e apaga faturas, cliente e operações criados no teste."""
    tenant = snap["tenant_id"]
    await conn.execute(
        """update billing.subscriptions set plan_id = $2, status = $3, seats = $4, price_per_employee_cents = $5,
             ends_at = $6, trial_ends_at = $7, provider = $8, billing_type = $9, monthly_value_cents = $10,
             next_due_date = $11, past_due_since = $12, grace_until = $13,
             pending_plan_id = null, pending_seats = null, pending_price_per_employee_cents = null,
             pending_monthly_value_cents = null, pending_since = null, pending_charge_invoice_id = null where id = $1""",
        snap["id"], snap["plan_id"], snap["status"], snap["seats"], snap["price_per_employee_cents"], snap["ends_at"],
        snap["trial_ends_at"], snap["provider"], snap["billing_type"], snap["monthly_value_cents"],
        snap["next_due_date"], snap["past_due_since"], snap["grace_until"])
    await conn.execute("delete from billing.invoices where tenant_id = $1", tenant)
    await conn.execute("delete from billing.customers where tenant_id = $1", tenant)
    await conn.execute("delete from billing.provider_operations where tenant_id = $1", tenant)
    await conn.execute("delete from billing.external_references where tenant_id = $1", tenant)
    for r in snap["_refs"]:
        await conn.execute(
            """insert into billing.external_references (id, entity_type, entity_id, tenant_id, provider, environment,
                 external_id, created_at) values ($1, $2, $3, $4, $5, $6, $7, $8)""",
            r["id"], r["entity_type"], r["entity_id"], r["tenant_id"], r["provider"], r["environment"],
            r["external_id"], r["created_at"])


async def sub_ref(conn, tenant: str) -> str | None:
    """Id no gateway da assinatura vigente da empresa (o mais recente)."""
    return await conn.fetchval(
        """select r.external_id from billing.external_references r join billing.subscriptions s on s.id = r.entity_id
           where r.entity_type = 'subscription' and s.tenant_id = $1::uuid and s.status <> 'cancelled'
           order by r.created_at desc, r.id desc limit 1""", tenant)


async def set_sub_ref(conn, tenant: str, external_id: str | None, provider: str = "simulated") -> None:
    """Troca o id no gateway da assinatura vigente (None: assinatura ainda sem id no gateway)."""
    sid = await conn.fetchval("select id from billing.subscriptions where tenant_id = $1::uuid and status <> 'cancelled'",
                              tenant)
    await conn.execute("delete from billing.external_references where entity_type = 'subscription' and entity_id = $1",
                       sid)
    if external_id:
        await conn.execute(
            """insert into billing.external_references (entity_type, entity_id, tenant_id, provider, environment, external_id)
               values ('subscription', $1, $2::uuid, $3, $4, $5)""",
            sid, tenant, provider, "simulated" if provider == "simulated" else "sandbox", external_id)


async def invoice_by_charge(conn, charge_id: str):
    """Fatura de uma cobrança do gateway (pela tentativa)."""
    return await conn.fetchrow(
        """select i.* from billing.payment_attempts a join billing.invoices i on i.id = a.invoice_id
           where a.external_id = $1 order by a.created_at limit 1""", charge_id)


async def post_webhook(client, body: dict, token: str):
    """Manda o webhook e, se ele foi aceito para processar, roda o job do worker. Devolve (resposta, resultado)."""
    from app.routers import billing
    r = await client.post("/billing/webhook/asaas", json=body, headers={"asaas-access-token": token})
    if r.status_code != 200 or r.json().get("result") != billing.RECEIVED:
        return r, (r.json().get("result") if r.status_code == 200 else None)
    return r, await billing.run_event(body["id"])
