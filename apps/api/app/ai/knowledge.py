"""Conhecimento comum dos assistentes (docs/plano-ia-assistente-geral.md, fase 2).

O prompt de cada assistente é montado em camadas, das mais estáveis para as que mudam a cada pergunta:

1. o papel do assistente (o SYSTEM de cada roteador: quem ele atende e como trabalha);
2. os fatos da plataforma (fatos-da-plataforma.md), iguais para todos;
3. as regras atuais do marketplace, lidas de marketplace.rules: os números nunca ficam copiados em texto;
4. blocos fixos próprios do assistente (a documentação, no caso da IA da documentação);
5. depois da marca de cache: data, quem pergunta e página aberta.
"""

import logging
import time
from functools import lru_cache
from pathlib import Path

import httpx

from ..config import get_settings
from ..db import system_tx
from .claude import system_blocks

log = logging.getLogger("tavat.ai")

FACTS_PATH = Path(__file__).with_name("fatos-da-plataforma.md")
RULES_TTL_S = 600

_rules: dict = {"text": "", "at": 0.0}
_docs: dict = {"text": "", "at": 0.0}


@lru_cache
def facts() -> str:
    return FACTS_PATH.read_text(encoding="utf-8").strip()


def _pct(v) -> str:
    return f"{float(v):g}%"


def render_rules(r: dict) -> str:
    """Regras do marketplace em texto, a partir da linha de marketplace.rules."""
    return "\n".join([
        "Regras atuais do marketplace (configuração do sistema):",
        "- Limite de trabalhos do mesmo profissional com a mesma empresa (todas as unidades): "
        f"até {r['max_jobs_week']} por semana (segunda a domingo), {r['max_jobs_30d']} em qualquer período de 30 dias, "
        f"{r['max_jobs_90d']} em qualquer período de 90 dias, {r['max_consecutive_weeks']} semanas seguidas (depois, "
        f"uma semana de pausa) e {r['max_same_slot_streak']} vezes seguidas no mesmo dia da semana e horário. "
        f"A empresa é avisada a partir de {_pct(float(r['warn_ratio']) * 100)} de um limite; acima dele, os trabalhos "
        "daquela empresa deixam de aparecer para a pessoa até a janela passar.",
        f"- Chegada: confirmada a até {r['checkin_radius_m']} m do local, a partir de {r['checkin_early_min']} min "
        f"antes do início. Mais de {r['late_after_min']} min depois do início conta como atraso. Sem chegada até "
        f"{r['no_show_after_min']} min depois do início, o sistema registra falta.",
        f"- Cancelamento sem custo para os dois lados até {r['free_cancel_hours']} h antes do início. Se a empresa "
        f"cancela depois disso, deve {_pct(r['company_late_cancel_pct'])} da diária ao profissional. Se o "
        f"profissional cancela depois disso, perde a prioridade na primeira onda por {r['late_cancel_hold_days']} dias; "
        f"se falta, por {r['no_show_hold_days']} dias. Com {r['no_show_review_count']} faltas ou mais em 90 dias, a "
        "conta passa por revisão da equipe Tavat. São regras compensatórias e valem para os dois lados.",
        f"- Reserva paga (opcional): o profissional reservado recebe {_pct(r['reserve_fee_pct'])} da diária pela "
        f"disponibilidade, mesmo sem ser chamado (o percentual pode variar por empresa). Ele pode liberar a reserva sem "
        f"custo até {r['reserve_release_hours']} h antes; a empresa aciona até {r['reserve_activation_hours']} h antes "
        f"e ele tem {r['reserve_response_min']} min para responder; se não responder, perde o valor da reserva, sem "
        f"efeito na posição. Até {r['max_reserves_week']} reservas por semana.",
    ])


async def marketplace_rules() -> str:
    """Regras atuais, com cache de 10 minutos. Se o banco falhar, usa a última cópia ou manda consultar a doc."""
    now = time.monotonic()
    if _rules["text"] and now - _rules["at"] < RULES_TTL_S:
        return _rules["text"]
    try:
        async with system_tx() as conn:
            row = await conn.fetchrow("select * from marketplace.rules")
        if row:
            _rules.update(text=render_rules(dict(row)), at=now)
    except Exception:   # noqa: BLE001
        log.warning("Regras do marketplace indisponíveis para a IA", exc_info=True)
    return _rules["text"] or "Regras atuais do marketplace: indisponíveis agora; use a documentação."


async def docs_text() -> str:
    """Documentação em texto puro, servida pelo web. Cache de 10 minutos; se falhar, usa a última cópia."""
    now = time.monotonic()
    if _docs["text"] and now - _docs["at"] < 600:
        return _docs["text"]
    try:
        async with httpx.AsyncClient(timeout=10) as http:
            r = await http.get(get_settings().docs_source_url)
            r.raise_for_status()
            _docs.update(text=r.text, at=now)
    except Exception:   # noqa: BLE001
        log.warning("Documentação indisponível em %s", get_settings().docs_source_url)
    return _docs["text"]


def docs_block(text: str) -> str:
    return f"<documentacao>\n{text or '(documentação indisponível agora)'}\n</documentacao>"


async def system(role: str, *fixed: str, dynamic: str = "") -> list[dict]:
    """Prompt de sistema completo, em camadas, com a marca de cache no último bloco fixo."""
    knowledge = f"<fatos_da_plataforma>\n{facts()}\n\n{await marketplace_rules()}\n</fatos_da_plataforma>"
    return system_blocks(role, knowledge, *fixed, dynamic=dynamic)
