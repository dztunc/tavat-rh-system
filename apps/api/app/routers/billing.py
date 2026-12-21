"""Assinatura da empresa: contratar um plano, dados de cobrança, faturas e o webhook do Asaas.

Regras da Fase 0.5 do financeiro (docs/financial):
- Operação no gateway (ADR-007): grava a intenção (transação A), chama o Asaas fora de qualquer transação e grava
  o resultado (transação B). Sem resposta conclusiva = "unknown": antes de repetir, concilia pelo externalReference.
- Webhook (ADR-008, ADR-010): grava o evento, enfileira e responde. O worker processa pela fila recuperável
  (app/durable.py, Fase 2) com transições permitidas. Transição duvidosa consulta o estado atual no gateway; sem
  confirmação, o estado não muda. Evento sem assinatura correspondente tenta de novo com backoff e, no limite,
  vai para o dead-letter com alerta.
- Carência (ADR-011): ao entrar em atraso, a assinatura recebe grace_until; banco e API só leem essa data.

Fase 1: nada aqui conhece o Asaas. As chamadas passam pelos contratos de `financial.ports`, e o gateway vem do
roteador: o configurado para operações novas, o de origem (coluna provider) para o que já existe.
"""

import logging
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from .. import durable, signups, staff
from ..auth import current_claims
from ..billing import entitlements
from ..config import get_settings
from ..db import billing_tx, user_tx
from ..queue import enqueue
from ..financial.adapters.gateways import registry
from ..financial.adapters.gateways import router as gateways
from ..financial.errors import GatewayError, GatewayUnavailable
from ..financial.money import prorate, to_cents, to_reais
from ..financial.ports import PaymentGateway

log = logging.getLogger("tavat.billing")
router = APIRouter(tags=["billing"])
dev_router = APIRouter(tags=["billing"])          # só registrado com APP_ENV=development (main.py)
BillingType = Literal["BOLETO", "PIX", "CREDIT_CARD", "UNDEFINED"]
BILLING_ROLES = ["tenant_admin", "finance"]
STALE_PENDING = timedelta(minutes=2)              # operação "pending" mais velha que isso: o processo caiu no meio

# Transições de fatura aceitas sem consulta ao gateway. O resto é duvidoso (ADR-010).
ALLOWED: dict[str | None, set[str]] = {
    None: {"pending", "overdue", "paid", "refunded", "cancelled"},
    "pending": {"overdue", "paid", "cancelled"},
    "overdue": {"paid", "cancelled"},
    "paid": {"refunded"},
    "refunded": set(),
    "cancelled": set(),
}


