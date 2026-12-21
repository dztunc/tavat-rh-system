"""Núcleo da IA (docs/plano-ia-assistente-geral.md, fases 1 e 3): os chats passam pelo executor comum, com cache,
registro de uso, streaming e conversas guardadas. O Claude é trocado por um cliente falso: os testes nunca chamam a
API de verdade."""

import json
import uuid
from types import SimpleNamespace

import pytest

from app import ai, db
from app.ai import claude as claude_mod
from app.routers import help as help_router

from .conftest import TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")

ASK = {"message": "Como está a escala de março?"}


def msg(model: str, text: str = "", stop: str = "end_turn", inp: int = 100, out: int = 20, cr: int = 0, cw: int = 0):
    content = [SimpleNamespace(type="text", text=text)] if text else []
    if stop == "tool_use":
        content.append(SimpleNamespace(type="tool_use", id=f"tu_{uuid.uuid4().hex[:6]}", name="list_teams", input={}))
    m = SimpleNamespace(
        model=model, stop_reason=stop, content=content,
        usage=SimpleNamespace(input_tokens=inp, output_tokens=out, cache_read_input_tokens=cr,
                              cache_creation_input_tokens=cw))
    m.to_param = lambda: {"role": "assistant", "content": [vars(b).copy() for b in content]}
    return m


class FakeStream:
    """Uma rodada em streaming: o texto aos pedaços, o início de cada chamada de ferramenta e a mensagem final."""

    def __init__(self, message):
        self.message = message

    async def __aiter__(self):
        for b in self.message.content:
            if b.type == "text":
                for i in range(0, len(b.text), 10):
                    yield SimpleNamespace(type="text", text=b.text[i:i + 10])
            else:
                yield SimpleNamespace(type="content_block_start", content_block=b)

    async def get_final_message(self):
        return self.message


class FakeRunner:
    def __init__(self, fake):
        self.fake, self.last = fake, None

    async def __aiter__(self):
        for m in self.fake.messages:
            self.last = m
            yield FakeStream(m)
        if self.fake.exc:
            raise self.fake.exc

    async def generate_tool_call_response(self):
        return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": b.id, "content": "[]"}
                                            for b in self.last.content if b.type == "tool_use"]}


class FakeClaude:
    """Faz o papel do AsyncAnthropic: o tool runner devolve as respostas dadas, uma por rodada, em streaming."""

    def __init__(self, messages: list, exc: Exception | None = None):
        self.messages, self.exc, self.calls = messages, exc, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(tool_runner=self._runner, create=self._create))

    def _runner(self, **kwargs):
        assert kwargs.get("stream") is True
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return FakeRunner(self)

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
    key = ai.Key("sk-ant-teste-plataforma", "plataforma")

    async def resolve(tenant_id=None):
        return key
    monkeypatch.setattr(ai.keys, "resolve", resolve)
    # Os dois caminhos para o cliente: o executor usa o submódulo; o cadastro chama ai.client() direto.
    monkeypatch.setattr(claude_mod, "client", lambda api_key: fake)
    monkeypatch.setattr(ai, "client", lambda api_key: fake)
    # Sem limite de perguntas: a suíte pergunta muitas vezes por dia (os testes de limite ligam o seu).
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "assistant_daily_limit", 0)
    monkeypatch.setattr(get_settings(), "assistant_monthly_limit", 0)

    async def docs():
        return "# Doc de teste"
    monkeypatch.setattr(ai.knowledge, "docs_text", docs)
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
    assert call["messages"] == [{"role": "user", "content": "Como está a escala de março?"}]
    role, facts, note, documentation, dynamic = call["system"]
    assert "assistente da Tavat para a empresa" in role["text"]
    assert facts["text"].startswith("<fatos_da_plataforma>") and "conteudo_de_terceiros" in note["text"]
    assert "Doc de teste" in documentation["text"] and documentation["cache_control"] == {"type": "ephemeral"}
    assert dynamic["text"].startswith("Hoje é") and "cache_control" not in dynamic   # a data fica fora do cache
    assert "Papéis de quem pergunta nesta empresa: hr" in dynamic["text"]
    # RH: escalas, marketplace, ponto, conta e documentação; faturas só para admin e financeiro.
    names = {t.name for t in call["tools"]}
    assert {"list_teams", "list_jobs", "attendance_summary", "account_overview", "listar_endpoints"} <= names
    assert "billing_overview" not in names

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
    for body in ({"message": ""}, {"message": "   "}):
        r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=body)
        assert r.status_code == 422
    assert not claude.fake.calls


async def test_documentacao_guarda_a_doc_no_cache(client, h, claude, monkeypatch):
    async def docs():
        return "# Gerar escala\nTexto da documentação."
    monkeypatch.setattr(ai.knowledge, "docs_text", docs)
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


# --- Fase 3: conversas guardadas e streaming ----------------------------------------------------------------------

