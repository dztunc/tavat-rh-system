"""Os prompts da IA seguem o posicionamento da Tavat (docs/estudo-escala-e-marketplace.md e
docs/plano-ia-assistente-geral.md, fase 0): a escala é da equipe própria da empresa e o marketplace é um produto
separado, para trabalhos pontuais. A IA não pode apresentar o marketplace como a forma de completar a escala, nem
usar vocabulário de emprego para o profissional.

"Contratar" fica de fora da lista: o assistente de escalas pode sugerir contratar alguém para a equipe."""

import re

import pytest

from app.routers import admin_assistant, assistant, help, onboarding

PROMPTS = {
    "assistant": assistant.SYSTEM,
    "admin_assistant": admin_assistant.SYSTEM,
    "help": help.SYSTEM,
    "onboarding": onboarding.SYSTEM,
}

# Frases que tratam o marketplace como extensão da escala.
POSITIONING = re.compile(
    r"cobrir (as |suas )?lacunas|lacunas? (da escala )?vir(a|am)|vagas? avulsas?|\babr(e|ir) vagas?|"
    r"vagas? para as lacunas|diárias faltando",
    re.IGNORECASE,
)
# Vocabulário de relação de emprego (modelo-intermediacao 4.9), sem "contratar".
EMPLOYMENT = re.compile(r"salári|chefe|supervisor|advertênc|puniç|demiss|\bjornada|funcionári", re.IGNORECASE)


@pytest.mark.parametrize("name", sorted(PROMPTS))
def test_prompt_sem_frases_de_posicionamento(name):
    hits = [m.group(0) for m in POSITIONING.finditer(PROMPTS[name])]
    assert not hits, f"{name}: o marketplace aparece como extensão da escala: {hits}"


@pytest.mark.parametrize("name", sorted(PROMPTS))
def test_prompt_sem_vocabulario_de_emprego(name):
    hits = [m.group(0) for m in EMPLOYMENT.finditer(PROMPTS[name])]
    assert not hits, f"{name}: vocabulário de emprego: {hits}"


@pytest.mark.parametrize("name", ["assistant", "admin_assistant", "help", "onboarding"])
def test_prompt_diz_que_os_produtos_sao_separados(name):
    assert re.search(r"produto separado|produtos independentes", PROMPTS[name], re.IGNORECASE), \
        f"{name}: o prompt precisa dizer que escala e marketplace são produtos separados"
