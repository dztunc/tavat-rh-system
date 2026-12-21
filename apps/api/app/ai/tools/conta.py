"""Ferramentas de conta: plano e recursos liberados, limite de pessoas, verificação da empresa e os papéis de quem
pergunta. Valem para qualquer pessoa da empresa, como as telas de Plano e Verificação (que mostram o selo a todos)."""

from ...billing import FEATURE_LABEL, entitlements
from ...db import user_tx
from ...routers.verification import company_verification
from . import ToolContext, dumps, tool

LABELS = {"account_overview": "Conferindo o plano e a conta…"}

ROLE_LABEL = {"tenant_admin": "administrador", "hr": "RH", "manager": "gerente", "finance": "financeiro",
              "buyer": "compras", "it": "TI", "viewer": "leitura", "employee": "colaborador"}


def tools(ctx: ToolContext) -> list:
    claims, tenant_id = ctx.claims, ctx.tenant_id

    @tool
    async def account_overview() -> str:
        """Plano da empresa (nome, situação, validade, pessoas cadastradas e limite, recursos liberados), situação
        da verificação da empresa pela Tavat e os papéis de quem pergunta. Quem administra cada coisa vem junto."""
        async with user_tx(claims) as conn:
            ent = await entitlements(conn, tenant_id)
        ver = await company_verification(tenant_id, claims=claims)
        feats = (ent or {}).get("features") or {}
        return dumps({
            "plan": ent and {k: ent.get(k) for k in ("plan_name", "kind", "status", "ends_at", "expired",
                                                     "employees", "max_employees", "contact_sales")},
            "features": {FEATURE_LABEL.get(k, k): bool(v) for k, v in feats.items() if k in FEATURE_LABEL},
            "verification": {"status": ver["status_label"], "decided_at": ver["decided_at"],
                             "decision_note": ver["decision_note"], "missing_documents": len(ver["missing"] or [])},
            "your_roles": [ROLE_LABEL.get(r, r) for r in sorted(ctx.roles)],
            "who_manages": {"plano e faturas": "administrador ou financeiro", "verificação": "administrador",
                            "acessos de pessoas": "administrador, RH ou TI",
                            "ativar o marketplace": "administrador"},
        })

    return [account_overview]
