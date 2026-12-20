"""Cliente mínimo do Supabase Auth (GoTrue)."""

import httpx
from fastapi import HTTPException, status

from .config import get_settings


def _base() -> str:
    return f"{get_settings().supabase_url}/auth/v1"


async def password_login(email: str, password: str) -> dict:
    s = get_settings()
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            f"{_base()}/token", params={"grant_type": "password"},
            headers={"apikey": s.supabase_anon_key},
            json={"email": email, "password": password},
        )
    if r.status_code == 400:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "CPF ou senha incorretos")
    if r.status_code == 429:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Muitas tentativas. Aguarde alguns minutos.")
    r.raise_for_status()
    return _session(r.json())


async def refresh(refresh_token: str) -> dict:
    s = get_settings()
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            f"{_base()}/token", params={"grant_type": "refresh_token"},
            headers={"apikey": s.supabase_anon_key}, json={"refresh_token": refresh_token},
        )
    if r.status_code in (400, 401):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessão expirada")
    r.raise_for_status()
    return _session(r.json())


def _admin_headers() -> dict:
    key = get_settings().supabase_service_role_key
    return {"apikey": key, "Authorization": f"Bearer {key}"}


async def admin_create_user(email: str, password: str, full_name: str) -> str:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            f"{_base()}/admin/users", headers=_admin_headers(),
            json={"email": email, "password": password, "email_confirm": True,
                  "user_metadata": {"full_name": full_name}},
        )
    if r.status_code == 422:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, r.json().get("msg", "Senha inválida"))
    r.raise_for_status()
    return r.json()["id"]


async def admin_set_password(user_id: str, password: str) -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.put(f"{_base()}/admin/users/{user_id}", headers=_admin_headers(),
                             json={"password": password})
    if r.status_code == 422:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, r.json().get("msg", "Senha inválida"))
    r.raise_for_status()


# ------------------------------------------------------------ verificação em duas etapas (TOTP do Supabase Auth)
def _user_headers(token: str) -> dict:
    return {"apikey": get_settings().supabase_anon_key, "Authorization": f"Bearer {token}"}


async def get_user(token: str) -> dict:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{_base()}/user", headers=_user_headers(token))
    if r.status_code in (401, 403):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessão expirada")
    r.raise_for_status()
    return r.json()


def verified_factors(user: dict) -> list[dict]:
    return [f for f in user.get("factors") or [] if f.get("status") == "verified" and f.get("factor_type") == "totp"]


async def mfa_enroll(token: str, friendly_name: str) -> dict:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(f"{_base()}/factors", headers=_user_headers(token),
                              json={"factor_type": "totp", "friendly_name": friendly_name, "issuer": "Tavat"})
    if r.status_code >= 400:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            r.json().get("msg") or "Não foi possível ativar a verificação em duas etapas")
    return r.json()


async def mfa_verify(token: str, factor_id: str, code: str) -> dict:
    """Desafio e verificação num passo só. Devolve a sessão nova (nível aal2)."""
    async with httpx.AsyncClient(timeout=10) as client:
        c = await client.post(f"{_base()}/factors/{factor_id}/challenge", headers=_user_headers(token))
        if c.status_code >= 400:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Fator de verificação não encontrado")
        r = await client.post(f"{_base()}/factors/{factor_id}/verify", headers=_user_headers(token),
                              json={"challenge_id": c.json()["id"], "code": code})
    if r.status_code >= 400:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Código incorreto ou expirado")
    return _session(r.json())


async def admin_delete_factor(user_id: str, factor_id: str) -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.delete(f"{_base()}/admin/users/{user_id}/factors/{factor_id}", headers=_admin_headers())
    if r.status_code not in (200, 204, 404):
        r.raise_for_status()


async def admin_list_factors(user_id: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{_base()}/admin/users/{user_id}", headers=_admin_headers())
    r.raise_for_status()
    return r.json().get("factors") or []


def _session(data: dict) -> dict:
    return {k: data[k] for k in ("access_token", "refresh_token", "expires_in", "expires_at") if k in data}
