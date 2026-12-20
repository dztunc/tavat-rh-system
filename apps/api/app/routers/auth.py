"""Login por CPF + senha e primeiro acesso por código.

O Supabase Auth exige e-mail ou telefone, então cada usuário tem um e-mail técnico
`<cpf>@<login_email_domain>`; a pessoa só digita o CPF.
"""

import hashlib
import hmac

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .. import cpf as cpf_util
from .. import gotrue, signups
from ..auth import current_claims, decode_token
from ..config import get_settings
from ..db import system_tx
from ..ratelimit import hit, limit

router = APIRouter(prefix="/auth", tags=["auth"])

# Força bruta: limite por IP (muitas contas a partir de um lugar) e por CPF (uma conta a partir de muitos lugares).
LOGIN_IP = limit("login-ip", 30, 15 * 60)
ACTIVATE_IP = limit("activate-ip", 15, 15 * 60)
REFRESH_IP = limit("refresh-ip", 120, 5 * 60)
CPF_MAX, CPF_WINDOW = 10, 15 * 60


class LoginIn(BaseModel):
    cpf: str
    password: str = Field(min_length=1, max_length=200)


class RefreshIn(BaseModel):
    refresh_token: str


class ActivateIn(BaseModel):
    cpf: str
    code: str = Field(min_length=4, max_length=20)
    password: str = Field(min_length=8, max_length=200)


def hash_code(employee_id: str, code: str) -> str:
    return hashlib.sha256(f"{employee_id}:{code.strip()}".encode()).hexdigest()


def _clean_cpf(raw: str) -> str:
    value = cpf_util.normalize(raw)
    if not cpf_util.is_valid(value):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CPF inválido")
    return value


@router.post("/login", dependencies=[Depends(LOGIN_IP)])
async def login(body: LoginIn) -> dict:
    cpf = _clean_cpf(body.cpf)
    await hit(f"login-cpf:{cpf}", CPF_MAX, CPF_WINDOW)
    return await with_mfa(await gotrue.password_login(cpf_util.login_email(cpf, get_settings().login_email_domain),
                                                      body.password))


async def with_mfa(session: dict) -> dict:
    """Se a conta tem verificação em duas etapas, a sessão vem no nível aal1 e a tela pede o código."""
    user_id = decode_token(session["access_token"])["sub"]
    async with system_tx() as conn:
        factor = await conn.fetchval(
            """select id from auth.mfa_factors where user_id = $1::uuid and status = 'verified' and factor_type = 'totp'
               order by created_at limit 1""", user_id)
    if factor:
        session |= {"mfa_required": True, "factor_id": str(factor)}
    return session


# ------------------------------------------------------------ verificação em duas etapas (aplicativo autenticador)
_bearer = HTTPBearer(auto_error=False)
MFA_IP = limit("mfa-ip", 30, 15 * 60)


