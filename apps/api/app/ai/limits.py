"""Limites de uso da IA por plano (docs/plano-ia-assistente-geral.md, seção 3.7): perguntas por pessoa por dia e
por empresa por mês, contadas em platform.ai_usage (dia e mês no horário de Brasília). Respostas com erro não
contam. O plano troca o padrão pelas chaves ia_perguntas_dia e ia_perguntas_mes de billing.plans.features;
0 = sem limite. Com a chave da própria empresa (app.ai.keys), o custo é dela: os limites não valem e essas
perguntas não contam."""

from uuid import UUID

from fastapi import HTTPException, status

from ..config import get_settings
from ..db import system_tx


def limits_for(ent: dict | None) -> tuple[int, int]:
    s = get_settings()
    feats = (ent or {}).get("features") or {}
    daily = feats.get("ia_perguntas_dia")
    monthly = feats.get("ia_perguntas_mes")
    return (int(daily) if daily is not None else s.assistant_daily_limit,
            int(monthly) if monthly is not None else s.assistant_monthly_limit)


async def used(tenant_id: UUID, user_id: str, use: str) -> tuple[int, int]:
    """(perguntas da pessoa hoje, perguntas da empresa no mês)."""
    async with system_tx() as conn:
        row = await conn.fetchrow(
            """with b as (select (now() at time zone 'America/Sao_Paulo') as local)
               select count(*) filter (where u.user_id = $2::uuid
                        and u.created_at >= date_trunc('day', b.local) at time zone 'America/Sao_Paulo') as today,
                      count(*) as month
               from platform.ai_usage u, b
               where u.tenant_id = $1 and u.use = $3 and u.outcome <> 'error' and not u.own_key
                 and u.created_at >= date_trunc('month', b.local) at time zone 'America/Sao_Paulo'""",
            tenant_id, user_id, use)
    return row["today"], row["month"]


async def check(tenant_id: UUID, user_id: str, use: str, ent: dict | None) -> None:
    daily, monthly = limits_for(ent)
    if daily <= 0 and monthly <= 0:
        return
    today, month = await used(tenant_id, user_id, use)
    if daily > 0 and today >= daily:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Você chegou ao limite de {daily} perguntas por dia ao assistente. Amanhã ele volta.")
    if monthly > 0 and month >= monthly:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"A empresa chegou ao limite de {monthly} perguntas por mês ao assistente do plano atual. "
                            "O admin da empresa pode falar com a Tavat para ampliar.")
