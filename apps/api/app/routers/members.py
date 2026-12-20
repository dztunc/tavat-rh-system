"""Usuários e papéis de cada empresa, e o ciclo de vida do colaborador.

Quem gerencia: admin da empresa e TI da empresa. Regras:
- ninguém muda o próprio papel nem se desativa;
- só um admin dá ou tira o papel de admin (a TI não);
- a empresa precisa ter pelo menos um admin ativo.
"""

import secrets
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from .. import cpf as cpf_util
from .. import gotrue, notify, signups
from ..auth import current_claims
from ..config import get_settings
from ..db import system_tx, user_tx

router = APIRouter(tags=["members"])

Role = Literal["tenant_admin", "hr", "manager", "it", "finance", "buyer", "viewer", "employee"]
MANAGERS = ["tenant_admin", "it"]
ROLE_LABEL = {"tenant_admin": "Admin da empresa", "hr": "RH", "manager": "Gerente", "it": "TI", "finance": "Financeiro",
              "buyer": "Comprador do marketplace", "viewer": "Leitura", "employee": "Colaborador"}


async def _my_role(conn, tenant_id: UUID) -> str | None:
    return await conn.fetchval(
        """select m.role from identity.memberships m join platform.tenants t on t.id = m.tenant_id and t.status = 'active'
           where m.tenant_id = $1 and m.user_id = (select auth.uid()) and m.active""", tenant_id)


async def _require_manager(conn, tenant_id: UUID) -> str:
    role = await _my_role(conn, tenant_id)
    if role not in MANAGERS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só o admin ou a TI da empresa gerenciam usuários")
    return role


