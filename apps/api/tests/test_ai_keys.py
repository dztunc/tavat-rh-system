"""Chave do Claude pela tela: a de cada empresa (admin dela) e a da plataforma (backoffice), cifradas no banco.

A chave nunca é testada na Anthropic de verdade aqui: `keys.check` é trocado. O que já estava no banco local (por
exemplo, a chave que alguém pôs pela tela) é guardado antes e devolvido depois de cada teste.
"""

import uuid

import anthropic
import httpx
import pytest
import pytest_asyncio

from app import ai, db
from app.ai import keys, limits
from app.config import get_settings

from .conftest import PASSWORD, TENANT_A, TENANT_B, auth
from .test_ai_core import claude, msg, usage_rows  # noqa: F401 (fixture)

pytestmark = pytest.mark.asyncio(loop_scope="session")

KEY_A = "sk-ant-api03-empresa-a-" + "x" * 30 + "A1b2"
KEY_TAVAT = "sk-ant-api03-plataforma-" + "y" * 30 + "Zz99"


@pytest_asyncio.fixture(loop_scope="session")
async def saved():
    """Guarda as chaves da empresa A e da plataforma que já existiam e devolve no fim."""
    async with db.system_tx() as conn:
        before = [dict(r) for r in await conn.fetch(
            "select * from platform.ai_keys where tenant_id = $1 or tenant_id is null", uuid.UUID(TENANT_A))]
    yield
    async with db.system_tx() as conn:
        await conn.execute("delete from platform.ai_keys where tenant_id = $1 or tenant_id is null",
                           uuid.UUID(TENANT_A))
        for r in before:
            await conn.execute(
                """insert into platform.ai_keys (id, tenant_id, ciphertext, last4, updated_at, updated_by)
                   values ($1, $2, $3, $4, $5, $6)""", r["id"], r["tenant_id"], r["ciphertext"], r["last4"],
                r["updated_at"], r["updated_by"])


@pytest.fixture
def checked(monkeypatch):
    """A Anthropic aceita qualquer chave; guarda as que foram testadas."""
    seen: list[str] = []

    async def ok(value):
        seen.append(value)
    monkeypatch.setattr(keys, "check", ok)
    return seen


@pytest_asyncio.fixture(loop_scope="session")
async def admin_a(client):
    r = await client.post("/auth/login", json={"cpf": "15881399803", "password": PASSWORD})
    assert r.status_code == 200, r.text
    return auth(r.json()["access_token"])


async def test_chave_da_empresa_so_o_admin_e_cifrada(client, h, admin_a, saved, checked):
    url = f"/tenants/{TENANT_A}/ai/key"
    for who in ("rh_a", "gerente_a", "colab_a", "rh_b"):
        assert (await client.get(url, headers=h(who))).status_code == 403
        assert (await client.put(url, headers=h(who), json={"api_key": KEY_A})).status_code == 403
    assert (await client.put(url, headers=admin_a, json={"api_key": "nao-e-chave"})).status_code == 422

    r = await client.put(url, headers=admin_a, json={"api_key": f"  {KEY_A}  "})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["configured"] and body["readable"] and body["last4"] == "A1b2" and body["in_use"] == "empresa"
    assert KEY_A not in r.text and checked == [KEY_A]          # a chave inteira não volta para a tela

    async with db.system_tx() as conn:
        row = await conn.fetchrow("select * from platform.ai_keys where tenant_id = $1", uuid.UUID(TENANT_A))
        audit = await conn.fetchval(
            "select count(*) from audit.events where tenant_id = $1 and action = 'AI_KEY_SET' and entity_id = $2",
            uuid.UUID(TENANT_A), row["id"])
    assert KEY_A not in row["ciphertext"] and audit == 1

    key = await keys.resolve(uuid.UUID(TENANT_A))
    assert key == ai.Key(KEY_A, "empresa") and key.own
    other = await keys.resolve(uuid.UUID(TENANT_B))
    assert other is None or other.source != "empresa"          # a chave de uma empresa não serve a outra

    r = await client.delete(url, headers=admin_a)
    assert r.status_code == 200 and r.json()["configured"] is False
    assert (await keys.resolve(uuid.UUID(TENANT_A)) or ai.Key("", "env")).source != "empresa"


