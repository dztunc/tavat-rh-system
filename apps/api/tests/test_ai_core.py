"""Núcleo da IA (docs/plano-ia-assistente-geral.md, fase 1): os chats passam pelo executor comum, com cache e
registro de uso. O Claude é trocado por um cliente falso: os testes nunca chamam a API de verdade."""

import uuid
from types import SimpleNamespace

import pytest

from app import ai, db
from app.ai import claude as claude_mod
from app.routers import help as help_router

from .conftest import TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")

ASK = {"messages": [{"role": "assistant", "text": "Olá! Como posso ajudar?"},
                    {"role": "user", "text": "Como está a escala de março?"}]}


def msg(model: str, text: str = "", stop: str = "end_turn", inp: int = 100, out: int = 20, cr: int = 0, cw: int = 0):
    return SimpleNamespace(
        model=model, stop_reason=stop,
        content=[SimpleNamespace(type="text", text=text)] if text else [],
        usage=SimpleNamespace(input_tokens=inp, output_tokens=out, cache_read_input_tokens=cr,
                              cache_creation_input_tokens=cw))


class FakeClaude:
    """Faz o papel do AsyncAnthropic: o tool runner devolve as respostas dadas, uma por rodada."""

    def __init__(self, messages: list, exc: Exception | None = None):
        self.messages, self.exc, self.calls = messages, exc, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(tool_runner=self._runner, create=self._create))

    def _runner(self, **kwargs):
        self.calls.append(kwargs)

        async def rounds():
            for m in self.messages:
                yield m
            if self.exc:
                raise self.exc
        return rounds()

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return self.messages[-1]


@pytest.fixture
def claude(monkeypatch):
    """Liga a IA com um cliente falso. Cada teste usa um nome de modelo próprio para achar as suas linhas de uso."""
    model = f"teste-{uuid.uuid4().hex[:10]}"
    fake = FakeClaude([])
    monkeypatch.setattr(ai, "enabled", lambda: True)
    # Os dois caminhos para o cliente: o executor usa o submódulo; o cadastro chama ai.client() direto.
    monkeypatch.setattr(claude_mod, "client", lambda: fake)
    monkeypatch.setattr(ai, "client", lambda: fake)
    return SimpleNamespace(fake=fake, model=model)


async def usage_rows(model: str) -> list[dict]:
    async with db.system_tx() as conn:
        return [dict(r) for r in await conn.fetch(
            "select * from platform.ai_usage where model = $1 order by id", model)]


async def test_assistente_de_escalas_passa_pelo_executor(client, h, claude):
    claude.fake.messages = [msg(claude.model, stop="tool_use", inp=1200, out=80, cw=900),
                            msg(claude.model, "A escala de março tem 2 déficits.", inp=60, out=40, cr=900)]
    r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)
    assert r.status_code == 200, r.text
    assert r.json()["reply"] == "A escala de março tem 2 déficits."

    call = claude.fake.calls[-1]
    assert call["cache_control"] == {"type": "ephemeral"}              # cache do histórico que cresce
    assert call["fallbacks"] == "default"
    assert call["messages"][0] == {"role": "user", "content": "Como está a escala de março?"}  # saudação saiu
    role, facts, dynamic = call["system"]
    assert "assistente de escalas" in role["text"]
    assert facts["text"].startswith("<fatos_da_plataforma>") and facts["cache_control"] == {"type": "ephemeral"}
    assert dynamic["text"].startswith("Hoje é") and "cache_control" not in dynamic   # a data fica fora do cache

    (row,) = await usage_rows(claude.model)
    assert row["use"] == "assistant" and str(row["tenant_id"]) == TENANT_A and row["user_id"]
    assert row["outcome"] == "ok" and row["iterations"] == 2
    assert (row["input_tokens"], row["output_tokens"]) == (1260, 120)
    assert (row["cache_read_tokens"], row["cache_write_tokens"]) == (900, 900)


async def test_recusa_vira_resposta_padrao(client, h, claude):
    claude.fake.messages = [msg(claude.model, stop="refusal")]
    r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)
    assert r.status_code == 200
    assert r.json()["reply"].startswith("Não consigo ajudar")
    assert [x["outcome"] for x in await usage_rows(claude.model)] == ["refusal"]


async def test_rodadas_acabam_sem_texto(client, h, claude):
    claude.fake.messages = [msg(claude.model, stop="tool_use")]
    r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)
    assert r.json()["reply"] == ai.EMPTY_REPLY
    assert [x["outcome"] for x in await usage_rows(claude.model)] == ["empty"]


async def test_falha_da_api_vira_502_e_fica_registrada(client, h, claude):
    claude.fake.messages = [msg(claude.model, stop="tool_use")]
    claude.fake.exc = RuntimeError("caiu")
    r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)
    assert r.status_code == 502
    assert [x["outcome"] for x in await usage_rows(claude.model)] == ["error"]


async def test_conversa_sem_pergunta_e_recusada(client, h, claude):
    body = {"messages": [{"role": "assistant", "text": "Olá!"}]}
    r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=body)
    assert r.status_code == 422
    assert not claude.fake.calls


async def test_documentacao_guarda_a_doc_no_cache(client, h, claude, monkeypatch):
    async def docs():
        return "# Gerar escala\nTexto da documentação."
    monkeypatch.setattr(help_router, "docs_text", docs)
    claude.fake.messages = [msg(claude.model, "Use a tela de Escalas.")]
    r = await client.post("/help/assistant", headers=h("colab_a"), json={**ASK, "page": "/docs/rh/gerar-escala"})
    assert r.status_code == 200, r.text
    role, facts, documentation, dynamic = claude.fake.calls[-1]["system"]
    assert "cache_control" not in role and "cache_control" not in facts
    assert "<fatos_da_plataforma>" in facts["text"] and documentation["cache_control"] == {"type": "ephemeral"}
    assert "Texto da documentação" in documentation["text"]
    assert "Página aberta: /docs/rh/gerar-escala" in dynamic["text"]
    (row,) = await usage_rows(claude.model)
    assert row["use"] == "docs" and row["tenant_id"] is None


async def test_cadastro_registra_o_uso(client, claude):
    claude.fake.messages = [msg(claude.model, '{"intent": "answer", "value": "Ana Souza", "reply": []}')]
    r = await client.post("/onboarding/turn", json={"flow": "emp", "field": "name", "question": "Qual seu nome?",
                                                     "value": "Sou a Ana Souza, gerente"})
    assert r.json() == {"enabled": True, "intent": "answer", "value": "Ana Souza", "reply": []}
    role, facts = claude.fake.calls[-1]["system"]
    assert "atendente da Tavat" in role["text"] and facts["cache_control"] == {"type": "ephemeral"}
    (row,) = await usage_rows(claude.model)
    assert row["use"] == "onboarding" and row["user_id"] is None and row["outcome"] == "ok"


async def test_uso_agregado_so_para_a_equipe_tavat(client, h, claude):
    claude.fake.messages = [msg(claude.model, "ok", inp=50, cr=150)]
    assert (await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)).status_code == 200
    assert (await client.get("/admin/ai-usage", headers=h("rh_a"))).status_code == 403
    rows = (await client.get("/admin/ai-usage?days=1", headers=h("tavat"))).json()
    mine = next(x for x in rows if x["tenant_id"] == TENANT_A and x["use"] == "assistant")
    assert mine["questions"] >= 1 and mine["tenant_name"]
    assert not {"user_id", "cpf", "full_name"} & set(mine)