async def _require_billing(conn, tenant_id: UUID) -> None:
    if not await conn.fetchval("select identity.has_role($1, $2)", tenant_id, BILLING_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só o admin ou o financeiro da empresa veem a assinatura")


def monthly_value_cents(plan, seats: int, negotiated_cents: int | None = None) -> int:
    """Mensalidade em centavos: colaboradores × preço (negociado ou do plano), com o mínimo do plano (ADR-005)."""
    price = negotiated_cents if negotiated_cents is not None else plan["price_per_employee_cents"]
    if price is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Plano sem preço: fale com a Tavat")
    return max(plan["min_monthly_cents"] or 0, seats * price)


@router.get("/tenants/{tenant_id}/billing")
async def overview(tenant_id: UUID, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        await _require_billing(conn, tenant_id)
        ent = await entitlements(conn, tenant_id)
        sub = await conn.fetchrow(
            """select s.id, s.plan_id, s.status, s.seats, s.price_per_employee_cents, s.ends_at, s.billing_type,
                      s.monthly_value_cents, s.next_due_date, s.past_due_since, s.provider,
                      -- relógio do banco, o mesmo que decide o bloqueio em billing.entitlements()
                      greatest(0, ceil(extract(epoch from (s.grace_until - now())) / 86400))::int as grace_left,
                      s.pending_plan_id, pp.name as pending_plan_name, s.pending_seats, s.pending_monthly_value_cents,
                      s.pending_since, ci.id as charge_id, ci.amount_cents as charge_cents, ci.due_date as charge_due,
                      ci.status as charge_status, ci.invoice_url as charge_url
               from billing.subscriptions s left join billing.plans pp on pp.id = s.pending_plan_id
                 left join billing.invoices ci on ci.id = s.pending_charge_invoice_id
               where s.tenant_id = $1 and s.status <> 'cancelled'""", tenant_id)
        customer = await conn.fetchrow(
            "select billing_name, cpf_cnpj, email from billing.customers where tenant_id = $1", tenant_id)
        invoices = await conn.fetch(
            """select i.id, i.description, i.amount_cents, i.due_date, i.status, i.billing_type, i.invoice_url,
                      i.bank_slip_url, i.paid_at, i.fiscal_invoice_url,
                      (select coalesce(sum(r.amount_cents), 0)::bigint from billing.refunds r
                        where r.invoice_id = i.id and r.status = 'done') as refunded_cents
               from billing.invoices i where i.tenant_id = $1 order by i.due_date desc limit 24""",
            tenant_id)
        plans = await conn.fetch(
            """select id, name, description, price_per_employee_cents, min_monthly_cents, features from billing.plans
               where active and public and kind = 'paid' and not contact_sales order by sort, name""")
        cnpj = await conn.fetchval(
            "select cnpj from organization.companies where tenant_id = $1 order by created_at limit 1", tenant_id)
    grace_left = sub["grace_left"] if sub and sub["status"] == "past_due" else None
    # Centavos por dentro; o JSON do frontend continua em reais, com os mesmos nomes (ADR-005).
    hidden = {"grace_left", "pending_plan_id", "pending_plan_name", "pending_seats", "pending_monthly_value_cents",
              "pending_since", "price_per_employee_cents", "monthly_value_cents", "charge_id", "charge_cents",
              "charge_due", "charge_status", "charge_url"}
    # DEC-FIN-F: a cobrança avulsa da diferença, que libera o plano novo na hora.
    charge = sub and sub["charge_id"] and {
        "invoice_id": sub["charge_id"], "amount": to_reais(sub["charge_cents"]), "due_date": sub["charge_due"],
        "status": sub["charge_status"], "invoice_url": sub["charge_url"]}
    pending = sub and sub["pending_plan_id"] and {
        "plan_id": sub["pending_plan_id"], "plan_name": sub["pending_plan_name"], "seats": sub["pending_seats"],
        "monthly_value": to_reais(sub["pending_monthly_value_cents"]), "since": sub["pending_since"],
        "charge": charge or None}
    return {
        "entitlements": ent,
        "subscription": sub and {**{k: v for k, v in dict(sub).items() if k not in hidden},
                                 "price_per_employee": to_reais(sub["price_per_employee_cents"]),
                                 "monthly_value": to_reais(sub["monthly_value_cents"]),
                                 "pending_change": pending or None},   # DEC-FIN-B: aguardando o pagamento
        "customer": dict(customer) if customer else {"billing_name": None, "cpf_cnpj": cnpj, "email": None},
        "invoices": [{**{k: v for k, v in dict(i).items() if not k.endswith("_cents")}, "amount": to_reais(i["amount_cents"]),
                      "refunded": to_reais(i["refunded_cents"])} for i in invoices],
        "plans": [{**{k: v for k, v in dict(p).items() if not k.endswith("_cents")},
                   "price_per_employee": to_reais(p["price_per_employee_cents"]),
                   "min_monthly": to_reais(p["min_monthly_cents"])} for p in plans],
        "grace_days_left": grace_left,
        "provider": gateways.current().name,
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


# ---------------------------------------------------------------- operações no gateway (ADR-007)
async def _op_start(gw: PaymentGateway, op_id: UUID, tenant_id: UUID, operation: str, external_reference: str, *,
                    request: dict | None = None, subscription_id: UUID | None = None, actor: str | None = None) -> None:
    """Transação A: a intenção fica gravada antes de qualquer chamada externa."""
    async with billing_tx() as conn:
        try:
            await conn.execute(
                """insert into billing.provider_operations (id, tenant_id, provider, environment, operation,
                     subscription_id, external_reference, request, created_by)
                   values ($1, $2, $3, $4, $5, $6, $7, $8, $9::uuid)""",
                op_id, tenant_id, gw.name, gw.environment, operation, subscription_id, external_reference,
                request or {}, actor)
        except asyncpg.UniqueViolationError:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "Já existe uma contratação em andamento para esta empresa. Aguarde alguns instantes.") from None


async def _op_finish(op_id: UUID, st: str, *, external_id: str | None = None, error: str | None = None) -> None:
    """Transação B: o resultado da chamada."""
    async with billing_tx() as conn:
        await conn.execute(
            """update billing.provider_operations set status = $2, external_id = coalesce($3, external_id),
                 error = $4, updated_at = now(), completed_at = case when $2 in ('succeeded', 'failed') then now() end
               where id = $1""", op_id, st, external_id, (error or "")[:1000] or None)


async def _gateway_op(gw: PaymentGateway, tenant_id: UUID, operation: str, external_reference: str, call, *,
                      op_id: UUID | None = None, request: dict | None = None, subscription_id: UUID | None = None,
                      actor: str | None = None):
    op_id = op_id or uuid4()
    await _op_start(gw, op_id, tenant_id, operation, external_reference, request=request,
                    subscription_id=subscription_id, actor=actor)
    try:
        out = await call()
    except GatewayUnavailable:
        await _op_finish(op_id, "unknown", error="Sem resposta conclusiva do gateway; conciliar antes de repetir")
        raise
    except GatewayError as exc:
        await _op_finish(op_id, "failed", error=exc.detail)
        raise
    except HTTPException as exc:
        await _op_finish(op_id, "failed", error=str(exc.detail))
        raise
    except Exception as exc:                        # noqa: BLE001 - erro nosso: a chamada pode ter saído, concilia
        await _op_finish(op_id, "unknown", error=f"{type(exc).__name__}: {exc}")
        raise
    await _op_finish(op_id, "succeeded", external_id=out if isinstance(out, str) else getattr(out, "id", None))
    return out


async def _reconcile(gw: PaymentGateway, tenant_id: UUID, operation: str) -> str | None:
    """Antes de criar de novo: resolve a operação anterior em andamento ou de resultado desconhecido.

    A consulta vai ao gateway em que a operação foi feita. Devolve o id externo só se ela aconteceu no mesmo
    gateway que vai ser usado agora (e deve ser adotada)."""
    async with billing_tx() as conn:
        op = await conn.fetchrow(
            """select id, status, provider, external_reference, updated_at > now() - $3::interval as fresh
               from billing.provider_operations
               where tenant_id = $1 and operation = $2 and status in ('pending', 'unknown')""",
            tenant_id, operation, STALE_PENDING)
    if op is None:
        return None
    if op["status"] == "pending" and op["fresh"]:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Já existe uma contratação em andamento para esta empresa. Aguarde alguns instantes.")
    origin = gateways.for_record(op["provider"])
    find = origin.find_customer if operation == "create_customer" else origin.find_subscription
    found = await find(op["external_reference"])           # GatewayUnavailable: continua desconhecido (503)
    if found:
        await _op_finish(op["id"], "succeeded", external_id=found)
        log.info("conciliação: %s %s adotada (%s em %s)", operation, op["id"], found, origin.name)
    else:
        await _op_finish(op["id"], "failed", error="Não encontrada no gateway na conciliação")
    if found and origin.name != gw.name:
        log.warning("conciliação: %s %s existe em %s, mas o gateway agora é %s; não adotada",
                    operation, found, origin.name, gw.name)
        return None
    return found


async def _ensure_customer(tenant_id: UUID, info: BillingInfo, actor: str | None = None) -> str:
    """Cliente da empresa no gateway configurado. Cliente de outro gateway (troca de gateway) dá lugar a um novo."""
    gw = gateways.current()
    doc = _doc(info.cpf_cnpj)
    async with billing_tx() as conn:
        cur = await _current_ref(conn, "customer", tenant_id, gw)
    if cur:
        cid = cur["external_id"]
        await _gateway_op(gw, tenant_id, "update_customer", str(tenant_id), actor=actor, request={"customer": cid},
                          call=lambda: gw.update_customer(cid, name=info.billing_name, cpf_cnpj=doc, email=info.email))
        async with billing_tx() as conn:
            await conn.execute("""update billing.customers set billing_name = $2, cpf_cnpj = $3, email = $4, updated_at = now()
                                  where tenant_id = $1""", tenant_id, info.billing_name, doc, info.email)
        return cid
    # O cliente leva o id da empresa como externalReference: achar antes de criar torna a criação idempotente.
    cid = await _reconcile(gw, tenant_id, "create_customer")

    async def create() -> str:
        return (await gw.find_customer(str(tenant_id))
                or await gw.create_customer(name=info.billing_name, cpf_cnpj=doc, email=info.email,
                                            external_reference=str(tenant_id)))
    if not cid:
        cid = await _gateway_op(gw, tenant_id, "create_customer", str(tenant_id), create, actor=actor)
    async with billing_tx() as conn:
        await conn.execute(
            """insert into billing.customers (tenant_id, provider, billing_name, cpf_cnpj, email)
               values ($1, $2, $3, $4, $5)
               on conflict (tenant_id) do update set provider = excluded.provider,
                 billing_name = excluded.billing_name, cpf_cnpj = excluded.cpf_cnpj, email = excluded.email,
                 updated_at = now()""", tenant_id, gw.name, info.billing_name, doc, info.email)
        await _external_ref(conn, "customer", tenant_id, tenant_id, gw, cid)
    return cid


async def _orphan_subscription(gw: PaymentGateway, tenant_id: UUID) -> str | None:
    """Assinatura criada no gateway cuja gravação local não aconteceu (o processo caiu entre as transações)."""
    async with billing_tx() as conn:
        return await conn.fetchval(
            """select o.external_id from billing.provider_operations o
               where o.tenant_id = $1 and o.operation = 'create_subscription' and o.status = 'succeeded'
                 and o.provider = $2 and o.external_id is not null
                 and not exists (select 1 from billing.external_references r where r.entity_type = 'subscription'
                                   and r.provider = o.provider and r.external_id = o.external_id)
               order by o.created_at desc limit 1""", tenant_id, gw.name)


async def _current_ref(conn, entity_type: str, entity_id: UUID, gw: PaymentGateway | None = None):
    """Id mais recente do registro (ADR-006): provider, environment e external_id, ou None. Com gw, só o daquele
    gateway e ambiente."""
    return await conn.fetchrow(
        """select provider, environment, external_id from billing.external_references
           where entity_type = $1 and entity_id = $2 and ($3::text is null or (provider = $3 and environment = $4))
           order by created_at desc, id desc limit 1""",
        entity_type, entity_id, gw and gw.name, gw and gw.environment)


async def _invoice_by_charge(conn, external_id: str, provider: str, lock: bool = False):
    """Fatura de uma cobrança do gateway, achada pela tentativa (ADR-006). Com lock, trava a fatura e serializa quem
    for criar a fatura da mesma cobrança (dois eventos dela ao mesmo tempo não criam duas)."""
    if lock:
        await conn.execute("select pg_advisory_xact_lock(hashtextextended('billing-charge:' || $1, 0))", external_id)
    return await conn.fetchrow(
        """select i.id, i.status from billing.payment_attempts a join billing.invoices i on i.id = a.invoice_id
           where a.external_id = $1 order by (a.provider = $2) desc, a.created_at desc limit 1"""
        + (" for update of i" if lock else ""), external_id, provider)


_LAST_ATTEMPT = """(select a.external_id from billing.payment_attempts a where a.invoice_id = i.id
                    order by (a.provider = i.provider) desc, a.created_at desc limit 1)"""


async def _external_ref(conn, entity_type: str, entity_id: UUID, tenant_id: UUID, gw: PaymentGateway,
                        external_id: str | None) -> None:
    """Guarda o id do registro no gateway e ambiente (ADR-006). Repetir não muda nada."""
    if not external_id:
        return
    await conn.execute(
        """insert into billing.external_references (entity_type, entity_id, tenant_id, provider, environment, external_id)
           values ($1, $2, $3, $4, $5, $6) on conflict do nothing""",
        entity_type, entity_id, tenant_id, gw.name, gw.environment, external_id)


async def _attempt(conn, gw: PaymentGateway, invoice_id: UUID, tenant_id: UUID, external_id: str, status_: str,
                   amount_cents: int, billing_type: str | None, invoice_url: str | None = None,
                   bank_slip_url: str | None = None, fresh: bool = True) -> UUID:
    """Tentativa = a cobrança desta fatura neste gateway (ADR-006). Devolve o id."""
    aid = await conn.fetchval(
        """insert into billing.payment_attempts (invoice_id, tenant_id, provider, environment, external_id, status,
             amount_cents, billing_type, invoice_url, bank_slip_url)
           values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
           on conflict (provider, external_id) do update set
             status = excluded.status,
             amount_cents = case when $11 then excluded.amount_cents else billing.payment_attempts.amount_cents end,
             billing_type = case when $11 then coalesce(excluded.billing_type, billing.payment_attempts.billing_type)
                                 else billing.payment_attempts.billing_type end,
             invoice_url = coalesce(excluded.invoice_url, billing.payment_attempts.invoice_url),
             bank_slip_url = coalesce(excluded.bank_slip_url, billing.payment_attempts.bank_slip_url),
             updated_at = now()
           returning id""",
        invoice_id, tenant_id, gw.name, gw.environment, external_id, status_, amount_cents, billing_type, invoice_url,
        bank_slip_url, fresh)
    await _external_ref(conn, "payment_attempt", aid, tenant_id, gw, external_id)
    return aid


# ---------------------------------------------------------------- cobrança avulsa do upgrade (DEC-FIN-F)
def _prev_month(d: date) -> date:
    """Mesmo dia no mês anterior (dia 31 vira o último dia do mês, se preciso)."""
    y, m = (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    raise ValueError(d)


def upgrade_difference_cents(old_cents: int, new_cents: int, next_due: date, today: date) -> int:
    """Diferença proporcional aos dias que faltam até o próximo vencimento, dentro do ciclo mensal atual."""
    cycle = (next_due - _prev_month(next_due)).days
    return prorate(new_cents - old_cents, (next_due - today).days, cycle)


async def _cancel_charge(invoice_id: UUID, actor: str | None = None) -> None:
    """Cancela uma cobrança avulsa ainda aberta (no gateway de origem e aqui). Falha no gateway só fica registrada."""
    async with billing_tx() as conn:
        inv = await conn.fetchrow(f"select i.tenant_id, i.provider, i.status, {_LAST_ATTEMPT} as charge_id "
                                  "from billing.invoices i where i.id = $1", invoice_id)
    if inv is None or inv["status"] not in ("pending", "overdue") or inv["charge_id"] is None:
        return
    origin = gateways.for_record(inv["provider"])
    pid = inv["charge_id"]
    try:
        await _gateway_op(origin, inv["tenant_id"], "cancel_payment", pid, actor=actor, call=lambda: origin.cancel_charge(pid))
    except (GatewayError, HTTPException) as exc:
        log.warning("cobrança avulsa %s não foi cancelada no gateway: %s", pid, getattr(exc, "detail", exc))
        return
    async with billing_tx() as conn:
        await conn.execute("update billing.invoices set status = 'cancelled', updated_at = now() "
                           "where id = $1 and status in ('pending', 'overdue')", invoice_id)
        await conn.execute("update billing.payment_attempts set status = 'cancelled', updated_at = now() "
                           "where invoice_id = $1 and status in ('pending', 'overdue')", invoice_id)
        await conn.execute("update billing.subscriptions set pending_charge_invoice_id = null "
                           "where pending_charge_invoice_id = $1", invoice_id)


async def _upgrade_charge(gw: PaymentGateway, tenant_id: UUID, customer_id: str, billing_type: str, plan_name: str,
                          actor: str | None = None) -> dict | None:
    """Cliente que já paga e sobe de valor: cobra a diferença proporcional agora (DEC-FIN-F). Paga, o plano novo vale
    na hora; a próxima mensalidade já vem com o valor novo. Downgrade, demonstração ou valor pequeno: espera."""
    s = get_settings()
    today = date.today()
    async with billing_tx() as conn:
        sub = await conn.fetchrow(
            """select id, status, monthly_value_cents, pending_monthly_value_cents, pending_plan_id, next_due_date,
                      pending_charge_invoice_id
               from billing.subscriptions where tenant_id = $1 and status <> 'cancelled'""", tenant_id)
    if sub is None:
        return None
    if sub["pending_charge_invoice_id"]:                # mudança nova substitui a anterior: a cobrança velha sai
        await _cancel_charge(sub["pending_charge_invoice_id"], actor)
    if (sub["status"] != "active" or sub["pending_plan_id"] is None or sub["next_due_date"] is None
            or sub["monthly_value_cents"] is None or sub["next_due_date"] <= today
            or (sub["pending_monthly_value_cents"] or 0) <= sub["monthly_value_cents"]):
        return None
    amount = upgrade_difference_cents(sub["monthly_value_cents"], sub["pending_monthly_value_cents"],
                                      sub["next_due_date"], today)
    if amount < s.billing_min_charge_cents:
        return None
    due = today + timedelta(days=s.billing_charge_due_days)
    desc = f"Tavat: diferença do upgrade para o plano {plan_name} até {sub['next_due_date'].strftime('%d/%m/%Y')}"
    op_id = uuid4()
    ref = f"tavat-chg-{op_id}"

    async def create():
        return await gw.find_charge(ref) or await gw.create_charge(
            customer_id=customer_id, value_cents=amount, billing_type=billing_type, due=due, description=desc,
            external_reference=ref)
    charge = await _gateway_op(gw, tenant_id, "create_payment", ref, create, op_id=op_id, subscription_id=sub["id"],
                               actor=actor, request={"value_cents": amount, "due": due.isoformat(), "kind": "upgrade"})
    async with billing_tx() as conn:
        found = await _invoice_by_charge(conn, charge.id, gw.name, lock=True)
        if found:                                       # adotada (refeita depois de uma falha): só confirma o tipo
            inv_id = await conn.fetchval("update billing.invoices set kind = 'upgrade', updated_at = now() "
                                         "where id = $1 returning id", found["id"])
        else:
            inv_id = await conn.fetchval(
                """insert into billing.invoices (tenant_id, subscription_id, provider, description, amount_cents, due_date,
                     status, billing_type, invoice_url, bank_slip_url, kind)
                   values ($1, $2, $3, $4, $5, $6, 'pending', $7, $8, $9, 'upgrade') returning id""",
                tenant_id, sub["id"], gw.name, desc, amount, due, billing_type, charge.invoice_url, charge.bank_slip_url)
        await _attempt(conn, gw, inv_id, tenant_id, charge.id, "pending", amount, billing_type, charge.invoice_url,
                       charge.bank_slip_url)
        await conn.execute("update billing.subscriptions set pending_charge_invoice_id = $2 where id = $1",
                           sub["id"], inv_id)
    return {"invoice_id": str(inv_id), "amount": to_reais(amount), "due_date": due.isoformat(),
            "invoice_url": charge.invoice_url}


async def activate_paid(tenant_id: UUID, plan, seats: int, info: BillingInfo, negotiated_cents: int | None = None,
                        actor: str | None = None) -> dict:
    """Liga a assinatura paga ao gateway configurado: cria ou atualiza o cliente e a assinatura recorrente mensal.

    Nenhuma chamada ao gateway acontece dentro de transação do banco."""
    gw = gateways.current()
    value = monthly_value_cents(plan, seats, negotiated_cents)
    customer_id = await _ensure_customer(tenant_id, info, actor)
    desc = f"Tavat {plan['name']} · {seats} colaboradores"
    first_due = date.today() + timedelta(days=3)
    values = {"value_cents": value, "billing_type": info.billing_type, "description": desc}
    async with billing_tx() as conn:
        sub = await conn.fetchrow(
            "select id, provider from billing.subscriptions where tenant_id = $1 and status <> 'cancelled'", tenant_id)
        ref = sub and sub["provider"] and await _current_ref(conn, "subscription", sub["id"],
                                                             gateways.for_record(sub["provider"]))
    existing = ref["external_id"] if ref else None
    if existing and gateways.for_record(sub["provider"]).name != gw.name:
        # Troca de gateway: a assinatura antiga é encerrada no gateway de origem e nasce outra no atual.
        old, old_id = gateways.for_record(sub["provider"]), existing
        try:
            await _gateway_op(old, tenant_id, "cancel_subscription", old_id, subscription_id=sub["id"], actor=actor,
                              call=lambda: old.cancel_subscription(old_id))
        except (GatewayError, HTTPException) as exc:
            log.warning("assinatura %s em %s não foi encerrada: %s", old_id, old.name, getattr(exc, "detail", exc))
        existing = None

    if existing:
        psid = existing
        await _gateway_op(gw, tenant_id, "update_subscription", psid, actor=actor, request=values,
                          subscription_id=sub["id"],
                          call=lambda: gw.update_subscription(psid, value_cents=value, billing_type=info.billing_type,
                                                              description=desc))
    else:
        psid = await _reconcile(gw, tenant_id, "create_subscription") or await _orphan_subscription(gw, tenant_id)
        if psid:                                      # adotada: alinha valores com o que foi contratado agora
            await _gateway_op(gw, tenant_id, "update_subscription", psid, actor=actor, request=values,
                              call=lambda: gw.update_subscription(psid, value_cents=value, billing_type=info.billing_type,
                                                                  description=desc))
        else:
            op_id = uuid4()
            ref = f"tavat-sub-{op_id}"
            psid = await _gateway_op(
                gw, tenant_id, "create_subscription", ref, op_id=op_id, actor=actor,
                request={**values, "next_due": first_due.isoformat()}, subscription_id=sub["id"] if sub else None,
                call=lambda: gw.create_subscription(customer_id=customer_id, value_cents=value, billing_type=info.billing_type,
                                                    next_due=first_due, description=desc, external_reference=ref))

    # DEC-FIN-B: o plano vigente não muda aqui. A contratação fica pendente até o pagamento confirmar
    # (_subscription_effect aplica). Quem não tem assinatura nasce "pending", sem acesso.
    args = (plan["id"], seats, negotiated_cents, value, gw.name, info.billing_type, first_due)
    async with billing_tx() as conn:
        sub = await conn.fetchrow(
            "select id from billing.subscriptions where tenant_id = $1 and status <> 'cancelled' for update", tenant_id)
        if sub:
            await conn.execute(
                """update billing.subscriptions set pending_plan_id = $2, pending_seats = $3, pending_price_per_employee_cents = $4,
                     pending_monthly_value_cents = $5, pending_since = now(), provider = $6,
                     billing_type = $7, next_due_date = coalesce(next_due_date, $8) where id = $1""", sub["id"], *args)
            sid = sub["id"]
        else:
            sid = await conn.fetchval(
                """insert into billing.subscriptions (tenant_id, plan_id, status, seats, price_per_employee_cents,
                     monthly_value_cents, provider, billing_type, next_due_date,
                     pending_plan_id, pending_seats, pending_price_per_employee_cents, pending_monthly_value_cents,
                     pending_since)
                   values ($1, $2, 'pending', $3, $4, $5, $6, $7, $8, $2, $3, $4, $5, now()) returning id""",
                tenant_id, *args)
        await conn.execute("""update billing.provider_operations set subscription_id = $2
                              where tenant_id = $1 and external_id = $3 and subscription_id is null""", tenant_id, sid, psid)
        await _external_ref(conn, "subscription", sid, tenant_id, gw, psid)
        if gw.is_simulated and not await conn.fetchval(
                "select 1 from billing.invoices where subscription_id = $1 and provider = $2", sid, gw.name):
            # Sem dinheiro de verdade: cria a primeira fatura localmente para a tela e os testes terem o que mostrar.
            pay_id = f"sim_pay_{secrets.token_hex(6)}"
            inv_id = await conn.fetchval(
                """insert into billing.invoices (tenant_id, subscription_id, provider, description, amount_cents, due_date,
                     status, billing_type)
                   values ($1, $2, $3, $4, $5, $6, 'pending', $7) returning id""",
                tenant_id, sid, gw.name, desc, value, first_due, info.billing_type)
            await _attempt(conn, gw, inv_id, tenant_id, pay_id, "pending", value, info.billing_type)
        waiting = await conn.fetch(
            """update billing.webhook_events set next_attempt_at = now()
               where processed_at is null and dead_at is null and payload ->> 'subscription' = $1 returning id""", psid)

    # Configuração fiscal: operação própria. Se falhar, a assinatura continua e a falha fica registrada para refazer.
    if gw.fiscal_enabled():
        try:
            await _gateway_op(gw, tenant_id, "configure_invoice", psid, subscription_id=sid, actor=actor,
                              call=lambda: gw.configure_invoice(psid))
        except (GatewayError, HTTPException) as exc:
            log.warning("configuração fiscal da assinatura %s falhou: %s", sid, getattr(exc, "detail", exc))
    for w in waiting:                                  # webhooks que chegaram antes da gravação local
        await run_event(w["id"])
    charge = await _upgrade_charge(gw, tenant_id, customer_id, info.billing_type, plan["name"], actor)
    return {"monthly_value": to_reais(value), "upgrade_charge": charge, "first_due_date": first_due.isoformat(), "provider": gw.name}


@router.post("/tenants/{tenant_id}/billing/subscribe")
async def subscribe(tenant_id: UUID, body: SubscribeIn, claims: dict = Depends(current_claims)) -> dict:
    """Contratar (ou trocar de) plano pago pelo app. Planos sob consulta passam pela equipe Tavat."""
    async with user_tx(claims) as conn:
        await _require_billing(conn, tenant_id)
        employees = await conn.fetchval(
            "select count(*) from workforce.employees where tenant_id = $1 and status <> 'terminated'", tenant_id)
    async with billing_tx() as conn:
        plan = await conn.fetchrow(
            "select * from billing.plans where id = $1 and active and public and kind = 'paid' and not contact_sales",
            body.plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Plano indisponível para contratação pelo app")
    if body.seats < employees:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"A empresa já tem {employees} colaboradores ativos: contrate pelo menos esse número")
    out = await activate_paid(tenant_id, plan, body.seats, body, actor=claims["sub"])
    async with billing_tx() as conn:
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'SUBSCRIPTION_CONTRACTED', 'billing.subscriptions', $1, $3)""",
            tenant_id, claims["sub"], {"plan": body.plan_id, "seats": body.seats,
                                     "value_cents": to_cents(out["monthly_value"])})
    return out


@router.put("/tenants/{tenant_id}/billing/info")
async def update_info(tenant_id: UUID, body: BillingInfo, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        await _require_billing(conn, tenant_id)
    await _ensure_customer(tenant_id, body, claims["sub"])
    async with billing_tx() as conn:
        await conn.execute("update billing.subscriptions set billing_type = $2 where tenant_id = $1 and status <> 'cancelled'",
                           tenant_id, body.billing_type)
    return {"ok": True}


# ---------------------------------------------------------------- webhook do Asaas (inbox + máquina de estados)
WAITING = "aguardando"
RECEIVED = "recebido"

# Fila de eventos (ADR-008/009). 30 tentativas com backoff até 1 h (~1 dia); o Asaas guarda os eventos por 14 dias.
WEBHOOKS = durable.Queue(
    name="billing.webhook_events", table="billing.webhook_events", created_col="received_at",
    pending="processed_at is null and dead_at is null", dead_set="dead_at = now()",
    max_attempts=30, base_backoff_s=30, max_backoff_s=3600, min_age_s=30, max_age=timedelta(days=14))


async def record_event(event_id: str, event: str, payment: dict, provider: str = "asaas") -> bool:
    """Grava o evento. True se ele está a processar (novo, ou reentrega de um ainda pendente, que volta para a frente
    da fila); False se já foi processado ou desistido (reentrega sem efeito)."""
    async with billing_tx() as conn:
        if await conn.fetchval(
                """insert into billing.webhook_events (id, provider, event, payload) values ($1, $2, $3, $4)
                   on conflict (id) do nothing returning true""", event_id, provider, event, payment):
            return True
        return bool(await conn.fetchval(
            """update billing.webhook_events set next_attempt_at = least(next_attempt_at, now())
               where id = $1 and processed_at is null and dead_at is null returning true""", event_id))


async def _resolve(conn, payment: dict, provider: str):
    """(tenant_id, subscription_id) da cobrança; WAITING se a assinatura está sendo criada; None se não achou."""
    psid = payment.get("subscription")
    if psid:
        sub = await conn.fetchrow(          # referências externas (ADR-006); a do mesmo gateway primeiro
            """select s.id, s.tenant_id from billing.external_references r join billing.subscriptions s on s.id = r.entity_id
               where r.entity_type = 'subscription' and r.external_id = $1
               order by (r.provider = $2) desc, s.created_at desc limit 1""", psid, provider)
        if sub:
            return sub["tenant_id"], sub["id"]
        op = await conn.fetchrow(
            """select tenant_id, subscription_id, status from billing.provider_operations
               where operation = 'create_subscription' and external_id = $1 order by created_at desc limit 1""", psid)
        if op:
            return (op["tenant_id"], op["subscription_id"]) if op["subscription_id"] else WAITING
    else:
        # Cobrança avulsa (DEC-FIN-F): já gravada aqui como tentativa; senão, recém-criada e ainda sem a gravação local.
        att = await conn.fetchrow(
            """select i.tenant_id, i.subscription_id from billing.payment_attempts a
               join billing.invoices i on i.id = a.invoice_id where a.external_id = $1
               order by (a.provider = $2) desc limit 1""",
            payment["id"], provider)
        if att:
            return att["tenant_id"], att["subscription_id"]
        if (payment.get("externalReference") or "").startswith("tavat-chg-"):
            try:
                op = await conn.fetchval("select 1 from billing.provider_operations where id = $1",
                                         UUID(payment["externalReference"].removeprefix("tavat-chg-")))
            except ValueError:
                op = None
            if op:
                return WAITING
    ref = payment.get("externalReference") or ""
    tenant_id = None
    if ref.startswith("tavat-sub-"):
        try:
            tenant_id = await conn.fetchval("select tenant_id from billing.provider_operations where id = $1",
                                            UUID(ref.removeprefix("tavat-sub-")))
        except ValueError:
            pass
    elif ref:
        try:
            tenant_id = await conn.fetchval("select id from platform.tenants where id = $1", UUID(ref))
        except ValueError:
            pass
    if tenant_id is None:
        return None
    if await conn.fetchval("""select 1 from billing.provider_operations where tenant_id = $1
                              and operation = 'create_subscription' and status in ('pending', 'unknown')""", tenant_id):
        return WAITING
    return tenant_id, None


async def process_event(event_id: str) -> str:
    """Aplica um evento gravado. Idempotente: pode rodar de novo (worker, reentrega) sem efeito duplicado."""
    async with billing_tx() as conn:
        ev = await conn.fetchrow("select event, provider, payload, processed_at from billing.webhook_events where id = $1",
                                 event_id)
        if ev is None:
            return "inexistente"
        if ev["processed_at"] is not None:
            return "repetido"
        payment, event = ev["payload"], ev["event"]
        gw = gateways.for_record(ev["provider"])       # o gateway que mandou o evento traduz o status
        target = gw.invoice_status(event, payment)
        where = await _resolve(conn, payment, ev["provider"])
        found = await _invoice_by_charge(conn, payment["id"], ev["provider"])
        current = found["status"] if found else None
        if where is None or where == WAITING:
            return WAITING                              # quem chamou agenda a próxima tentativa (run_event)

    # Transição duvidosa: consulta o estado atual no gateway, fora de transação (ADR-010).
    verified = None
    if current is not None and target != current and target not in ALLOWED.get(current, set()):
        try:
            verified = await gw.get_payment_status(payment["id"])
        except GatewayError as exc:
            log.warning("não foi possível confirmar a cobrança %s no gateway: %s", payment["id"], exc.detail)

    # Estorno: o evento não diz qual pedido atendeu nem quanto voltou no total. A Tavat confere no gateway.
    refunded = None
    denied = gw.refund_denied(event, payment)
    if gw.is_refund_event(event) or target == "refunded":
        try:
            refunded = await gw.refunded_cents(payment["id"])
        except GatewayError as exc:
            log.warning("não foi possível conferir os estornos da cobrança %s: %s", payment["id"], exc.detail)
    if target == "refunded" and refunded is not None and refunded < to_cents(payment.get("value") or 0):
        target = "paid"                                 # estorno parcial: a fatura continua paga

    tenant_id, sub_id = where
    async with billing_tx() as conn:
        found = await _invoice_by_charge(conn, payment["id"], ev["provider"], lock=True)
        cur = found["status"] if found else None
        note = None
        if cur is None or target == cur or target in ALLOWED.get(cur, set()):
            new = target
        elif verified is not None:
            new = verified                              # o gateway é a fonte da verdade
            note = f"transição {cur} → {target} conferida no gateway: {verified}"
        else:
            new = cur
            note = f"transição {cur} → {target} não aplicada: aguardando conciliação"
        fresh = new == target                          # evento antigo não sobrescreve valores e datas
        amount = to_cents(payment.get("value") or 0)   # o gateway manda reais; aqui vira centavos uma vez só
        fields = (amount, to_cents(payment.get("netValue")), date.fromisoformat(payment["dueDate"]), new,
                  payment.get("billingType"), payment.get("invoiceUrl"), payment.get("bankSlipUrl"),
                  date.fromisoformat(payment["paymentDate"]) if payment.get("paymentDate") else None)
        if found:                                       # a fatura é achada pela tentativa (ADR-006)
            inv = await conn.fetchrow(
                """update billing.invoices set
                     status = $7,
                     subscription_id = coalesce(subscription_id, $2),
                     amount_cents = case when $3 then $4 else amount_cents end,
                     net_amount_cents = case when $3 then $5 else net_amount_cents end,
                     due_date = case when $3 then $6 else due_date end,
                     billing_type = case when $3 then $8 else billing_type end,
                     invoice_url = coalesce($9, invoice_url),
                     bank_slip_url = coalesce($10, bank_slip_url),
                     paid_at = case when $7 = 'paid' then coalesce(paid_at, $11::date::timestamptz, now()) else paid_at end,
                     updated_at = now()
                   where id = $1 returning id, amount_cents, paid_at, kind, due_date""",
                found["id"], sub_id, fresh, *fields)
        else:
            inv = await conn.fetchrow(
                """insert into billing.invoices (tenant_id, subscription_id, provider, description, amount_cents,
                     net_amount_cents, due_date, status, billing_type, invoice_url, bank_slip_url, paid_at)
                   values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11,
                           case when $8 = 'paid' then coalesce($12::date::timestamptz, now()) end)
                   returning id, amount_cents, paid_at, kind, due_date""",
                tenant_id, sub_id, ev["provider"], payment.get("description"), *fields)
        # ADR-006: a cobrança no gateway (tentativa) e o dinheiro que entrou ou voltou (pagamento).
        attempt_id = await _attempt(conn, gw, inv["id"], tenant_id, payment["id"], new, amount,
                                    payment.get("billingType"), payment.get("invoiceUrl"), payment.get("bankSlipUrl"), fresh)
        if new in ("paid", "refunded"):
            await conn.execute(
                """insert into billing.payments (invoice_id, attempt_id, tenant_id, kind, amount_cents, net_amount_cents,
                     occurred_at, source_event_id)
                   values ($1, $2, $3, 'payment', $4, $5, coalesce($6, now()), $7) on conflict do nothing""",
                inv["id"], attempt_id, tenant_id, inv["amount_cents"], to_cents(payment.get("netValue")),
                inv["paid_at"], event_id)
        if refunded is None and new == "refunded":
            refunded = inv["amount_cents"]              # sem consulta ao gateway: estorno total é o valor todo
        if refunded is not None or denied:
            await _settle_refunds(conn, inv["id"], attempt_id, tenant_id, refunded, event_id, denied)
        stale = None
        if sub_id and new != cur:
            stale = await _subscription_effect(conn, sub_id, new, amount, inv["id"], inv["kind"])
        if sub_id and new == "paid" and inv["kind"] == "subscription":
            # Mensalidade paga: o próximo vencimento é um mês depois do dela (base do pro rata da DEC-FIN-F).
            await conn.execute(
                """update billing.subscriptions set next_due_date =
                     greatest(coalesce(next_due_date, $2::date), ($2::date + interval '1 month')::date) where id = $1""",
                sub_id, inv["due_date"])
        await conn.execute(
            """update billing.webhook_events set processed_at = now(), locked_until = null, error = $2
               where id = $1""", event_id, note)
    if stale:                                           # a mudança veio por outra fatura: a avulsa não é mais devida
        await _cancel_charge(stale)
    return new


async def _subscription_effect(conn, sub_id: UUID, invoice_status: str, amount_cents: int, invoice_id: UUID,
                              kind: str = "subscription") -> UUID | None:
    """Efeito de uma fatura na assinatura. Devolve a cobrança avulsa que deixou de ser devida, para cancelar."""
    if invoice_status == "paid":
        # Pago e sem outra fatura vencida: fica em dia. A mudança pendente é aplicada agora se a fatura cobre o valor
        # novo, se é a cobrança avulsa da diferença (DEC-FIN-F) ou se a empresa ainda não tinha plano (DEC-FIN-B).
        if await conn.fetchval("select 1 from billing.invoices where subscription_id = $1 and status = 'overdue'", sub_id):
            return None
        applied = await conn.fetchrow(
            """with s as (
                 select id, pending_plan_id is not null
                          and (status = 'pending' or $2::bigint >= pending_monthly_value_cents
                               or pending_charge_invoice_id = $3) as apply,
                        pending_charge_invoice_id as charge
                 from billing.subscriptions where id = $1)
               update billing.subscriptions t set
                 plan_id = case when s.apply then t.pending_plan_id else t.plan_id end,
                 seats = case when s.apply then t.pending_seats else t.seats end,
                 price_per_employee_cents = case when s.apply then t.pending_price_per_employee_cents
                                                 else t.price_per_employee_cents end,
                 monthly_value_cents = case when s.apply then t.pending_monthly_value_cents else t.monthly_value_cents end,
                 ends_at = case when s.apply then null else t.ends_at end,
                 trial_ends_at = case when s.apply then null else t.trial_ends_at end,
                 status = case when s.apply or t.pending_plan_id is null or t.status = 'past_due' then 'active' else t.status end,
                 past_due_since = null, grace_until = null,
                 pending_plan_id = case when s.apply then null else t.pending_plan_id end,
                 pending_seats = case when s.apply then null else t.pending_seats end,
                 pending_price_per_employee_cents = case when s.apply then null else t.pending_price_per_employee_cents end,
                 pending_monthly_value_cents = case when s.apply then null else t.pending_monthly_value_cents end,
                 pending_since = case when s.apply then null else t.pending_since end,
                 pending_charge_invoice_id = case when s.apply then null else t.pending_charge_invoice_id end
               from s where t.id = s.id and t.status in ('pending', 'trial', 'active', 'past_due')
               returning s.apply, s.charge, t.tenant_id""", sub_id, amount_cents, invoice_id)
        if applied and applied["apply"]:
            await conn.execute("update platform.tenants set sales_stage = 'customer', stage_changed_at = now() "
                               "where id = $1 and sales_stage <> 'customer'", applied["tenant_id"])
            if applied["charge"] and applied["charge"] != invoice_id:
                return applied["charge"]
    elif invoice_status == "overdue" and kind == "upgrade":
        pass        # diferença de upgrade vencida não atrasa a assinatura: só o plano novo continua esperando
    elif invoice_status == "overdue":
        # Só atrasa quem já paga. Fatura de contratação vencida não tira a demonstração vigente (DEC-FIN-B).
        await conn.execute(
            """update billing.subscriptions set status = 'past_due', past_due_since = coalesce(past_due_since, now()),
                 grace_until = coalesce(grace_until, now() + make_interval(days => $2))
               where id = $1 and status in ('active', 'past_due')""", sub_id, get_settings().billing_grace_days)
    return None


GATEWAY_REFUND_REASON = "Estorno feito direto no painel do gateway"


async def _settle_refunds(conn, invoice_id: UUID, attempt_id: UUID, tenant_id: UUID, refunded: int | None,
                          event_id: str, denied: str | None = None) -> None:
    """Acerta os estornos da fatura com o total já devolvido no gateway. Idempotente: só o que passa do que já está
    confirmado aqui vira estorno concluído (e registro de dinheiro de volta em billing.payments).

    O pedido em andamento é o primeiro a ser dado como concluído; o que sobrar foi feito fora da Tavat (painel do
    gateway) e entra com origem "gateway"."""
    pending = await conn.fetchrow(
        "select id, amount_cents from billing.refunds where invoice_id = $1 and status = 'pending' for update", invoice_id)
    if denied and pending:
        await conn.execute(
            """update billing.refunds set status = 'denied', error = $2, completed_at = now(), source_event_id = $3
               where id = $1""", pending["id"], denied, event_id)
        return
    if refunded is None:
        return
    done = await conn.fetchval(
        "select coalesce(sum(amount_cents), 0)::bigint from billing.refunds where invoice_id = $1 and status = 'done'", invoice_id)
    left = refunded - done
    if left <= 0:
        return
    if pending and pending["amount_cents"] > left:
        return                       # o gateway ainda não devolveu tudo o que foi pedido: espera a próxima confirmação
    confirmed: list[tuple[UUID, int]] = []
    if pending:
        await conn.execute(
            """update billing.refunds set status = 'done', completed_at = now(), source_event_id = $2, error = null
               where id = $1""", pending["id"], event_id)
        confirmed.append((pending["id"], pending["amount_cents"]))
        left -= pending["amount_cents"]
    if left > 0:
        rid = await conn.fetchval(
            """insert into billing.refunds (invoice_id, attempt_id, tenant_id, amount_cents, reason, origin, status,
                 completed_at, source_event_id)
               values ($1, $2, $3, $4, $5, 'gateway', 'done', now(), $6) returning id""",
            invoice_id, attempt_id, tenant_id, left, GATEWAY_REFUND_REASON, event_id)
        confirmed.append((rid, left))
    for rid, cents in confirmed:
        await conn.execute(
            """insert into billing.payments (invoice_id, attempt_id, tenant_id, kind, amount_cents, occurred_at,
                 source_event_id, refund_id)
               values ($1, $2, $3, 'refund', $4, now(), $5, $6) on conflict do nothing""",
            invoice_id, attempt_id, tenant_id, cents, event_id, rid)


async def _run_claimed(row: dict) -> str:
    """Processa um evento já reservado (lease). Falha ou espera: próxima tentativa com backoff ou dead-letter."""
    if durable.expired(WEBHOOKS, row, datetime.now(timezone.utc)):
        async with billing_tx() as conn:
            await durable.dead(conn, WEBHOOKS, row["id"], "expirado: não foi aplicado em 14 dias")
        return "expirado"
    try:
        result = await process_event(row["id"])
    except Exception as exc:                           # noqa: BLE001 - o evento fica gravado e volta para a fila
        log.exception("falha ao processar o evento %s", row["id"])
        async with billing_tx() as conn:
            await durable.fail(conn, WEBHOOKS, row, f"{exc.__class__.__name__}: {str(exc)[:300]}")
        return "falhou"
    if result == WAITING:
        async with billing_tx() as conn:
            await durable.fail(conn, WEBHOOKS, row, "assinatura local não encontrada (em criação?): tentar de novo")
    return result


async def run_event(event_id: str) -> str:
    """Worker (caminho rápido): processa um evento pelo id. Sem efeito se já foi feito ou outro worker está nele."""
    async with billing_tx() as conn:
        row = await durable.claim_one(conn, WEBHOOKS, event_id)
        if row is None:
            st = await conn.fetchrow("select processed_at, dead_at from billing.webhook_events where id = $1", event_id)
    if row is not None:
        return await _run_claimed(row)
    if st is None:
        return "inexistente"
    if st["processed_at"] is not None:
        return "repetido"
    return "desistido" if st["dead_at"] is not None else "agendado"


async def recover_events(limit: int = 50) -> dict:
    """Cron: processa o que ficou para trás (Redis fora, worker que caiu, tentativas agendadas)."""
    async with billing_tx() as conn:
        rows = await durable.claim_due(conn, WEBHOOKS, limit)
    out: dict[str, int] = {}
    for row in rows:
        r = await _run_claimed(row)
        out[r] = out.get(r, 0) + 1
    return out


async def apply_payment_event(event_id: str, event: str, payment: dict, provider: str = "asaas") -> str:
    """Grava e processa na hora (simulação local). Reentrega de evento já processado = "repetido"."""
    if not await record_event(event_id, event, payment, provider):
        return "repetido"
    return await run_event(event_id)


@router.post("/billing/webhook/asaas", include_in_schema=False)
async def asaas_webhook(request: Request) -> dict:
    """Endereço configurado no painel do Asaas. Autenticação e leitura do evento ficam no adaptador."""
    gw = registry.get("asaas")
    if not gw.verify_webhook(dict(request.headers)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token do webhook inválido")
    body = await request.json()
    ev = gw.parse_webhook(body)
    if ev is None:
        return {"ok": True, "ignored": body.get("event")}
    # ADR-008: grava e responde já. O efeito é do worker; se o Redis falhar, o cron de recuperação pega pelo banco.
    if not await record_event(ev.event_id, ev.event, ev.payment, gw.name):
        return {"ok": True, "result": "repetido"}
    await enqueue("process_billing_webhook", ev.event_id)
    return {"ok": True, "result": RECEIVED}


@dev_router.post("/tenants/{tenant_id}/billing/simulate/{invoice_id}", include_in_schema=False)
async def simulate(tenant_id: UUID, invoice_id: UUID, event: Literal["paid", "overdue"],
                   claims: dict = Depends(current_claims)) -> dict:
    """Só em desenvolvimento e modo simulado: marca uma fatura como paga ou vencida, como faria o webhook."""
    if not get_settings().dev or not gateways.current().is_simulated:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Não encontrado")
    async with user_tx(claims) as conn:
        await _require_billing(conn, tenant_id)
    payment = await _simulated_payment(invoice_id, "RECEIVED" if event == "paid" else "OVERDUE", tenant_id)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fatura não encontrada")
    st = await apply_payment_event(f"sim_evt_{secrets.token_hex(6)}",
                                   "PAYMENT_RECEIVED" if event == "paid" else "PAYMENT_OVERDUE", payment, "simulated")
    return {"status": st}


async def _simulated_payment(invoice_id: UUID, asaas_status: str, tenant_id: UUID | None = None) -> dict | None:
    """Cobrança simulada no formato do webhook (o FakeGateway fala o dialeto do Asaas)."""
    async with billing_tx() as conn:
        inv = await conn.fetchrow(
            f"""select i.*, {_LAST_ATTEMPT} as charge_id,
                      (select r.external_id from billing.external_references r where r.entity_type = 'subscription'
                         and r.entity_id = i.subscription_id order by r.created_at desc limit 1) as subscription_ref
               from billing.invoices i where i.id = $1 and ($2::uuid is null or i.tenant_id = $2)""",
            invoice_id, tenant_id)
    if inv is None or inv["charge_id"] is None:
        return None
    paid = asaas_status != "OVERDUE"
    # Cobrança avulsa (DEC-FIN-F) não pertence à assinatura recorrente no gateway, como no Asaas.
    return {"id": inv["charge_id"], "subscription": inv["subscription_ref"] if inv["kind"] == "subscription" else None,
            "value": to_reais(inv["amount_cents"]), "dueDate": inv["due_date"].isoformat(),
            "status": asaas_status, "billingType": inv["billing_type"],
            "paymentDate": (inv["paid_at"].date() if inv["paid_at"] else date.today()).isoformat() if paid else None,
            "description": inv["description"], "externalReference": str(inv["tenant_id"])}


# ---------------------------------------------------------------- estornos (Fase 3)
class RefundIn(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)   # reais; vazio = o que falta
    reason: str = Field(min_length=5, max_length=500)


def _refund_json(r) -> dict:
    return {"id": r["id"], "amount": to_reais(r["amount_cents"]), "reason": r["reason"], "origin": r["origin"],
            "status": r["status"], "error": r["error"], "requested_at": r["requested_at"],
            "completed_at": r["completed_at"], "requested_by_name": r.get("requested_by_name")}


async def _invoice_refunds(conn, invoice_id: UUID) -> list[dict]:
    rows = await conn.fetch(
        """select r.*, coalesce(p.full_name, p.email) as requested_by_name
           from billing.refunds r left join identity.user_profiles p on p.user_id = r.requested_by
           where r.invoice_id = $1 order by r.requested_at""", invoice_id)
    return [_refund_json(dict(r)) for r in rows]


@router.get("/admin/billing/invoices/{invoice_id}/refunds")
async def admin_refunds(invoice_id: UUID, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        await staff.require(conn, "billing.view")
    async with billing_tx() as conn:
        inv = await conn.fetchrow(
            """select i.amount_cents, i.status, p.amount_cents as paid_cents, a.provider,
                      coalesce(a.billing_type, i.billing_type) as paid_with
               from billing.invoices i
                 left join billing.payments p on p.invoice_id = i.id and p.kind = 'payment'
                 left join billing.payment_attempts a on a.id = p.attempt_id
               where i.id = $1""", invoice_id)
        if inv is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Fatura não encontrada")
        refunds = await _invoice_refunds(conn, invoice_id)
    done = sum(to_cents(r["amount"]) for r in refunds if r["status"] == "done")
    return {"paid": to_reais(inv["paid_cents"]), "refunded": to_reais(done),
            "available": to_reais(max(0, (inv["paid_cents"] or 0) - done)) if inv["status"] == "paid" else 0,
            # Motivo para não estornar pela Tavat (ex.: boleto vai pelo painel do gateway)
            "blocked": gateways.for_record(inv["provider"]).refund_blocked(inv["paid_with"]) if inv["provider"] else None,
            "refunds": refunds}


@router.post("/admin/billing/invoices/{invoice_id}/refunds")
async def admin_refund(invoice_id: UUID, body: RefundIn, claims: dict = Depends(current_claims)) -> dict:
    """Equipe Tavat pede o estorno de uma fatura paga, total ou parcial, com motivo. O pedido vai ao gateway e só
    conta como devolvido quando o gateway confirmar (webhook)."""
    async with user_tx(claims) as conn:
        await staff.require(conn, "billing.refund")
    reason = body.reason.strip()
    if len(reason) < 5:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escreva o motivo do estorno")
    async with billing_tx() as conn:
        inv = await conn.fetchrow(
            """select i.id, i.tenant_id, i.status, i.billing_type, p.amount_cents as paid_cents, a.id as attempt_id,
                      a.provider, a.external_id, coalesce(a.billing_type, i.billing_type) as paid_with,
                      (select coalesce(sum(r.amount_cents), 0)::bigint from billing.refunds r
                        where r.invoice_id = i.id and r.status = 'done') as refunded_cents,
                      exists (select 1 from billing.refunds r where r.invoice_id = i.id and r.status = 'pending')
                        as in_progress
               from billing.invoices i
                 join billing.payments p on p.invoice_id = i.id and p.kind = 'payment'
                 join billing.payment_attempts a on a.id = p.attempt_id
               where i.id = $1""", invoice_id)
    if inv is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para estornar uma fatura paga")
    if inv["status"] != "paid":
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Esta fatura já foi estornada" if inv["status"] == "refunded" else "Só dá para estornar uma fatura paga")
    if inv["in_progress"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Já há um estorno desta fatura aguardando o gateway")
    available = inv["paid_cents"] - inv["refunded_cents"]
    amount = to_cents(body.amount) if body.amount is not None else available
    if amount <= 0 or amount > available:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Dá para estornar até R$ {to_reais(available):.2f}".replace(".", ","))
    gw = gateways.for_record(inv["provider"])
    blocked = gw.refund_blocked(inv["paid_with"])
    if blocked:
        raise HTTPException(status.HTTP_409_CONFLICT, blocked)

    # O pedido fica gravado antes da chamada: dois pedidos ao mesmo tempo não passam (um em andamento por fatura).
    async with billing_tx() as conn:
        try:
            refund_id = await conn.fetchval(
                """insert into billing.refunds (invoice_id, attempt_id, tenant_id, amount_cents, reason, requested_by)
                   values ($1, $2, $3, $4, $5, $6::uuid) returning id""",
                invoice_id, inv["attempt_id"], inv["tenant_id"], amount, reason, claims["sub"])
        except asyncpg.UniqueViolationError:
            raise HTTPException(status.HTTP_409_CONFLICT, "Já há um estorno desta fatura aguardando o gateway") from None
    op_id = uuid4()
    charge = inv["external_id"]
    try:
        await _gateway_op(gw, inv["tenant_id"], "refund_payment", charge, op_id=op_id, actor=claims["sub"],
                          request={"refund_id": str(refund_id), "value_cents": amount},
                          call=lambda: gw.refund_charge(charge, value_cents=amount, description=reason))
    except GatewayUnavailable:
        # Pode ter acontecido: o pedido continua em andamento até o webhook ou a conciliação dizerem.
        async with billing_tx() as conn:
            await conn.execute("update billing.refunds set operation_id = $2 where id = $1", refund_id, op_id)
        raise
    except (GatewayError, HTTPException) as exc:
        async with billing_tx() as conn:
            await conn.execute(
                """update billing.refunds set status = 'failed', operation_id = $2, error = $3, completed_at = now()
                   where id = $1""", refund_id, op_id, str(getattr(exc, "detail", exc))[:1000])
        raise
    async with billing_tx() as conn:
        await conn.execute("update billing.refunds set operation_id = $2 where id = $1", refund_id, op_id)
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'INVOICE_REFUND_REQUESTED', 'billing.refunds', $3, $4)""",
            inv["tenant_id"], claims["sub"], refund_id, {"invoice_id": str(invoice_id), "amount_cents": amount,
                                                         "reason": reason})
    if gw.is_simulated:
        # Sem gateway de verdade: o "Asaas simulado" confirma na hora, pelo mesmo caminho do webhook.
        total = inv["refunded_cents"] + amount
        full = total >= inv["paid_cents"]
        payment = await _simulated_payment(invoice_id, "REFUNDED" if full else "RECEIVED")
        if payment:
            await apply_payment_event(f"sim_evt_{secrets.token_hex(6)}",
                                      "PAYMENT_REFUNDED" if full else "PAYMENT_PARTIALLY_REFUNDED", payment, "simulated")
    async with billing_tx() as conn:
        row = await conn.fetchrow("select * from billing.refunds where id = $1", refund_id)
    return _refund_json(dict(row))


