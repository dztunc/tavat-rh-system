"""Os prompts da IA seguem o posicionamento da Tavat (docs/estudo-escala-e-marketplace.md e
docs/plano-ia-assistente-geral.md, fases 0 e 2): a escala é da equipe própria da empresa e o marketplace é um produto
separado, para trabalhos pontuais. A IA não pode apresentar o marketplace como a forma de completar a escala, nem
usar vocabulário de emprego para o profissional.

"Contratar" fica de fora da lista: o assistente de escalas pode sugerir contratar alguém para a equipe."""

import re

import pytest

from app import ai
from app.ai import knowledge
from app.ai import personas
from app.routers import admin_assistant, help, onboarding

pytestmark = pytest.mark.asyncio(loop_scope="session")

ROLES = {
    "assistant": personas.EMPRESA.role,
    "admin_assistant": admin_assistant.SYSTEM,
    "help": help.SYSTEM,
    "onboarding": onboarding.SYSTEM,
}
TEXTS = {**ROLES, "fatos": knowledge.facts()}

# Frases que tratam o marketplace como extensão da escala.
POSITIONING = re.compile(
    r"cobrir (as |suas )?lacunas|lacunas? (da escala )?vir(a|am)|vagas? avulsas?|\babr(e|ir) vagas?|"
    r"vagas? para as lacunas|diárias faltando|\bfreelas?\b",
    re.IGNORECASE,
)
# Vocabulário de relação de emprego (modelo-intermediacao 4.9), sem "contratar".
EMPLOYMENT = re.compile(r"salári|chefe|supervisor|advertênc|puniç|demiss|\bjornada|funcionári", re.IGNORECASE)

RULES = {"max_jobs_week": 2, "max_jobs_30d": 6, "max_jobs_90d": 18, "max_consecutive_weeks": 3,
         "max_same_slot_streak": 3, "warn_ratio": 0.8, "checkin_radius_m": 200, "checkin_early_min": 15,
         "late_after_min": 15, "no_show_after_min": 60, "free_cancel_hours": 24, "company_late_cancel_pct": 50,
         "late_cancel_hold_days": 7, "no_show_hold_days": 30, "no_show_review_count": 3, "reserve_fee_pct": 20,
         "reserve_release_hours": 12, "reserve_activation_hours": 2, "reserve_response_min": 30,
         "max_reserves_week": 2}


def without_vocabulary_section(text: str) -> str:
    """A seção "Como falar" lista as palavras proibidas de propósito; o resto do texto não pode usá-las."""
    return text.split("## Como falar")[0]


@pytest.mark.parametrize("name", sorted(TEXTS))
async def test_sem_frases_de_posicionamento(name):
    hits = [m.group(0) for m in POSITIONING.finditer(TEXTS[name])]
    assert not hits, f"{name}: o marketplace aparece como extensão da escala: {hits}"


@pytest.mark.parametrize("name", sorted(TEXTS))
async def test_sem_vocabulario_de_emprego(name):
    hits = [m.group(0) for m in EMPLOYMENT.finditer(without_vocabulary_section(TEXTS[name]))]
    assert not hits, f"{name}: vocabulário de emprego: {hits}"


async def test_fatos_dizem_que_os_produtos_sao_independentes():
    f = knowledge.facts()
    assert "dois produtos independentes" in f
    assert "Nunca sugira usar o marketplace no lugar da equipe fixa" in f
    assert "Nunca pressione o profissional a aceitar" in f


@pytest.mark.parametrize("name", sorted(ROLES))
async def test_papel_nao_repete_os_fatos(name):
    """Os fatos ficam num lugar só: o papel de cada assistente não descreve os produtos de novo."""
    assert not re.search(r"marketplace (de|que aproxima)|software de escala", ROLES[name], re.IGNORECASE), name
    assert "fatos da plataforma" in ROLES[name]


async def test_regras_saem_da_configuracao():
    text = knowledge.render_rules(RULES)
    assert "até 2 por semana" in text and "6 em qualquer período de 30 dias" in text
    assert "18 em qualquer período de 90 dias" in text and "3 semanas seguidas" in text
    assert "a partir de 80% de um limite" in text
    assert "até 24 h antes" in text and "deve 50% da diária" in text
    assert "recebe 20% da diária" in text
    assert not EMPLOYMENT.search(text) and not POSITIONING.search(text)
    # Mudou a configuração, mudou o texto: nenhum número fica copiado.
    assert "até 3 por semana" in knowledge.render_rules({**RULES, "max_jobs_week": 3})


async def test_regras_reais_do_banco(client):
    text = await knowledge.marketplace_rules()
    assert text.startswith("Regras atuais do marketplace (configuração do sistema):"), text


async def test_prompt_em_camadas_com_cache_no_ultimo_bloco_fixo(client):
    blocks = await knowledge.system("PAPEL", "DOC", dynamic="Hoje é 2027-01-04.")
    role, facts, doc, today = blocks
    assert role["text"] == "PAPEL" and "cache_control" not in role
    assert facts["text"].startswith("<fatos_da_plataforma>") and "Regras atuais do marketplace" in facts["text"]
    assert doc["cache_control"] == {"type": "ephemeral"}
    assert today["text"] == "Hoje é 2027-01-04." and "cache_control" not in today
    assert (await knowledge.system("PAPEL"))[-1]["cache_control"] == {"type": "ephemeral"}
    assert ai.knowledge is knowledge
