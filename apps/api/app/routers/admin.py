"""Backoffice da Tavat (acesso 4): empresas, assinaturas, cadastros e profissionais.

Sem acesso aos dados pessoais dos colaboradores das empresas (plano, seção 2): as listagens
usam funções agregadas do banco, e nada aqui consulta workforce/scheduling diretamente.
"""

import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Literal

import asyncpg
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from .. import cpf as cpf_util
from .. import signups
from .. import staff as staff_perms
from ..auth import current_claims
from ..config import get_settings
from ..db import system_tx, user_tx
from ..financial.money import to_cents
from .auth import hash_code

router = APIRouter(prefix="/admin", tags=["admin"])


async def _require(conn, permission: str = "view") -> str:
    """Equipe Tavat com a permissão pedida (mapa em app/staff.py)."""
    return await staff_perms.require(conn, permission)


def _plain(rows) -> list[dict]:
    out = []
    for r in rows:
        d = dict(r)
        for k, v in d.items():
            if hasattr(v, "is_finite"):      # Decimal
                d[k] = float(v)
        out.append(d)
    return out


@router.get("/me")
async def admin_me(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        role = await staff_perms.require(conn, allow_aal1=True)
        label = await conn.fetchval("select label from identity.platform_roles where role = $1", role)
    required = get_settings().staff_require_2fa
    return {"user_id": claims["sub"], "role": role, "role_label": label, "permissions": staff_perms.permissions_of(role),
            "mfa": {"required": required, "aal": claims.get("aal", "aal1"),
                    "ok": (not required) or claims.get("aal") == "aal2"}}


@router.get("/overview")
async def overview(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        out = _plain([await conn.fetchrow("select * from platform.admin_overview()")])[0]
    async with system_tx() as conn:   # a fila de verificação não é lida com o login (sem política de RLS)
        out["pending_verifications"] = await conn.fetchval(
            "select count(*)::int from verification.cases where status = 'pending'")
    return out


@router.get("/plans")
async def plans(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        rows = await conn.fetch(
            """select p.*, p.price_per_employee_cents / 100.0 as price_per_employee,
                      p.min_monthly_cents / 100.0 as min_monthly,
                      (select count(*)::int from billing.subscriptions s
                        where s.plan_id = p.id and s.status <> 'cancelled') as tenants
               from billing.plans p order by p.sort, p.name""")
        return _plain(rows)


class PlanIn(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    name: str = Field(min_length=2, max_length=60)
    kind: Literal["trial", "poc", "paid", "enterprise"]
    description: str | None = Field(None, max_length=500)
    price_per_employee: float | None = Field(None, ge=0)
    min_monthly: float = Field(0, ge=0)
    max_employees: int | None = Field(None, gt=0)
    duration_hours: int | None = Field(None, gt=0, le=24 * 365)
    contact_sales: bool = False
    public: bool = True
    active: bool = True
    sort: int = Field(100, ge=0, le=1000)
    features: dict = Field(default_factory=dict)


def _plan_cents(d: dict) -> dict:
    """O formulário manda reais; o banco guarda centavos (ADR-005). Mantém a ordem das colunas."""
    return {**d, "price_per_employee": to_cents(d["price_per_employee"]), "min_monthly": to_cents(d["min_monthly"])}


@router.post("/plans", status_code=201)
async def create_plan(body: PlanIn, claims: dict = Depends(current_claims)):
    if body.kind in ("trial", "poc") and not body.duration_hours:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Demonstração e POC precisam de validade (horas)")
    async with user_tx(claims) as conn:
        await _require(conn, "plans.edit")
        try:
            await conn.execute(
                """insert into billing.plans (id, name, kind, description, price_per_employee_cents, min_monthly_cents,
                     max_employees, duration_hours, contact_sales, public, active, sort, features)
                   values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)""",
                *_plan_cents(body.model_dump()).values())
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um plano com esse código") from exc
    return {"id": body.id}


@router.put("/plans/{plan_id}")
async def update_plan(plan_id: str, body: PlanIn, claims: dict = Depends(current_claims)):
    if body.kind in ("trial", "poc") and not body.duration_hours:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Demonstração e POC precisam de validade (horas)")
    d = _plan_cents(body.model_dump())
    d.pop("id")
    async with user_tx(claims) as conn:
        await _require(conn, "plans.edit")
        r = await conn.execute(
            """update billing.plans set name = $2, kind = $3, description = $4, price_per_employee_cents = $5,
                 min_monthly_cents = $6, max_employees = $7, duration_hours = $8, contact_sales = $9, public = $10, active = $11, sort = $12,
                 features = $13 where id = $1""", plan_id, *d.values())
    if r.endswith(" 0"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plano não encontrado")
    return {"ok": True}


@router.get("/tenants")
async def tenants(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        return _plain(await conn.fetch("select * from platform.admin_tenants()"))


class NewTenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    cnpj: str
    legal_name: str | None = None
    city: str | None = None
    state: str | None = Field(None, min_length=2, max_length=2)
    admin_cpf: str
    admin_name: str = Field(min_length=3)
    admin_phone: str | None = None
    plan_id: str = "starter"
    seats: int = Field(0, ge=0)
    trial_days: int = Field(0, ge=0, le=180)   # teste extra para planos pagos (dias)
    lead_source: str | None = Field(None, max_length=60)


@router.post("/tenants", status_code=201)
async def create_tenant(body: NewTenantIn, claims: dict = Depends(current_claims)):
    """Cria empresa + CNPJ + administrador. Se o CPF ainda não tem conta, gera código de primeiro acesso."""
    s = get_settings()
    async with user_tx(claims) as conn:
        creator_role = await _require(conn, "tenants.create")
    cpf = cpf_util.normalize(body.admin_cpf)
    if not cpf_util.is_valid(cpf):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CPF do administrador inválido")
    if not signups.cnpj_ok(body.cnpj):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CNPJ inválido")
    async with system_tx() as conn:
        result = await signups.materialize(conn, {
            "kind": "company", "full_name": body.admin_name,
            "data": {"emp": body.name, "cnpj": signups.digits(body.cnpj),
                     "end": ", ".join(x for x in (body.city, body.state) if x) or "Matriz"},
        }, None)
        tenant_id = UUID(result["tenant_id"])
        if body.legal_name:
            await conn.execute("update organization.companies set legal_name = $2 where tenant_id = $1",
                               tenant_id, body.legal_name)
        plan = await conn.fetchrow("select * from billing.plans where id = $1", body.plan_id)
        if plan is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Plano não encontrado")
        await conn.execute(
            """update billing.subscriptions set plan_id = $2, seats = $3, notes = 'Criada pelo backoffice',
                 status = case when $4::int is not null or $5 > 0 then 'trial' else 'active' end,
                 ends_at = case when $4::int is not null then now() + make_interval(hours => $4) end,
                 trial_ends_at = case when $4::int is not null then (now() + make_interval(hours => $4))::date
                                      when $5 > 0 then current_date + $5 end
               where tenant_id = $1 and status <> 'cancelled'""",
            tenant_id, body.plan_id, body.seats, plan["duration_hours"], body.trial_days)
        # Funil: a etapa sai do tipo de plano; quem vende fica como responsável pela conta.
        await conn.execute(
            """update platform.tenants set sales_stage = $2, lead_source = $3,
                 account_manager_id = case when $4 then $5::uuid end where id = $1""",
            tenant_id, {"trial": "demo", "poc": "poc"}.get(plan["kind"], "customer"), body.lead_source,
            creator_role in ("account_manager", "sales"), claims["sub"])
        user_id = await conn.fetchval("select user_id from identity.user_profiles where cpf = $1", cpf)
        out = {"tenant_id": str(tenant_id)}
        if user_id:
            await conn.execute(
                "insert into identity.memberships (tenant_id, user_id, role) values ($1, $2, 'tenant_admin')",
                tenant_id, user_id)
            out["admin"] = "existing_account"
        else:
            signup_id = await conn.fetchval(
                """insert into platform.signups (kind, cpf, full_name, phone, data)
                   values ('company', $1, $2, $3, $4) returning id""",
                cpf, body.admin_name, signups.digits(body.admin_phone) or None,
                {"tenant_id": str(tenant_id), "origem": "backoffice"})
            code = f"{secrets.randbelow(1_000_000):06d}"
            await conn.execute(
                "insert into identity.activation_codes (signup_id, code_hash, expires_at, created_by) values ($1, $2, $3, $4::uuid)",
                signup_id, hash_code(str(signup_id), code),
                datetime.now(timezone.utc) + timedelta(hours=s.activation_code_ttl_hours), claims["sub"])
            out["admin"] = "activation_code"
            out["code"] = code          # o backoffice entrega ao cliente (etapa 2: WhatsApp)
        await conn.execute(
            "insert into audit.events (tenant_id, actor_id, action, entity, entity_id) values ($1, $2::uuid, 'TENANT_CREATED_BY_TAVAT', 'platform.tenants', $1)",
            tenant_id, claims["sub"])
    return out


SalesStage = Literal["lead", "demo", "poc", "proposal", "customer", "lost"]


class TenantPatch(BaseModel):
    status: Literal["active", "suspended"] | None = None
    name: str | None = Field(None, min_length=2, max_length=120)
    # Comercial: carteira e funil. Mandar account_manager_id vazio ("") tira o responsável.
    account_manager_id: UUID | Literal[""] | None = None
    sales_stage: SalesStage | None = None
    lead_source: str | None = Field(None, max_length=60)
    lost_reason: str | None = Field(None, max_length=300)


@router.patch("/tenants/{tenant_id}")
async def patch_tenant(tenant_id: UUID, body: TenantPatch, claims: dict = Depends(current_claims)):
    sent = body.model_dump(exclude_unset=True)
    if not sent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Nada para alterar")
    if body.sales_stage == "lost" and not body.lost_reason:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Diga o motivo da perda")
    async with user_tx(claims) as conn:
        if {"status", "name"} & sent.keys():
            await _require(conn, "tenants.status")
        if {"account_manager_id", "sales_stage", "lead_source", "lost_reason"} & sent.keys():
            await _require(conn, "tenants.sales")
        am = sent.get("account_manager_id")
        if am:
            if not await conn.fetchval("select true from identity.platform_admins where user_id = $1 and active", am):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "O responsável precisa ser da equipe Tavat")
    async with system_tx() as conn:
        r = await conn.execute(
            """update platform.tenants set
                 status = coalesce($2, status), name = coalesce($3, name),
                 account_manager_id = case when $4 then $5::uuid else account_manager_id end,
                 stage_changed_at = case when $6::text is not null and $6 <> sales_stage then now() else stage_changed_at end,
                 sales_stage = coalesce($6, sales_stage),
                 lead_source = case when $7 then $8 else lead_source end,
                 lost_reason = case when $6 is not null and $6 <> 'lost' then null when $9 then $10 else lost_reason end
               where id = $1""",
            tenant_id, body.status, body.name,
            "account_manager_id" in sent, (str(am) if am else None),
            body.sales_stage, "lead_source" in sent, body.lead_source, "lost_reason" in sent, body.lost_reason)
        if r.endswith(" 0"):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Empresa não encontrada")
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'TENANT_UPDATED_BY_TAVAT', 'platform.tenants', $1, $3)""",
            tenant_id, claims["sub"], {k: (str(v) if isinstance(v, UUID) else v) for k, v in sent.items()})
    return {"ok": True}


class TenantMarketplaceIn(BaseModel):
    # percentual da reserva paga sobre a diária para este cliente; null volta ao padrão da plataforma
    reserve_fee_pct: float | None = Field(None, ge=0, le=100)


@router.get("/tenants/{tenant_id}/marketplace")
async def get_tenant_marketplace(tenant_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn, "subscriptions.edit")
    async with system_tx() as conn:
        a = await conn.fetchrow("select activated_at, deactivated_at, reserve_fee_pct from marketplace.activations "
                                "where tenant_id = $1", tenant_id)
        default = await conn.fetchval("select reserve_fee_pct from marketplace.rules")
    return {"active": bool(a and a["deactivated_at"] is None), "activated": a is not None,
            "reserve_fee_pct": float(a["reserve_fee_pct"]) if a and a["reserve_fee_pct"] is not None else None,
            "default_reserve_fee_pct": float(default)}


@router.put("/tenants/{tenant_id}/marketplace")
async def put_tenant_marketplace(tenant_id: UUID, body: TenantMarketplaceIn, claims: dict = Depends(current_claims)):
    """Percentual da reserva paga por cliente (decidido: 20%, configurável por cliente)."""
    async with user_tx(claims) as conn:
        await _require(conn, "subscriptions.edit")
    async with system_tx() as conn:
        r = await conn.execute("update marketplace.activations set reserve_fee_pct = $2 where tenant_id = $1",
                               tenant_id, body.reserve_fee_pct)
        if r.endswith(" 0"):
            raise HTTPException(status.HTTP_409_CONFLICT, "Esta empresa ainda não ativou o marketplace")
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'MARKETPLACE_RESERVE_FEE_SET', 'marketplace.activations', $1, $3)""",
            tenant_id, claims["sub"], {"reserve_fee_pct": body.reserve_fee_pct})
    return {"ok": True}


class SubscriptionIn(BaseModel):
    plan_id: str
    status: Literal["pending", "trial", "active", "past_due", "cancelled"]
    seats: int = Field(ge=0)
    price_per_employee: float | None = Field(None, ge=0)
    trial_ends_at: date | None = None
    ends_at: datetime | None = None          # fim da demonstração/POC (prorrogar = mandar uma data nova)
    notes: str | None = Field(None, max_length=500)


@router.put("/tenants/{tenant_id}/subscription")
async def put_subscription(tenant_id: UUID, body: SubscriptionIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn, "subscriptions.edit")
        current = await conn.fetchval(
            "select id from billing.subscriptions where tenant_id = $1 and status <> 'cancelled'", tenant_id)
        if current:
            await conn.execute(
                """update billing.subscriptions set plan_id = $2, status = $3, seats = $4, price_per_employee_cents = $5,
                     trial_ends_at = $6, notes = $7, ends_at = $8,
                     cancelled_at = case when $3 = 'cancelled' then current_date end,
                     -- carência numa data só (ADR-011): a mesma regra do webhook
                     past_due_since = case when $3 = 'past_due' then coalesce(past_due_since, now()) end,
                     grace_until = case when $3 = 'past_due' then coalesce(grace_until, now() + make_interval(days => $9)) end
                   where id = $1""",
                current, body.plan_id, body.status, body.seats, to_cents(body.price_per_employee), body.trial_ends_at, body.notes,
                body.ends_at, get_settings().billing_grace_days)
        else:
            await conn.execute(
                """insert into billing.subscriptions (tenant_id, plan_id, status, seats, price_per_employee_cents, trial_ends_at,
                     notes, ends_at, past_due_since, grace_until)
                   values ($1, $2, $3, $4, $5, $6, $7, $8, case when $3 = 'past_due' then now() end,
                           case when $3 = 'past_due' then now() + make_interval(days => $9) end)""",
                tenant_id, body.plan_id, body.status, body.seats, to_cents(body.price_per_employee), body.trial_ends_at, body.notes,
                body.ends_at, get_settings().billing_grace_days)
    return {"ok": True}


@router.get("/signups")
async def list_signups(status_: str = "pending", claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn, "signups.view")
        return [dict(r) for r in await conn.fetch("select * from platform.admin_signups($1)", status_)]


@router.get("/professionals")
async def list_professionals(status_: str | None = None, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn, "professionals.manage")
        return _plain(await conn.fetch("select * from platform.admin_professionals($1)", status_))


class ProStatusIn(BaseModel):
    status: Literal["active", "paused", "blocked"]


@router.post("/professionals/{user_id}/status")
async def professional_status(user_id: UUID, body: ProStatusIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn, "professionals.manage")
        await conn.execute("select platform.admin_set_professional_status($1, $2)", user_id, body.status)
    return {"ok": True}


@router.get("/activity")
async def activity(limit: int = 30, tenant_id: UUID | None = None, claims: dict = Depends(current_claims)):
    """Atividade recente agrupada, sem dados pessoais (ver migração 8)."""
    async with user_tx(claims) as conn:
        await _require(conn)
        return _plain(await conn.fetch("select * from platform.admin_activity($1, $2)", limit, tenant_id))


@router.get("/opportunities")
async def opportunities(status_: str | None = None, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        return _plain(await conn.fetch("select * from platform.admin_opportunities($1)", status_))


@router.get("/staff")
async def staff(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        return [dict(r) for r in await conn.fetch("select * from platform.admin_staff()")]


class ExtendIn(BaseModel):
    hours: int = Field(gt=0, le=24 * 90)


@router.post("/tenants/{tenant_id}/extend")
async def extend(tenant_id: UUID, body: ExtendIn, claims: dict = Depends(current_claims)):
    """Prorroga a demonstração/POC: o prazo conta a partir de agora ou do fim atual, o que for maior."""
    async with user_tx(claims) as conn:
        await _require(conn, "demos.extend")
    async with system_tx() as conn:
        ends_at = await conn.fetchval(
            """update billing.subscriptions
                  set ends_at = greatest(now(), coalesce(ends_at, now())) + make_interval(hours => $2),
                      notes = left(concat_ws(' · ', notes, 'prorrogada +' || $2 || 'h'), 500)
                where tenant_id = $1 and status <> 'cancelled' and ends_at is not null
            returning ends_at""", tenant_id, body.hours)
    if ends_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Essa empresa não tem demonstração ou POC com prazo")
    return {"ends_at": ends_at}


# ---------------------------------------------------------------- equipe Tavat
@router.get("/roles")
async def roles(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        rows = await conn.fetch("select role, label, description from identity.platform_roles order by sort")
    return [dict(r) | {"permissions": staff_perms.permissions_of(r["role"])} for r in rows]


StaffRole = Literal["owner", "it", "account_manager", "sales", "cs", "verification", "finance", "readonly"]


class StaffInviteIn(BaseModel):
    cpf: str
    full_name: str = Field(min_length=3, max_length=120)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    phone: str | None = Field(None, max_length=20)
    role: StaffRole


@router.post("/staff", status_code=201)
async def invite_staff(body: StaffInviteIn, claims: dict = Depends(current_claims)):
    """Inclui alguém na equipe Tavat. Sem conta ainda: cria a conta e um código de primeiro acesso (72 h)."""
    from .. import gotrue, notify
    s = get_settings()
    async with user_tx(claims) as conn:
        await _require(conn, "staff.manage")
    cpf = cpf_util.normalize(body.cpf)
    if not cpf_util.is_valid(cpf):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CPF inválido")
    out: dict = {}
    async with system_tx() as conn:
        user_id = await conn.fetchval("select user_id from identity.user_profiles where cpf = $1", cpf)
        if user_id is None:
            user_id = await gotrue.admin_create_user(cpf_util.login_email(cpf, s.login_email_domain),
                                                     secrets.token_urlsafe(24), body.full_name)
            await conn.execute(
                "insert into identity.user_profiles (user_id, cpf, full_name, phone, email) values ($1, $2, $3, $4, $5)",
                user_id, cpf, body.full_name, signups.digits(body.phone) or None, body.email)
            out["account"] = "created"
        else:
            await conn.execute("update identity.user_profiles set email = coalesce(email, $2) where user_id = $1",
                               user_id, body.email)
            out["account"] = "existing"
        if await conn.fetchval("select active from identity.platform_admins where user_id = $1", user_id):
            raise HTTPException(status.HTTP_409_CONFLICT, "Essa pessoa já está na equipe Tavat")
        await conn.execute(
            """insert into identity.platform_admins (user_id, role, invited_by) values ($1, $2, $3::uuid)
               on conflict (user_id) do update set role = excluded.role, active = true, updated_at = now(),
                 invited_by = excluded.invited_by""",
            user_id, body.role, claims["sub"])
        if out["account"] == "created":
            code = await create_user_code(conn, user_id, "invite", claims["sub"])
            await notify.send_code(conn, user_id, code, "invite")
            out["code"] = code       # mostrado uma vez para quem convidou, como os outros códigos
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ('00000000-0000-0000-0000-000000000000', $1::uuid, 'STAFF_INVITED', 'identity.platform_admins', $2, $3)""",
            claims["sub"], user_id, {"role": body.role})
    out["user_id"] = str(user_id)
    return out


class StaffPatch(BaseModel):
    role: StaffRole | None = None
    active: bool | None = None


@router.patch("/staff/{user_id}")
async def update_staff(user_id: UUID, body: StaffPatch, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn, "staff.manage")
    if str(user_id) == claims["sub"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Peça a outro owner para mudar o seu próprio acesso")
    async with system_tx() as conn:
        cur = await conn.fetchrow("select role, active from identity.platform_admins where user_id = $1 for update", user_id)
        if cur is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Pessoa não está na equipe Tavat")
        role = body.role or cur["role"]
        active = cur["active"] if body.active is None else body.active
        if cur["role"] == "owner" and cur["active"] and (role != "owner" or not active):
            owners = await conn.fetchval("select count(*) from identity.platform_admins where role = 'owner' and active")
            if owners <= 1:
                raise HTTPException(status.HTTP_409_CONFLICT, "A equipe precisa de pelo menos um owner ativo")
        await conn.execute(
            "update identity.platform_admins set role = $2, active = $3, updated_at = now() where user_id = $1",
            user_id, role, active)
        if not active:
            # Sai da carteira das empresas e perde as sessões abertas.
            await conn.execute("update platform.tenants set account_manager_id = null where account_manager_id = $1", user_id)
            from .auth import revoke_sessions
            await revoke_sessions(conn, user_id)
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, old_data, new_data)
               values ('00000000-0000-0000-0000-000000000000', $1::uuid, 'STAFF_UPDATED', 'identity.platform_admins', $2, $3, $4)""",
            claims["sub"], user_id, {"role": cur["role"], "active": cur["active"]}, {"role": role, "active": active})
    return {"ok": True}


async def create_user_code(conn, user_id: UUID, purpose: str, created_by: str | None) -> str:
    """Código de 6 dígitos ligado à conta (convite ou esqueci a senha). Invalida os anteriores da conta."""
    s = get_settings()
    code = f"{secrets.randbelow(1_000_000):06d}"
    await conn.execute("update identity.activation_codes set used_at = now() where user_id = $1 and used_at is null",
                       user_id)
    await conn.execute(
        """insert into identity.activation_codes (user_id, purpose, code_hash, expires_at, created_by)
           values ($1, $2, $3, $4, $5::uuid)""",
        user_id, purpose, hash_code(str(user_id), code),
        datetime.now(timezone.utc) + timedelta(hours=1 if purpose == "reset" else s.activation_code_ttl_hours),
        created_by)
    return code


@router.post("/staff/{user_id}/reset-2fa")
async def staff_reset_2fa(user_id: UUID, claims: dict = Depends(current_claims)):
    """Para quem perdeu o celular: apaga os fatores e encerra as sessões. A pessoa ativa de novo no próximo login."""
    from .. import gotrue
    from .auth import revoke_sessions
    async with user_tx(claims) as conn:
        await _require(conn, "staff.manage")
    if str(user_id) == claims["sub"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Peça a outro owner para redefinir a sua verificação")
    async with system_tx() as conn:
        if not await conn.fetchval("select 1 from identity.platform_admins where user_id = $1", user_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Pessoa não é da equipe Tavat")
        for f in await gotrue.admin_list_factors(str(user_id)):
            await gotrue.admin_delete_factor(str(user_id), f["id"])
        await revoke_sessions(conn, user_id)
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id)
               values ('00000000-0000-0000-0000-000000000000', $1::uuid, 'MFA_RESET_BY_OWNER', 'auth.users', $2)""",
            claims["sub"], user_id)
    return {"ok": True}
