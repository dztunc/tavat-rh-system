"""Assinatura da empresa: contratar um plano, dados de cobrança, faturas e o webhook do Asaas."""

import hmac
import logging
import secrets
from datetime import date, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field

from .. import payments, signups, staff
from ..auth import current_claims
from ..billing import entitlements
from ..config import get_settings
from ..db import system_tx, user_tx

log = logging.getLogger("tavat.billing")
router = APIRouter(tags=["billing"])
BillingType = Literal["BOLETO", "PIX", "CREDIT_CARD", "UNDEFINED"]
BILLING_ROLES = ["tenant_admin", "finance"]


def _f(v):
    return float(v) if v is not None else None


async def _require_billing(conn, tenant_id: UUID) -> None:
    if not await conn.fetchval("select identity.has_role($1, $2)", tenant_id, BILLING_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só o admin ou o financeiro da empresa veem a assinatura")


def monthly_value(plan, seats: int, negotiated: float | None = None) -> float:
    price = negotiated if negotiated is not None else plan["price_per_employee"]
    if price is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Plano sem preço: fale com a Tavat")
    return round(max(float(plan["min_monthly"] or 0), seats * float(price)), 2)


@router.get("/tenants/{tenant_id}/billing")
async def overview(tenant_id: UUID, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        await _require_billing(conn, tenant_id)
        ent = await entitlements(conn, tenant_id)
        sub = await conn.fetchrow(
            """select s.id, s.plan_id, s.status, s.seats, s.price_per_employee, s.ends_at, s.billing_type,
                      s.monthly_value, s.next_due_date, s.past_due_since, s.provider
               from billing.subscriptions s where s.tenant_id = $1 and s.status <> 'cancelled'""", tenant_id)
        customer = await conn.fetchrow(
            "select billing_name, cpf_cnpj, email from billing.customers where tenant_id = $1", tenant_id)
        invoices = await conn.fetch(
            """select id, description, amount, due_date, status, billing_type, invoice_url, bank_slip_url, paid_at,
                      fiscal_invoice_url from billing.invoices where tenant_id = $1 order by due_date desc limit 24""",
            tenant_id)
        plans = await conn.fetch(
            """select id, name, description, price_per_employee, min_monthly, features from billing.plans
               where active and public and kind = 'paid' and not contact_sales order by sort, name""")
        cnpj = await conn.fetchval(
            "select cnpj from organization.companies where tenant_id = $1 order by created_at limit 1", tenant_id)
    grace_left = None
    if sub and sub["status"] == "past_due" and sub["past_due_since"]:
        from datetime import datetime, timezone
        late = max(0, (datetime.now(timezone.utc) - sub["past_due_since"]).days)   # relógios do banco e da API podem diferir
        grace_left = max(0, get_settings().billing_grace_days - late)
    return {
        "entitlements": ent,
        "subscription": sub and {**dict(sub), "price_per_employee": _f(sub["price_per_employee"]),
                                 "monthly_value": _f(sub["monthly_value"])},
        "customer": dict(customer) if customer else {"billing_name": None, "cpf_cnpj": cnpj, "email": None},
        "invoices": [{**dict(i), "amount": _f(i["amount"])} for i in invoices],
        "plans": [{**dict(p), "price_per_employee": _f(p["price_per_employee"]), "min_monthly": _f(p["min_monthly"])}
                  for p in plans],
        "grace_days_left": grace_left,
        "provider": payments.provider(),
    }


class BillingInfo(BaseModel):
    billing_name: str = Field(min_length=3, max_length=120)
    cpf_cnpj: str
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    billing_type: BillingType = "UNDEFINED"       # UNDEFINED = o cliente escolhe boleto, Pix ou cartão na fatura


class SubscribeIn(BillingInfo):
    plan_id: str
    seats: int = Field(ge=1, le=100_000)


def _doc(raw: str) -> str:
    d = signups.digits(raw)
    if len(d) == 14 and signups.cnpj_ok(d):
        return d
    from .. import cpf as cpf_util
    if len(d) == 11 and cpf_util.is_valid(d):
        return d
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CPF ou CNPJ de cobrança inválido")


async def _ensure_customer(conn, tenant_id: UUID, info: BillingInfo) -> str:
    doc = _doc(info.cpf_cnpj)
    cur = await conn.fetchrow("select provider_customer_id from billing.customers where tenant_id = $1", tenant_id)
    if cur:
        await payments.update_customer(cur["provider_customer_id"], name=info.billing_name, cpf_cnpj=doc, email=info.email)
        await conn.execute("""update billing.customers set billing_name = $2, cpf_cnpj = $3, email = $4, updated_at = now()
                              where tenant_id = $1""", tenant_id, info.billing_name, doc, info.email)
        return cur["provider_customer_id"]
    cid = await payments.create_customer(name=info.billing_name, cpf_cnpj=doc, email=info.email, tenant_id=str(tenant_id))
    await conn.execute(
        """insert into billing.customers (tenant_id, provider, provider_customer_id, billing_name, cpf_cnpj, email)
           values ($1, $2, $3, $4, $5, $6)""", tenant_id, payments.provider(), cid, info.billing_name, doc, info.email)
    return cid


async def activate_paid(conn, tenant_id: UUID, plan, seats: int, info: BillingInfo,
                        negotiated: float | None = None) -> dict:
    """Liga a assinatura paga ao Asaas: cria ou atualiza o cliente e a assinatura recorrente mensal."""
    value = monthly_value(plan, seats, negotiated)
    customer_id = await _ensure_customer(conn, tenant_id, info)
    sub = await conn.fetchrow(
        "select id, provider_subscription_id from billing.subscriptions where tenant_id = $1 and status <> 'cancelled' "
        "for update", tenant_id)
    desc = f"Tavat {plan['name']} · {seats} colaboradores"
    first_due = date.today() + timedelta(days=3)
    if sub and sub["provider_subscription_id"]:
        await payments.update_subscription(sub["provider_subscription_id"], value=value, billing_type=info.billing_type,
                                           description=desc)
        psid = sub["provider_subscription_id"]
    else:
        psid = await payments.create_subscription(customer_id=customer_id, value=value, billing_type=info.billing_type,
                                                  next_due=first_due, description=desc, tenant_id=str(tenant_id))
    args = (plan["id"], seats, negotiated, payments.provider(), psid, info.billing_type, value)
    if sub:
        await conn.execute(
            """update billing.subscriptions set plan_id = $2, status = case when status = 'past_due' then status else 'active' end,
                 seats = $3, price_per_employee = $4, ends_at = null, trial_ends_at = null, provider = $5,
                 provider_subscription_id = $6, billing_type = $7, monthly_value = $8,
                 next_due_date = coalesce(next_due_date, $9) where id = $1""", sub["id"], *args, first_due)
        sid = sub["id"]
    else:
        sid = await conn.fetchval(
            """insert into billing.subscriptions (tenant_id, plan_id, status, seats, price_per_employee, provider,
                 provider_subscription_id, billing_type, monthly_value, next_due_date)
               values ($1, $2, 'active', $3, $4, $5, $6, $7, $8, $9) returning id""", tenant_id, *args, first_due)
    await conn.execute("update platform.tenants set sales_stage = 'customer', stage_changed_at = now() "
                       "where id = $1 and sales_stage <> 'customer'", tenant_id)
    if payments.provider() == "simulated" and not await conn.fetchval(
            "select 1 from billing.invoices where subscription_id = $1", sid):
        # Sem Asaas: cria a primeira fatura localmente para a tela e os testes terem o que mostrar.
        await conn.execute(
            """insert into billing.invoices (tenant_id, subscription_id, provider, provider_payment_id, description,
                 amount, due_date, status, billing_type)
               values ($1, $2, 'simulated', $3, $4, $5, $6, 'pending', $7)""",
            tenant_id, sid, f"sim_pay_{secrets.token_hex(6)}", desc, value, first_due, info.billing_type)
    return {"monthly_value": value, "first_due_date": first_due.isoformat(), "provider": payments.provider()}


@router.post("/tenants/{tenant_id}/billing/subscribe")
async def subscribe(tenant_id: UUID, body: SubscribeIn, claims: dict = Depends(current_claims)) -> dict:
    """Contratar (ou trocar de) plano pago pelo app. Planos sob consulta passam pela equipe Tavat."""
    async with user_tx(claims) as conn:
        await _require_billing(conn, tenant_id)
        employees = await conn.fetchval(
            "select count(*) from workforce.employees where tenant_id = $1 and status <> 'terminated'", tenant_id)
    async with system_tx() as conn:
        plan = await conn.fetchrow(
            "select * from billing.plans where id = $1 and active and public and kind = 'paid' and not contact_sales",
            body.plan_id)
        if plan is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Plano indisponível para contratação pelo app")
        if body.seats < employees:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"A empresa já tem {employees} colaboradores ativos: contrate pelo menos esse número")
        out = await activate_paid(conn, tenant_id, plan, body.seats, body)
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'SUBSCRIPTION_CONTRACTED', 'billing.subscriptions', $1, $3)""",
            tenant_id, claims["sub"], {"plan": body.plan_id, "seats": body.seats, "value": out["monthly_value"]})
    return out


@router.put("/tenants/{tenant_id}/billing/info")
async def update_info(tenant_id: UUID, body: BillingInfo, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        await _require_billing(conn, tenant_id)
    async with system_tx() as conn:
        await _ensure_customer(conn, tenant_id, body)
        await conn.execute("update billing.subscriptions set billing_type = $2 where tenant_id = $1 and status <> 'cancelled'",
                           tenant_id, body.billing_type)
    return {"ok": True}


# ---------------------------------------------------------------- webhook do Asaas
async def apply_payment_event(conn, event_id: str, event: str, payment: dict, provider: str = "asaas") -> str:
    """Grava a cobrança e atualiza a assinatura. Idempotente pelo id do evento."""
    if not await conn.fetchval(
            """insert into billing.webhook_events (id, provider, event, payload) values ($1, $2, $3, $4)
               on conflict (id) do nothing returning true""", event_id, provider, event, payment):
        return "repetido"
    sub = await conn.fetchrow(
        "select id, tenant_id from billing.subscriptions where provider_subscription_id = $1 order by created_at desc limit 1",
        payment.get("subscription"))
    tenant_id = sub["tenant_id"] if sub else None
    if tenant_id is None and payment.get("externalReference"):
        try:
            tenant_id = UUID(payment["externalReference"])
        except ValueError:
            tenant_id = None
    if tenant_id is None:
        await conn.execute("update billing.webhook_events set error = 'assinatura não encontrada' where id = $1", event_id)
        return "ignorado"
    st = "cancelled" if event == "PAYMENT_DELETED" else payments.PAYMENT_STATUS.get(payment.get("status", ""), "pending")
    await conn.execute(
        """insert into billing.invoices (tenant_id, subscription_id, provider, provider_payment_id, description, amount,
             net_amount, due_date, status, billing_type, invoice_url, bank_slip_url, paid_at)
           values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12,
                   case when $9 = 'paid' then coalesce($13::date::timestamptz, now()) end)
           on conflict (provider_payment_id) do update set status = excluded.status, amount = excluded.amount,
             net_amount = excluded.net_amount, due_date = excluded.due_date, billing_type = excluded.billing_type,
             invoice_url = coalesce(excluded.invoice_url, billing.invoices.invoice_url),
             bank_slip_url = coalesce(excluded.bank_slip_url, billing.invoices.bank_slip_url),
             paid_at = coalesce(billing.invoices.paid_at, excluded.paid_at), updated_at = now()""",
        tenant_id, sub["id"] if sub else None, provider, payment["id"], payment.get("description"),
        payment.get("value") or 0, payment.get("netValue"), date.fromisoformat(payment["dueDate"]), st,
        payment.get("billingType"), payment.get("invoiceUrl"), payment.get("bankSlipUrl"),
        date.fromisoformat(payment["paymentDate"]) if payment.get("paymentDate") else None)
    if sub:
        if st == "paid":
            # Pago: volta a ficar em dia se não há outra fatura vencida.
            if not await conn.fetchval("select 1 from billing.invoices where subscription_id = $1 and status = 'overdue'",
                                       sub["id"]):
                await conn.execute("update billing.subscriptions set status = 'active', past_due_since = null "
                                   "where id = $1 and status in ('past_due', 'trial', 'active')", sub["id"])
        elif st == "overdue":
            await conn.execute("""update billing.subscriptions set status = 'past_due',
                                    past_due_since = coalesce(past_due_since, now()) where id = $1 and status <> 'cancelled'""",
                               sub["id"])
    await conn.execute("update billing.webhook_events set processed_at = now() where id = $1", event_id)
    return st


@router.post("/billing/webhook/asaas", include_in_schema=False)
async def asaas_webhook(request: Request, asaas_access_token: str | None = Header(None)) -> dict:
    s = get_settings()
    if not s.asaas_webhook_token or not hmac.compare_digest(asaas_access_token or "", s.asaas_webhook_token):
        # Só o tamanho, nunca o valor: ajuda a achar token colado com espaço ou cortado no painel do Asaas.
        log.warning("webhook Asaas recusado: token recebido com %d caracteres, esperado %d; cabeçalhos: %s",
                    len(asaas_access_token or ""), len(s.asaas_webhook_token or ""), sorted(request.headers.keys()))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token do webhook inválido")
    body = await request.json()
    payment = body.get("payment")
    if not payment or not str(body.get("event", "")).startswith("PAYMENT_"):
        return {"ok": True, "ignored": body.get("event")}
    async with system_tx() as conn:
        result = await apply_payment_event(conn, str(body.get("id") or f"{body['event']}:{payment['id']}"),
                                           body["event"], payment)
    return {"ok": True, "result": result}


@router.post("/tenants/{tenant_id}/billing/simulate/{invoice_id}", include_in_schema=False)
async def simulate(tenant_id: UUID, invoice_id: UUID, event: Literal["paid", "overdue"],
                   claims: dict = Depends(current_claims)) -> dict:
    """Só em desenvolvimento e modo simulado: marca uma fatura como paga ou vencida, como faria o webhook."""
    if not get_settings().dev or payments.provider() != "simulated":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Não encontrado")
    async with user_tx(claims) as conn:
        await _require_billing(conn, tenant_id)
    async with system_tx() as conn:
        inv = await conn.fetchrow(
            """select i.*, s.provider_subscription_id from billing.invoices i
               left join billing.subscriptions s on s.id = i.subscription_id where i.tenant_id = $1 and i.id = $2""",
            tenant_id, invoice_id)
        if inv is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Fatura não encontrada")
        payment = {"id": inv["provider_payment_id"], "subscription": inv["provider_subscription_id"],
                   "value": float(inv["amount"]), "dueDate": inv["due_date"].isoformat(),
                   "status": "RECEIVED" if event == "paid" else "OVERDUE", "billingType": inv["billing_type"],
                   "paymentDate": date.today().isoformat() if event == "paid" else None, "description": inv["description"]}
        st = await apply_payment_event(conn, f"sim_evt_{secrets.token_hex(6)}",
                                       "PAYMENT_RECEIVED" if event == "paid" else "PAYMENT_OVERDUE", payment, "simulated")
    return {"status": st}


# ---------------------------------------------------------------- backoffice (financeiro da Tavat)
@router.get("/admin/billing/invoices")
async def admin_invoices(status_: str | None = None, claims: dict = Depends(current_claims)) -> list[dict]:
    async with user_tx(claims) as conn:
        await staff.require(conn, "billing.view")
    async with system_tx() as conn:
        rows = await conn.fetch(
            """select i.id, i.tenant_id, t.name as tenant_name, i.description, i.amount, i.due_date, i.status,
                      i.billing_type, i.invoice_url, i.paid_at, i.provider
               from billing.invoices i join platform.tenants t on t.id = i.tenant_id
               where $1::text is null or i.status = $1 order by i.due_date desc limit 500""", status_)
    return [{**dict(r), "amount": _f(r["amount"])} for r in rows]


class LinkIn(BillingInfo):
    pass


@router.post("/admin/tenants/{tenant_id}/billing/link")
async def admin_link(tenant_id: UUID, body: LinkIn, claims: dict = Depends(current_claims)) -> dict:
    """Financeiro da Tavat liga ao Asaas a assinatura negociada (plano, vidas e preço já gravados no backoffice)."""
    async with user_tx(claims) as conn:
        await staff.require(conn, "subscriptions.edit")
    async with system_tx() as conn:
        sub = await conn.fetchrow(
            """select s.seats, s.price_per_employee, p.* from billing.subscriptions s join billing.plans p on p.id = s.plan_id
               where s.tenant_id = $1 and s.status <> 'cancelled'""", tenant_id)
        if sub is None or sub["kind"] not in ("paid", "enterprise"):
            raise HTTPException(status.HTTP_409_CONFLICT, "Defina antes um plano pago para a empresa")
        if not sub["seats"]:
            raise HTTPException(status.HTTP_409_CONFLICT, "Defina as vidas contratadas antes de cobrar")
        out = await activate_paid(conn, tenant_id, sub, sub["seats"], body, _f(sub["price_per_employee"]))
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'SUBSCRIPTION_LINKED_BY_TAVAT', 'billing.subscriptions', $1, $3)""",
            tenant_id, claims["sub"], out)
    return out
