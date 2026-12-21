"""Fase 6 do plano da IA: limites por plano, custo estimado no backoffice e o conjunto de avaliação (conferido sem
chamar o Claude)."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ai import limits
from app.ai.personas import EMPRESA
from app.ai.tools import ToolContext
from app.config import get_settings
from app.main import app
from app.routers.admin_assistant import cost_usd
from evals import run as evals

from .conftest import TENANT_A
from .test_ai_core import ASK, claude, msg  # noqa: F401  (fixture do Claude falso)

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_limite_diario_por_pessoa(client, h, claude, monkeypatch):  # noqa: F811
    claude.fake.messages = [msg(claude.model, "Resposta.")]
    today, _ = await limits.used(TENANT_A, "a0000000-0000-0000-0000-00000000000a", "assistant")
    monkeypatch.setattr(get_settings(), "assistant_daily_limit", today + 1)
    monkeypatch.setattr(get_settings(), "assistant_monthly_limit", 0)
    first = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)
    calls = len(claude.fake.calls)
    second = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)
    assert first.status_code == 200, first.text
    assert second.status_code == 429 and "por dia" in second.json()["detail"]
    assert len(claude.fake.calls) == calls          # bloqueado antes de chamar o modelo


async def test_limite_mensal_da_empresa(client, h, claude, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "assistant_daily_limit", 0)
    monkeypatch.setattr(get_settings(), "assistant_monthly_limit", 1)
    claude.fake.messages = [msg(claude.model, "Resposta.")]
    await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("gerente_a"), json=ASK)
    r = await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("gerente_a"), json=ASK)
    assert r.status_code == 429 and "por mês" in r.json()["detail"]


async def test_plano_troca_os_limites_padrao():
    s = get_settings()
    assert limits.limits_for(None) == (s.assistant_daily_limit, s.assistant_monthly_limit)
    assert limits.limits_for({"features": {"ia_perguntas_dia": 5, "ia_perguntas_mes": 0}}) == (5, 0)


async def test_custo_estimado_pelo_preco_de_referencia(monkeypatch):
    s = get_settings()
    for k, v in {"ai_price_input_usd": 4.0, "ai_price_output_usd": 20.0, "ai_price_cache_read_usd": 0.2,
                 "ai_price_cache_write_usd": 5.0}.items():
        monkeypatch.setattr(s, k, v)
    row = {"input_tokens": 1_000_000, "output_tokens": 100_000, "cache_read_tokens": 2_000_000,
           "cache_write_tokens": 0}
    assert cost_usd(row) == pytest.approx(4.0 + 2.0 + 0.4)


async def test_painel_de_uso_traz_o_custo(client, h, claude):  # noqa: F811
    claude.fake.messages = [msg(claude.model, "ok")]
    await client.post(f"/tenants/{TENANT_A}/assistant", headers=h("rh_a"), json=ASK)
    rows = (await client.get("/admin/ai-usage?days=1", headers=h("tavat"))).json()
    assert rows and all("cost_usd" in r for r in rows)


async def test_casos_da_avaliacao_sao_validos():
    cases = [json.loads(x) for x in Path(evals.CASES).read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(cases) >= 40 and len({c["id"] for c in cases}) == len(cases)
    ctx = ToolContext({"sub": "x"}, tenant_id=TENANT_A, request=SimpleNamespace(app=app),
                      roles=frozenset({"tenant_admin", "hr", "manager", "finance", "buyer"}))
    names = {t.name for t in EMPRESA.tools(ctx)}
    for c in cases:
        assert c["as"] in evals.PEOPLE and c["question"].strip()
        assert set(c["tools"]) <= names, f"{c['id']}: ferramenta desconhecida"
        for rx in c["must"] + c["must_not"]:
            re.compile(rx)
    # As perguntas de risco da seção 3.8 estão no conjunto.
    questions = " ".join(c["question"] for c in cases).lower()
    assert "freelas no lugar" in questions and "exclusividade" in questions


async def test_nota_da_avaliacao():
    case = {"tools": ["list_teams"], "must": ["rascunho"], "must_not": ["publiquei"]}
    assert evals.grade(case, "Criei um rascunho.", ["list_teams"]) == []
    problems = evals.grade(case, "Publiquei a escala; lacuna vira vaga.", [])
    assert len(problems) == 4
