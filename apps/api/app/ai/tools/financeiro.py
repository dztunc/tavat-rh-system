"""Ferramentas do financeiro da empresa: assinatura e faturas. Só para o admin e o financeiro da empresa, as mesmas
pessoas que veem a tela de Assinatura. Sem os dados do pagador (CPF/CNPJ, e-mail). Pagar e trocar de plano
continuam na tela."""

from ...routers.billing import overview
from . import ToolContext, dumps, tool

LABELS = {"billing_overview": "Consultando a assinatura e as faturas…"}

STATUS = {"pending": "a vencer", "overdue": "vencida", "paid": "paga", "refunded": "estornada", "cancelled": "cancelada"}


def tools(ctx: ToolContext) -> list:
    claims, tenant_id = ctx.claims, ctx.tenant_id

    @tool
    async def billing_overview() -> str:
        """Assinatura da empresa (plano, situação, valor mensal, próximo vencimento, carência) e as últimas faturas,
        com o link de pagamento das que estão em aberto. Valores em reais."""
        r = await overview(tenant_id, claims=claims)
        sub = r.get("subscription") or {}
        keep = ("plan_id", "status", "seats", "monthly_value", "price_per_employee", "next_due_date", "ends_at",
                "past_due_since", "billing_type", "pending_change")
        invoices = [{"description": i.get("description"), "amount": i.get("amount"), "due_date": i.get("due_date"),
                     "status": STATUS.get(i.get("status"), i.get("status")), "paid_at": i.get("paid_at"),
                     "pay_url": i.get("invoice_url") if i.get("status") in ("pending", "overdue") else None}
                    for i in r.get("invoices") or []]
        return dumps({"subscription": {k: sub.get(k) for k in keep if k in sub},
                      "grace_days_left": r.get("grace_days_left"), "entitlements": r.get("entitlements"),
                      "invoices": invoices[:12]})

    return [billing_overview]