def _token(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Não autenticado")
    return creds.credentials


@router.get("/mfa")
async def mfa_status(claims: dict = Depends(current_claims), token: str = Depends(_token)) -> dict:
    user = await gotrue.get_user(token)
    factors = gotrue.verified_factors(user)
    async with system_tx() as conn:
        staff_role = await conn.fetchval(
            "select role from identity.platform_admins where user_id = $1::uuid and active", claims["sub"])
        admin = await conn.fetchval(
            "select exists(select 1 from identity.memberships where user_id = $1::uuid and active and role = 'tenant_admin')",
            claims["sub"])
    return {"enabled": bool(factors), "aal": claims.get("aal", "aal1"),
            "factors": [{"id": f["id"], "name": f.get("friendly_name"), "created_at": f.get("created_at")} for f in factors],
            "required": bool(staff_role) and get_settings().staff_require_2fa,
            "recommended": bool(staff_role) or bool(admin)}


@router.post("/mfa/enroll", dependencies=[Depends(MFA_IP)])
async def mfa_enroll(claims: dict = Depends(current_claims), token: str = Depends(_token)) -> dict:
    """Começa a ativação: devolve o QR code e a chave para o aplicativo autenticador."""
    for f in await gotrue.admin_list_factors(claims["sub"]):
        if f.get("status") != "verified":          # tentativa anterior não confirmada
            await gotrue.admin_delete_factor(claims["sub"], f["id"])
    if gotrue.verified_factors(await gotrue.get_user(token)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A verificação em duas etapas já está ativa")
    out = await gotrue.mfa_enroll(token, "Aplicativo autenticador")
    qr = out["totp"]["qr_code"]
    if not qr.startswith("data:"):
        import base64
        qr = "data:image/svg+xml;base64," + base64.b64encode(qr.encode()).decode()
    return {"factor_id": out["id"], "qr_code": qr, "secret": out["totp"]["secret"],
            "uri": out["totp"]["uri"]}


class MfaCodeIn(BaseModel):
    factor_id: str
    code: str = Field(pattern=r"^\d{6}$")


@router.post("/mfa/verify", dependencies=[Depends(MFA_IP)])
async def mfa_verify(body: MfaCodeIn, claims: dict = Depends(current_claims), token: str = Depends(_token)) -> dict:
    """Confirma o código do aplicativo (na ativação e em cada login). Devolve a sessão nova, já verificada."""
    await hit(f"mfa-user:{claims['sub']}", 10, 15 * 60)
    first = not gotrue.verified_factors(await gotrue.get_user(token))
    session = await gotrue.mfa_verify(token, body.factor_id, body.code)
    if first:
        async with system_tx() as conn:
            await conn.execute(
                """insert into audit.events (tenant_id, actor_id, action, entity, entity_id)
                   values ('00000000-0000-0000-0000-000000000000', $1::uuid, 'MFA_ENABLED', 'auth.users', $1::uuid)""",
                claims["sub"])
    return session


@router.delete("/mfa/{factor_id}")
async def mfa_disable(factor_id: str, claims: dict = Depends(current_claims)) -> dict:
    """Desligar exige a sessão verificada (aal2). Para a equipe Tavat com 2 etapas obrigatória, não pode desligar."""
    if claims.get("aal") != "aal2":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Confirme o código do aplicativo antes de desligar")
    async with system_tx() as conn:
        if get_settings().staff_require_2fa and await conn.fetchval(
                "select 1 from identity.platform_admins where user_id = $1::uuid and active", claims["sub"]):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Para a equipe Tavat, a verificação em duas etapas é obrigatória")
        if not await conn.fetchval("select 1 from auth.mfa_factors where id = $1::uuid and user_id = $2::uuid",
                                   factor_id, claims["sub"]):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Fator não encontrado")
        await gotrue.admin_delete_factor(claims["sub"], factor_id)
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id)
               values ('00000000-0000-0000-0000-000000000000', $1::uuid, 'MFA_DISABLED', 'auth.users', $1::uuid)""",
            claims["sub"])
    return {"ok": True}


async def revoke_sessions(conn, user_id) -> None:
    """Encerra todas as sessões da conta (vale no próximo refresh; o token atual expira em até 1 h)."""
    await conn.execute("delete from auth.refresh_tokens where user_id = $1::text", str(user_id))
    await conn.execute("delete from auth.sessions where user_id = $1::uuid", str(user_id))


class ForgotIn(BaseModel):
    cpf: str


FORGOT_IP = limit("forgot-ip", 10, 15 * 60)


@router.post("/forgot", status_code=202, dependencies=[Depends(FORGOT_IP)])
async def forgot(body: ForgotIn) -> dict:
    """Esqueci a senha: manda um código (1 h) por WhatsApp ou e-mail. A resposta é a mesma exista ou não a conta."""
    from .. import notify
    from .admin import create_user_code
    cpf = _clean_cpf(body.cpf)
    await hit(f"forgot-cpf:{cpf}", 3, 60 * 60)
    out = {"message": "Se houver uma conta com este CPF e um celular ou e-mail cadastrado, enviamos um código."}
    async with system_tx() as conn:
        user_id = await conn.fetchval("select user_id from identity.user_profiles where cpf = $1", cpf)
        if user_id is None:
            return out
        code = await create_user_code(conn, user_id, "reset", None)
        dest = await notify.send_code(conn, user_id, code, "reset")
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id)
               values ('00000000-0000-0000-0000-000000000000', $1, 'PASSWORD_RESET_REQUESTED', 'auth.users', $1)""",
            user_id)
    if get_settings().dev:
        out |= {"dev_code": code, "sent_to": dest}     # só em desenvolvimento
    return out


@router.post("/refresh", dependencies=[Depends(REFRESH_IP)])
async def refresh(body: RefreshIn) -> dict:
    return await gotrue.refresh(body.refresh_token)