async def test_chave_da_plataforma_no_backoffice(client, h, saved, checked):
    for who in ("rh_a", "colab_a"):
        assert (await client.get("/admin/ai/key", headers=h(who))).status_code == 403
        assert (await client.put("/admin/ai/key", headers=h(who), json={"api_key": KEY_TAVAT})).status_code == 403
    r = await client.put("/admin/ai/key", headers=h("tavat"), json={"api_key": KEY_TAVAT})
    assert r.status_code == 200, r.text
    assert r.json()["last4"] == "Zz99" and r.json()["in_use"] == "plataforma"

    # Empresa sem chave própria usa a da plataforma; com chave própria, a dela.
    async with db.system_tx() as conn:
        await conn.execute("delete from platform.ai_keys where tenant_id = $1", uuid.UUID(TENANT_A))
    assert await keys.resolve(uuid.UUID(TENANT_A)) == ai.Key(KEY_TAVAT, "plataforma")
    assert (await client.get("/admin/assistant/status", headers=h("tavat"))).json() == {"enabled": True}

    r = await client.delete("/admin/ai/key", headers=h("tavat"))
    assert r.status_code == 200 and r.json()["configured"] is False


async def test_chave_ilegivel_nao_derruba(client, saved):
    """Se o segredo da API mudou, a chave guardada não é lida: a tela avisa e a pergunta cai na próxima chave."""
    async with db.system_tx() as conn:
        await conn.execute("delete from platform.ai_keys where tenant_id = $1", uuid.UUID(TENANT_A))
        await conn.execute("insert into platform.ai_keys (tenant_id, ciphertext, last4) values ($1, 'lixo', 'x1')",
                           uuid.UUID(TENANT_A))
    d = await keys.describe(uuid.UUID(TENANT_A))
    assert d["configured"] and not d["readable"] and d["in_use"] != "empresa"


async def test_sem_segredo_fora_do_desenvolvimento(client, admin_a, saved, checked, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "production")
    monkeypatch.setattr(get_settings(), "ai_keys_secret", "")
    r = await client.put(f"/tenants/{TENANT_A}/ai/key", headers=admin_a, json={"api_key": KEY_A})
    assert r.status_code == 503 and "AI_KEYS_SECRET" in r.json()["detail"]
    assert checked == []


async def test_teste_da_chave_na_anthropic(monkeypatch):
    req = httpx.Request("GET", "https://api.anthropic.com/v1/models/x")

    def failing(exc):
        class Fake:
            def __init__(self, **kw):
                async def retrieve(model):
                    raise exc
                self.models = type("M", (), {"retrieve": staticmethod(retrieve)})()
        return Fake

    cases = [
        (anthropic.AuthenticationError("x", response=httpx.Response(401, request=req), body=None), 400, "recusou"),
        (anthropic.NotFoundError("x", response=httpx.Response(404, request=req), body=None), 400, "acesso ao modelo"),
        (anthropic.APIConnectionError(request=req), 502, "Não deu para testar"),
    ]
    for exc, code, text in cases:
        monkeypatch.setattr(keys.anthropic, "AsyncAnthropic", failing(exc))
        with pytest.raises(Exception) as err:
            await keys.check(KEY_A)
        assert err.value.status_code == code and text in err.value.detail


async def test_chave_propria_sem_limite_e_marcada_no_uso(client, h, claude, monkeypatch):  # noqa: F811
    async def own(tenant_id=None):
        return ai.Key(KEY_A, "empresa")
    monkeypatch.setattr(keys, "resolve", own)

    async def never(*a, **k):
        raise AssertionError("com chave própria o limite do plano não é conferido")
    monkeypatch.setattr(limits, "check", never)

    claude.fake.messages = [msg(claude.model, "Tudo certo com a escala.")]
    r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json={"message": "E a escala?"})
    assert r.status_code == 200, r.text
    rows = await usage_rows(claude.model)
    assert rows and all(x["own_key"] for x in rows)