# ---------------------------------------------------------------- backoffice (financeiro da Tavat)
@router.get("/admin/billing/invoices")
async def admin_invoices(status_: str | None = None, claims: dict = Depends(current_claims)) -> list[dict]:
    async with user_tx(claims) as conn:
        await staff.require(conn, "billing.view")
    async with billing_tx() as conn:
        rows = await conn.fetch(
            """select i.id, i.tenant_id, t.name as tenant_name, i.description, i.amount_cents, i.due_date, i.status,
                      i.billing_type, i.invoice_url, i.paid_at, i.provider,
                      coalesce(rf.done, 0) as refunded_cents, coalesce(rf.pending, false) as refund_in_progress
               from billing.invoices i join platform.tenants t on t.id = i.tenant_id
                 left join lateral (select sum(r.amount_cents) filter (where r.status = 'done')::bigint as done,
                                           bool_or(r.status = 'pending') as pending
                                    from billing.refunds r where r.invoice_id = i.id) rf on true
               where $1::text is null or i.status = $1 order by i.due_date desc limit 500""", status_)
    return [{**{k: v for k, v in dict(r).items() if not k.endswith("_cents")}, "amount": to_reais(r["amount_cents"]),
             "refunded": to_reais(r["refunded_cents"])} for r in rows]