@router.post("/activate", dependencies=[Depends(ACTIVATE_IP)])
async def activate(body: ActivateIn) -> dict:
    """Primeiro acesso (ou redefinição) com o código entregue pelo RH."""
    settings = get_settings()
    cpf = _clean_cpf(body.cpf)
    await hit(f"activate-cpf:{cpf}", CPF_MAX, CPF_WINDOW)
    invalid = HTTPException(status.HTTP_400_BAD_REQUEST, "Código inválido ou expirado")

    async with system_tx() as conn:
        # O código pode vir do RH (funcionário) ou de um cadastro feito na landing (empresa/profissional).
        row = await conn.fetchrow(
            """
            select c.id, c.code_hash, c.attempts, c.employee_id, c.signup_id, c.user_id as code_user,
                   coalesce(c.employee_id, c.signup_id, c.user_id) as target, c.tenant_id,
                   coalesce(e.full_name, s.full_name) as full_name, coalesce(e.phone, s.phone) as phone,
                   s.email as email
            from identity.activation_codes c
            left join workforce.employees e on e.tenant_id = c.tenant_id and e.id = c.employee_id
                 and e.cpf = $1 and e.status <> 'terminated'
            left join platform.signups s on s.id = c.signup_id and s.cpf = $1 and s.status = 'pending'
            left join identity.user_profiles u on u.user_id = c.user_id and u.cpf = $1
            where (e.id is not null or s.id is not null or u.user_id is not null)
              and (c.tenant_id is null or platform.tenant_active(c.tenant_id))
              and c.used_at is null and c.expires_at > now()
            order by c.created_at desc
            limit 1
            for update of c
            """,
            cpf,
        )
        if row is None or row["attempts"] >= settings.activation_max_attempts:
            raise invalid
        if not hmac.compare_digest(row["code_hash"], hash_code(str(row["target"]), body.code)):
            await conn.execute("update identity.activation_codes set attempts = attempts + 1 where id = $1", row["id"])
            ok = False
        else:
            ok = True

        if ok:
            # Identidade global: uma conta por CPF, reaproveitada em qualquer empresa ou no marketplace.
            email = cpf_util.login_email(cpf, settings.login_email_domain)
            user_id = await conn.fetchval("select user_id from identity.user_profiles where cpf = $1", cpf)
            if user_id and row["signup_id"]:
                # Cadastro público nunca redefine a senha de uma conta que já existe.
                raise HTTPException(status.HTTP_409_CONFLICT, "Já existe uma conta com este CPF. Entre com sua senha.")
            if row["code_user"]:
                # Convite da equipe ou "esqueci a senha": a conta já existe; troca a senha e derruba as sessões.
                await gotrue.admin_set_password(str(user_id), body.password)
                await revoke_sessions(conn, user_id)
            elif user_id:
                await gotrue.admin_set_password(str(user_id), body.password)
            else:
                user_id = await gotrue.admin_create_user(email, body.password, row["full_name"])
                await conn.execute(
                    "insert into identity.user_profiles (user_id, cpf, full_name, phone, email) values ($1, $2, $3, $4, $5)",
                    user_id, cpf, row["full_name"], row["phone"], row["email"],
                )
            if row["code_user"]:
                pass
            elif row["employee_id"]:
                await conn.execute(
                    "update workforce.employees set user_id = $1 where tenant_id = $2 and id = $3",
                    user_id, row["tenant_id"], row["employee_id"],
                )
                await conn.execute(
                    """insert into identity.memberships (tenant_id, user_id, role) values ($1, $2, 'employee')
                       on conflict (tenant_id, user_id) do update set active = true""",
                    row["tenant_id"], user_id,
                )
            else:
                signup = await conn.fetchrow("select * from platform.signups where id = $1", row["signup_id"])
                await signups.materialize(conn, dict(signup), user_id)
                await conn.execute(
                    "update platform.signups set status = 'activated', user_id = $2, activated_at = now() where id = $1",
                    row["signup_id"], user_id,
                )
                # Aceitou os termos no cadastro: registra as versões vigentes.
                await conn.execute(
                    """insert into identity.legal_acceptances (user_id, document_id)
                       select $1, id from platform.legal_current where kind in ('terms', 'privacy')
                       on conflict do nothing""", user_id)
            await conn.execute("update identity.activation_codes set used_at = now() where id = $1", row["id"])

    if not ok:
        raise invalid
    return await with_mfa(await gotrue.password_login(cpf_util.login_email(cpf, settings.login_email_domain), body.password))