def _check_admin_rule(my_role: str, old_role: str | None, new_role: str | None) -> None:
    if my_role != "tenant_admin" and "tenant_admin" in (old_role, new_role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só um admin da empresa dá ou tira o papel de admin")


async def _scopes(conn, tenant_id: UUID, membership_id: UUID, role: str, team_ids: list[UUID] | None,
                  branch_ids: list[UUID] | None) -> None:
    """Alcance só vale para gerente. Equipes e unidades precisam ser da mesma empresa (a FK composta garante)."""
    if role != "manager":
        team_ids, branch_ids = [], []
    if team_ids is not None:
        await conn.execute("delete from identity.management_scopes where tenant_id = $1 and membership_id = $2",
                           tenant_id, membership_id)
        for t in team_ids:
            await conn.execute("insert into identity.management_scopes (tenant_id, membership_id, team_id) values ($1, $2, $3)",
                               tenant_id, membership_id, t)
    if branch_ids is not None:
        await conn.execute("delete from identity.branch_scopes where tenant_id = $1 and membership_id = $2",
                           tenant_id, membership_id)
        for b in branch_ids:
            await conn.execute("insert into identity.branch_scopes (tenant_id, membership_id, branch_id) values ($1, $2, $3)",
                               tenant_id, membership_id, b)


async def _audit(conn, tenant_id, actor, action, entity_id, new=None, old=None):
    await conn.execute(
        """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, old_data, new_data)
           values ($1, $2::uuid, $3, 'identity.memberships', $4, $5, $6)""", tenant_id, actor, action, entity_id, old, new)


@router.get("/tenants/{tenant_id}/members")
async def list_members(tenant_id: UUID, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        role = await _my_role(conn, tenant_id)
        if role not in ("tenant_admin", "it", "hr"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para ver os usuários")
        rows = await conn.fetch("select * from identity.tenant_members($1)", tenant_id)
    return {"my_role": role, "can_manage": role in MANAGERS, "roles": ROLE_LABEL,
            "items": [dict(r) | {"role_label": ROLE_LABEL.get(r["role"], r["role"])} for r in rows]}


class InviteIn(BaseModel):
    cpf: str
    full_name: str = Field(min_length=3, max_length=120)
    phone: str | None = Field(None, max_length=20)
    email: str | None = Field(None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    role: Role
    team_ids: list[UUID] = []
    branch_ids: list[UUID] = []


@router.post("/tenants/{tenant_id}/members", status_code=201)
async def invite(tenant_id: UUID, body: InviteIn, claims: dict = Depends(current_claims)) -> dict:
    """Dá acesso a alguém. Já tem conta Tavat (pelo CPF): o acesso aparece no próximo login.
    Não tem: cria a conta e manda um código de primeiro acesso por WhatsApp ou e-mail."""
    from .admin import create_user_code
    s = get_settings()
    cpf = cpf_util.normalize(body.cpf)
    if not cpf_util.is_valid(cpf):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CPF inválido")
    async with user_tx(claims) as conn:
        my_role = await _require_manager(conn, tenant_id)
    _check_admin_rule(my_role, None, body.role)
    out: dict = {}
    async with system_tx() as conn:
        user_id = await conn.fetchval("select user_id from identity.user_profiles where cpf = $1", cpf)
        created = user_id is None
        if created:
            if not (body.phone or body.email):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    "Informe celular ou e-mail para enviarmos o código de primeiro acesso")
            user_id = await gotrue.admin_create_user(cpf_util.login_email(cpf, s.login_email_domain),
                                                     secrets.token_urlsafe(24), body.full_name)
            await conn.execute(
                "insert into identity.user_profiles (user_id, cpf, full_name, phone, email) values ($1, $2, $3, $4, $5)",
                user_id, cpf, body.full_name, signups.digits(body.phone) or None, body.email)
        existing = await conn.fetchrow("select id, active from identity.memberships where tenant_id = $1 and user_id = $2",
                                       tenant_id, user_id)
        if existing and existing["active"]:
            raise HTTPException(status.HTTP_409_CONFLICT, "Essa pessoa já tem acesso a esta empresa. Mude o papel na lista.")
        mid = await conn.fetchval(
            """insert into identity.memberships (tenant_id, user_id, role, invited_by) values ($1, $2, $3, $4::uuid)
               on conflict (tenant_id, user_id) do update set role = excluded.role, active = true,
                 invited_by = excluded.invited_by, updated_at = now()
               returning id""", tenant_id, user_id, body.role, claims["sub"])
        await _scopes(conn, tenant_id, mid, body.role, body.team_ids, body.branch_ids)
        # Colaborador com o mesmo CPF passa a apontar para a conta.
        await conn.execute("update workforce.employees set user_id = $3 where tenant_id = $1 and cpf = $2 and user_id is null",
                           tenant_id, cpf, user_id)
        if created:
            code = await create_user_code(conn, user_id, "invite", claims["sub"])
            out["sent_to"] = await notify.send_code(conn, user_id, code, "invite")
            out["code"] = code        # mostrado uma vez a quem convidou, como no código do RH
        await _audit(conn, tenant_id, claims["sub"], "MEMBER_INVITED", mid, {"role": body.role})
    return out | {"membership_id": str(mid), "account": "created" if created else "existing"}


class MemberPatch(BaseModel):
    role: Role | None = None
    active: bool | None = None
    team_ids: list[UUID] | None = None
    branch_ids: list[UUID] | None = None


@router.patch("/tenants/{tenant_id}/members/{membership_id}")
async def update_member(tenant_id: UUID, membership_id: UUID, body: MemberPatch,
                        claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        my_role = await _require_manager(conn, tenant_id)
    async with system_tx() as conn:
        cur = await conn.fetchrow(
            "select user_id, role, active from identity.memberships where tenant_id = $1 and id = $2 for update",
            tenant_id, membership_id)
        if cur is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado nesta empresa")
        if str(cur["user_id"]) == claims["sub"] and (body.role not in (None, cur["role"]) or body.active is False):
            raise HTTPException(status.HTTP_409_CONFLICT, "Peça a outro admin para mudar o seu próprio acesso")
        role = body.role or cur["role"]
        active = cur["active"] if body.active is None else body.active
        _check_admin_rule(my_role, cur["role"], role if role != cur["role"] else None)
        if cur["role"] == "tenant_admin" and cur["active"] and (role != "tenant_admin" or not active):
            admins = await conn.fetchval(
                "select count(*) from identity.memberships where tenant_id = $1 and role = 'tenant_admin' and active", tenant_id)
            if admins <= 1:
                raise HTTPException(status.HTTP_409_CONFLICT, "A empresa precisa de pelo menos um admin ativo")
        await conn.execute("update identity.memberships set role = $3, active = $4, updated_at = now() "
                           "where tenant_id = $1 and id = $2", tenant_id, membership_id, role, active)
        scopes_changed = role != cur["role"] or body.team_ids is not None or body.branch_ids is not None
        if scopes_changed:
            await _scopes(conn, tenant_id, membership_id, role,
                          body.team_ids if body.team_ids is not None else (None if role == "manager" else []),
                          body.branch_ids if body.branch_ids is not None else (None if role == "manager" else []))
        await _audit(conn, tenant_id, claims["sub"], "MEMBER_UPDATED", membership_id,
                     {"role": role, "active": active}, {"role": cur["role"], "active": cur["active"]})
    return {"ok": True}


@router.post("/tenants/{tenant_id}/members/{membership_id}/reset-password")
async def reset_password(tenant_id: UUID, membership_id: UUID, claims: dict = Depends(current_claims)) -> dict:
    """Gera um código para a pessoa criar uma senha nova (vale 1 h) e manda pelo canal dela."""
    from .admin import create_user_code
    async with user_tx(claims) as conn:
        await _require_manager(conn, tenant_id)
    async with system_tx() as conn:
        uid = await conn.fetchval("select user_id from identity.memberships where tenant_id = $1 and id = $2 and active",
                                  tenant_id, membership_id)
        if uid is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado nesta empresa")
        if await conn.fetchval("select true from identity.platform_admins where user_id = $1 and active", uid):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Essa conta é da equipe Tavat: a senha só pelo esqueci a senha")
        code = await create_user_code(conn, uid, "reset", claims["sub"])
        sent_to = await notify.send_code(conn, uid, code, "reset")
        await _audit(conn, tenant_id, claims["sub"], "MEMBER_PASSWORD_RESET", membership_id)
    return {"code": code, "sent_to": sent_to}


# ---------------------------------------------------------------- colaborador
class EmployeePatch(BaseModel):
    full_name: str | None = Field(None, min_length=3, max_length=120)
    email: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=20)
    registration: str | None = Field(None, max_length=40)
    job_title: str | None = Field(None, max_length=80)
    team_id: UUID | None = None
    status: Literal["active", "on_leave"] | None = None


@router.patch("/tenants/{tenant_id}/employees/{employee_id}")
async def update_employee(tenant_id: UUID, employee_id: UUID, body: EmployeePatch,
                          claims: dict = Depends(current_claims)) -> dict:
    sent = body.model_dump(exclude_unset=True)
    if not sent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Nada para alterar")
    if "phone" in sent:
        sent["phone"] = signups.digits(sent["phone"]) or None
    cols = ", ".join(f"{k} = ${i}" for i, k in enumerate(sent, start=3))
    async with user_tx(claims) as conn:   # RLS: só admin e RH alteram colaborador
        r = await conn.execute(
            f"update workforce.employees set {cols}, updated_at = now() "
            "where tenant_id = $1 and id = $2 and status <> 'terminated'", tenant_id, employee_id, *sent.values())
    if r.endswith(" 0"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Colaborador não encontrado ou sem permissão")
    return {"ok": True}


class TerminateIn(BaseModel):
    last_day: date
    reason: str | None = Field(None, max_length=200)


@router.post("/tenants/{tenant_id}/employees/{employee_id}/terminate")
async def terminate(tenant_id: UUID, employee_id: UUID, body: TerminateIn, claims: dict = Depends(current_claims)):
    """Desliga o colaborador: sai das escalas a partir do dia seguinte ao último dia e perde o acesso à empresa."""
    async with user_tx(claims) as conn:
        if not await conn.fetchval("select identity.has_role($1, $2)", tenant_id, ["tenant_admin", "hr"]):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Só admin e RH desligam colaboradores")
        e = await conn.fetchrow("select user_id, status from workforce.employees where tenant_id = $1 and id = $2",
                                tenant_id, employee_id)
        if e is None or e["status"] == "terminated":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Colaborador não encontrado ou já desligado")
        if e["user_id"] and str(e["user_id"]) == claims["sub"]:
            raise HTTPException(status.HTTP_409_CONFLICT, "Você não pode desligar a si mesmo")
        await conn.execute("update workforce.employees set status = 'terminated', updated_at = now() "
                           "where tenant_id = $1 and id = $2", tenant_id, employee_id)
        # Rascunhos de escala deixam de ter turnos dele depois do último dia.
        removed = await conn.fetchval(
            """with d as (delete from scheduling.assignments a using scheduling.schedule_versions v
                          where a.tenant_id = $1 and a.employee_id = $2 and a.work_date > $3
                            and v.id = a.version_id and v.status = 'draft' returning 1)
               select count(*) from d""", tenant_id, employee_id, body.last_day)
    async with system_tx() as conn:
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'EMPLOYEE_TERMINATED', 'workforce.employees', $3, $4)""",
            tenant_id, claims["sub"], employee_id, {"last_day": str(body.last_day), "reason": body.reason})
        if e["user_id"]:
            await conn.execute("update identity.memberships set active = false, updated_at = now() "
                               "where tenant_id = $1 and user_id = $2 and role = 'employee'", tenant_id, e["user_id"])
    return {"ok": True, "draft_shifts_removed": removed}