class LinkIn(BillingInfo):
    pass


@router.post("/admin/tenants/{tenant_id}/billing/link")
async def admin_link(tenant_id: UUID, body: LinkIn, claims: dict = Depends(current_claims)) -> dict:
    """Financeiro da Tavat liga ao Asaas a assinatura negociada (plano, vidas e preço já gravados no backoffice)."""
    async with user_tx(claims) as conn:
        await staff.require(conn, "subscriptions.edit")
    async with billing_tx() as conn:
        sub = await conn.fetchrow(
            """select s.seats, s.price_per_employee_cents as negotiated_cents, p.*
               from billing.subscriptions s join billing.plans p on p.id = s.plan_id
               where s.tenant_id = $1 and s.status <> 'cancelled'""", tenant_id)
    if sub is None or sub["kind"] not in ("paid", "enterprise"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Defina antes um plano pago para a empresa")
    if not sub["seats"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Defina as vidas contratadas antes de cobrar")
    out = await activate_paid(tenant_id, sub, sub["seats"], body, sub["negotiated_cents"], actor=claims["sub"])
    async with billing_tx() as conn:
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'SUBSCRIPTION_LINKED_BY_TAVAT', 'billing.subscriptions', $1, $3)""",
            tenant_id, claims["sub"], out)
    return out
