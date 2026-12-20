"""Testes de integração contra o Supabase local (`npx supabase start` na raiz).

Usam os usuários do supabase/seed.sql. Rodar a partir de apps/api:
  pytest
"""

import os

import httpx
import pytest
import pytest_asyncio

# Chaves padrão do Supabase local (públicas, iguais em toda instalação).
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:55322/postgres")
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

from app import db  # noqa: E402
from app.main import app  # noqa: E402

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


async def post_webhook(client, body: dict, token: str):
    """Manda o webhook e, se ele foi aceito para processar, roda o job do worker. Devolve (resposta, resultado)."""
    from app.routers import billing
    r = await client.post("/billing/webhook/asaas", json=body, headers={"asaas-access-token": token})
    if r.status_code != 200 or r.json().get("result") != billing.RECEIVED:
        return r, (r.json().get("result") if r.status_code == 200 else None)
    return r, await billing.run_event(body["id"])