def sse(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.strip().split("\n\n"):
        event, data = block.split("\n")
        out.append((event.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


async def test_conversa_fica_guardada_e_continua_com_o_historico(client, h, claude):
    claude.fake.messages = [msg(claude.model, stop="tool_use"), msg(claude.model, "Março tem 2 déficits.")]
    conv = (await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)).json()["conversation_id"]
    assert conv

    claude.fake.messages = [msg(claude.model, "No sábado 13.")]
    r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"),
                          json={"message": "Em que dia?", "conversation_id": conv})
    assert r.status_code == 200, r.text
    assert r.json()["conversation_id"] == conv
    sent = claude.fake.calls[-1]["messages"]
    # O histórico volta inteiro e sem edição: pergunta, chamada de ferramenta, resultado, resposta, pergunta nova.
    assert [m["role"] for m in sent] == ["user", "assistant", "user", "assistant", "user"]
    assert sent[1]["content"][0]["type"] == "tool_use" and sent[2]["content"][0]["type"] == "tool_result"
    assert sent[-1] == {"role": "user", "content": "Em que dia?"}

    page = (await client.get(f"/ai/conversations/{conv}", headers=h("rh_a"))).json()
    assert page["title"] == "Como está a escala de março?"
    assert page["messages"] == [{"role": "user", "text": "Como está a escala de março?"},
                                {"role": "assistant", "text": "Março tem 2 déficits."},
                                {"role": "user", "text": "Em que dia?"},
                                {"role": "assistant", "text": "No sábado 13."}]
    mine = (await client.get(f"/ai/conversations?use=assistant&tenant_id={TENANT_A}", headers=h("rh_a"))).json()
    assert mine[0]["id"] == conv and mine[0]["turns"] == 2


async def test_conversa_e_so_de_quem_perguntou(client, h, claude, monkeypatch):
    async def no_limit(_sub):
        return 0
    monkeypatch.setattr(help_router, "_count_today", no_limit)
    claude.fake.messages = [msg(claude.model, "Resposta.")]
    conv = (await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)).json()["conversation_id"]
    assert (await client.get(f"/ai/conversations/{conv}", headers=h("gerente_a"))).status_code == 404
    assert (await client.delete(f"/ai/conversations/{conv}", headers=h("gerente_a"))).status_code == 404
    r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("gerente_a"),
                          json={"message": "E agora?", "conversation_id": conv})
    assert r.status_code == 404
    others = (await client.get(f"/ai/conversations?use=assistant&tenant_id={TENANT_A}", headers=h("gerente_a"))).json()
    assert conv not in [c["id"] for c in others]
    # Outro assistente também não continua a conversa.
    r = await client.post("/help/assistant", headers=h("rh_a"), json={"message": "Oi", "conversation_id": conv})
    assert r.status_code == 404

    assert (await client.delete(f"/ai/conversations/{conv}", headers=h("rh_a"))).status_code == 204
    assert (await client.get(f"/ai/conversations/{conv}", headers=h("rh_a"))).status_code == 404


async def test_recusa_e_resposta_vazia_nao_entram_no_historico(client, h, claude):
    for stop in ("refusal", "tool_use"):
        claude.fake.messages = [msg(claude.model, stop=stop)]
        r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)
        assert r.json()["conversation_id"] is None


async def test_resposta_em_streaming(client, h, claude):
    claude.fake.messages = [msg(claude.model, stop="tool_use"),
                            msg(claude.model, "A escala de março tem 2 déficits e 3 domingos de folga.")]
    r = await client.post(f"/tenants/{TENANT_A}/assistant", json=ASK,
                          headers={**h("rh_a"), "accept": "text/event-stream"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = sse(r.text)
    kinds = [k for k, _ in events]
    assert kinds[0] == "tool" and kinds[-1] == "done" and kinds.count("text") > 1
    assert events[0][1]["label"] == "Consultando as equipes…"
    assert "".join(d["text"] for k, d in events if k == "text") == events[-1][1]["reply"]
    assert events[-1][1]["conversation_id"]


async def test_falha_no_streaming_vira_evento_de_erro(client, h, claude):
    claude.fake.messages = [msg(claude.model, stop="tool_use")]
    claude.fake.exc = RuntimeError("caiu")
    r = await client.post(f"/tenants/{TENANT_A}/assistant", json=ASK,
                          headers={**h("rh_a"), "accept": "text/event-stream"})
    kind, data = sse(r.text)[-1]
    assert kind == "error" and data["status"] == 502


async def test_limpeza_apaga_conversas_paradas_ha_90_dias(client, h, claude):
    claude.fake.messages = [msg(claude.model, "Resposta.")]
    old = (await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)).json()["conversation_id"]
    new = (await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)).json()["conversation_id"]
    async with db.system_tx() as conn:
        await conn.execute("update platform.ai_conversations set updated_at = now() - interval '91 days' where id = $1",
                           uuid.UUID(old))
        assert await ai.conversations.purge(conn) >= 1
        left = {str(r["id"]) for r in await conn.fetch(
            "select id from platform.ai_conversations where id = any($1::uuid[])", [uuid.UUID(old), uuid.UUID(new)])}
        orphans = await conn.fetchval("select count(*) from platform.ai_messages where conversation_id = $1",
                                      uuid.UUID(old))
    assert left == {new} and orphans == 0
