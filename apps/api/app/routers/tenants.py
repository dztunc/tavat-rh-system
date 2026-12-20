import asyncpg
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status

from .. import notify
from ..auth import current_claims
from ..config import get_settings
from ..db import system_tx, user_tx
from ..importer import parse_employees_csv, upsert_employees
from .auth import hash_code

router = APIRouter(tags=["tenants"])

HR_ROLES = ["tenant_admin", "hr"]
MAX_CSV_BYTES = 10 * 1024 * 1024


async def _require_role(conn, tenant_id: UUID, roles: list[str]) -> None:
    if not await conn.fetchval("select identity.has_role($1, $2)", tenant_id, roles):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta empresa")


@router.get("/me")
async def me(claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        profile = await conn.fetchrow(
            "select user_id, cpf, full_name from identity.user_profiles where user_id = $1::uuid", claims["sub"])
        memberships = await conn.fetch(
            """select t.id as tenant_id, t.name as tenant_name, t.slug, m.role
               from identity.memberships m join platform.tenants t on t.id = m.tenant_id
               where m.user_id = $1::uuid and m.active and t.status = 'active'
               order by t.name""",
            claims["sub"],
        )
        platform_role = await conn.fetchval(
            "select role from identity.platform_admins where user_id = $1::uuid and active", claims["sub"])
        professional = await conn.fetchval(
            "select status from professionals.profiles where user_id = $1::uuid", claims["sub"])
        from .legal import pending_for
        pending_legal = await pending_for(conn, claims["sub"])
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Perfil não encontrado")
    return {"profile": dict(profile), "memberships": [dict(m) for m in memberships],
            "platform_role": platform_role, "professional_status": professional, "pending_legal": pending_legal}


@router.get("/tenants/{tenant_id}/org")
async def org_tree(tenant_id: UUID, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        companies = await conn.fetch(
            "select id, legal_name, trade_name, cnpj from organization.companies where tenant_id = $1 order by legal_name",
            tenant_id)
        branches = await conn.fetch(
            "select id, company_id, name, city, state from organization.branches where tenant_id = $1 order by name",
            tenant_id)
        departments = await conn.fetch(
            "select id, branch_id, name from organization.departments where tenant_id = $1 order by name", tenant_id)
        teams = await conn.fetch(
            """select t.id, t.department_id, t.name,
                      (select count(*) from workforce.employees e
                        where e.tenant_id = t.tenant_id and e.team_id = t.id and e.status = 'active') as employees
               from organization.teams t where t.tenant_id = $1 order by t.name""",
            tenant_id)
    return {
        "companies": [dict(r) for r in companies],
        "branches": [dict(r) for r in branches],
        "departments": [dict(r) for r in departments],
        "teams": [dict(r) for r in teams],
    }


@router.get("/tenants/{tenant_id}/employees")
async def list_employees(
    tenant_id: UUID,
    q: str | None = None,
    team_id: UUID | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    claims: dict = Depends(current_claims),
) -> dict:
    where = ["e.tenant_id = $1"]
    args: list = [tenant_id]
    if q:
        args.append(f"%{q.strip()}%")
        where.append(f"(e.full_name ilike ${len(args)} or e.cpf like ${len(args)} or e.registration ilike ${len(args)})")
    if team_id:
        args.append(team_id)
        where.append(f"e.team_id = ${len(args)}")
    sql_where = " and ".join(where)
    async with user_tx(claims) as conn:
        total = await conn.fetchval(f"select count(*) from workforce.employees e where {sql_where}", *args)
        rows = await conn.fetch(
            f"""select e.id, e.cpf, e.full_name, e.email, e.phone, e.registration, e.job_title,
                       e.team_id, t.name as team_name, e.status, e.admission_date,
                       (e.user_id is not null) as has_access
                from workforce.employees e
                left join organization.teams t on t.tenant_id = e.tenant_id and t.id = e.team_id
                where {sql_where}
                order by e.full_name
                limit {limit} offset {offset}""",
            *args,
        )
    return {"total": total, "items": [dict(r) for r in rows]}


@router.post("/tenants/{tenant_id}/employees/import")
async def import_employees(
    tenant_id: UUID,
    file: UploadFile = File(...),
    dry_run: bool = False,
    claims: dict = Depends(current_claims),
) -> dict:
    raw = await file.read(MAX_CSV_BYTES + 1)
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Arquivo maior que 10 MB")
    rows, errors = parse_employees_csv(raw)
    async with user_tx(claims) as conn:
        await _require_role(conn, tenant_id, HR_ROLES)
        if errors:
            return {"created": 0, "updated": 0, "valid_rows": len(rows), "errors": errors, "dry_run": dry_run}
        try:
            if not dry_run:
                result = await upsert_employees(conn, tenant_id, rows)
                return {**result, "errors": [], "dry_run": False}
            # Simulação completa (inclui resolução de empresa/equipes) desfeita no fim.
            try:
                async with conn.transaction():
                    result = await upsert_employees(conn, tenant_id, rows)
                    raise _Rollback
            except _Rollback:
                pass
        except asyncpg.CheckViolationError as exc:   # limite de pessoas ou validade do plano (banco)
            raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, str(exc.args[0]) if exc.args else
                                "O plano não permite esta importação") from exc
    return {**result, "errors": [], "dry_run": True}


class _Rollback(Exception):
    pass


@router.post("/tenants/{tenant_id}/employees/{employee_id}/activation-code")
async def create_activation_code(tenant_id: UUID, employee_id: UUID, claims: dict = Depends(current_claims)) -> dict:
    """Gera o código de primeiro acesso. Hoje o RH entrega; depois vai por WhatsApp."""
    async with user_tx(claims) as conn:
        await _require_role(conn, tenant_id, HR_ROLES)
        emp = await conn.fetchrow(
            "select full_name, phone, email from workforce.employees where tenant_id = $1 and id = $2 and status <> 'terminated'",
            tenant_id, employee_id)
    if not emp:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Colaborador não encontrado")

    code = f"{secrets.randbelow(10**6):06d}"
    expires_at = datetime.now(timezone.utc) + timedelta(hours=get_settings().activation_code_ttl_hours)
    async with system_tx() as conn:
        # Um código ativo por colaborador: invalida os anteriores.
        await conn.execute(
            "update identity.activation_codes set used_at = now() where tenant_id = $1 and employee_id = $2 and used_at is null",
            tenant_id, employee_id)
        await conn.execute(
            """insert into identity.activation_codes (tenant_id, employee_id, code_hash, expires_at, created_by)
               values ($1, $2, $3, $4, $5::uuid)""",
            tenant_id, employee_id, hash_code(str(employee_id), code), expires_at, claims["sub"])
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id)
               values ($1, $2::uuid, 'ACTIVATION_CODE_CREATED', 'workforce.employees', $3)""",
            tenant_id, claims["sub"], employee_id)
        # Também vai direto para o colaborador (WhatsApp ou e-mail), quando houver contato.
        sent_to = await notify.send_code_to(conn, code=code, purpose="activation", phone=emp["phone"],
                                            email=emp["email"], name=emp["full_name"], tenant_id=tenant_id)
    return {"code": code, "expires_at": expires_at.isoformat(), "sent_to": sent_to}
