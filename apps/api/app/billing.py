"""O que o plano de assinatura da empresa permite (limite de pessoas, validade, recursos)."""

from uuid import UUID

from fastapi import HTTPException, status

FEATURE_LABEL = {"planejamento": "planejamento de cenários", "assistente_ia": "assistente de escalas com IA",
                 "escala": "escala automática"}
# O marketplace não é recurso de plano: é ativado à parte (marketplace.activations).


async def entitlements(conn, tenant_id: UUID) -> dict | None:
    row = await conn.fetchrow("select * from billing.entitlements($1)", tenant_id)
    return dict(row) if row else None


async def require_plan(conn, tenant_id: UUID, feature: str | None = None) -> None:
    """Bloqueia quando a demonstração acabou ou o recurso não está no plano. Sem assinatura = sem bloqueio."""
    e = await entitlements(conn, tenant_id)
    if e is None:
        return
    if e["expired"]:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            f"O período do plano {e['plan_name']} terminou. Fale com a Tavat para continuar.")
    feats = e["features"] or {}
    if feature and feats.get(feature) is False:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            f"O plano {e['plan_name']} não inclui {FEATURE_LABEL.get(feature, feature)}.")
