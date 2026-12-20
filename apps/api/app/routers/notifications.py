"""Sino de avisos, inscrição de push dos aparelhos e preferências de cada pessoa."""

from datetime import time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from .. import inbox
from ..auth import current_claims
from ..config import get_settings
from ..db import system_tx, user_tx

router = APIRouter(tags=["notifications"])


@router.get("/me/notifications")
async def my_notifications(limit: int = 30, unread_only: bool = False, claims: dict = Depends(current_claims)):
    limit = max(1, min(limit, 100))
    async with user_tx(claims) as conn:   # RLS: só os próprios avisos
        rows = await conn.fetch(
            """select id, kind, title, body, path, data, read_at, created_at from notification.inbox
               where ($2 = false or read_at is null) order by created_at desc limit $1""", limit, unread_only)
        unread = await conn.fetchval("select count(*)::int from notification.inbox where read_at is null")
    return {"items": [dict(r) for r in rows], "unread": unread}


class ReadIn(BaseModel):
    ids: list[UUID] | None = None
    all: bool = False


@router.post("/me/notifications/read")
async def mark_read(body: ReadIn, claims: dict = Depends(current_claims)):
    if not body.all and not body.ids:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe quais avisos ou all=true")
    async with user_tx(claims) as conn:
        await conn.execute(
            """update notification.inbox set read_at = now()
               where read_at is null and ($1 or id = any($2::uuid[]))""", body.all, body.ids or [])
        unread = await conn.fetchval("select count(*)::int from notification.inbox where read_at is null")
    return {"unread": unread}


# ---------------------------------------------------------------- push
@router.get("/push/config")
async def push_config():
    s = get_settings()
    return {"enabled": bool(s.vapid_public_key and s.vapid_private_key), "public_key": s.vapid_public_key or None}


class SubKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=1000, pattern=r"^https://")
    keys: SubKeys


@router.post("/me/push/subscriptions", status_code=201)
async def subscribe(body: SubscriptionIn, request: Request, claims: dict = Depends(current_claims)):
    """Liga o push neste aparelho. Se o aparelho era de outra pessoa (outro login no mesmo navegador), passa a ser desta."""
    async with system_tx() as conn:
        n = await conn.fetchval("select count(*) from notification.push_subscriptions where user_id = $1::uuid",
                                claims["sub"])
        if n >= 10:   # aparelhos antigos saem primeiro
            await conn.execute(
                """delete from notification.push_subscriptions where id in (
                     select id from notification.push_subscriptions where user_id = $1::uuid
                     order by coalesce(last_used_at, created_at) limit $2)""", claims["sub"], n - 9)
        await conn.execute(
            """insert into notification.push_subscriptions (user_id, endpoint, p256dh, auth, user_agent)
               values ($1::uuid, $2, $3, $4, $5)
               on conflict (endpoint) do update set user_id = excluded.user_id, p256dh = excluded.p256dh,
                 auth = excluded.auth, user_agent = excluded.user_agent, failures = 0""",
            claims["sub"], body.endpoint, body.keys.p256dh, body.keys.auth,
            (request.headers.get("user-agent") or "")[:300])
    return {"ok": True}


class UnsubscribeIn(BaseModel):
    endpoint: str


@router.post("/me/push/unsubscribe")
async def unsubscribe(body: UnsubscribeIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await conn.execute("delete from notification.push_subscriptions where endpoint = $1", body.endpoint)
    return {"ok": True}


@router.post("/me/push/test")
async def push_test(claims: dict = Depends(current_claims)):
    await inbox.add([claims["sub"]], kind="push_test", title="Notificações ligadas",
                    body="É assim que os avisos da Tavat vão aparecer neste aparelho.", path="/")
    return {"ok": True}


# ---------------------------------------------------------------- preferências
class PrefsIn(BaseModel):
    push: bool = True
    email: bool = True
    whatsapp: bool = True
    quiet_start: time | None = None
    quiet_end: time | None = None


@router.get("/me/notification-preferences")
async def get_prefs(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        p = await conn.fetchrow("select push, email, whatsapp, quiet_start, quiet_end from notification.preferences")
        devices = await conn.fetchval("select count(*)::int from notification.push_subscriptions")
    out = dict(p) if p else PrefsIn().model_dump()
    for k in ("quiet_start", "quiet_end"):
        out[k] = out[k].strftime("%H:%M") if out.get(k) else None
    return out | {"devices": devices}


@router.put("/me/notification-preferences")
async def put_prefs(body: PrefsIn, claims: dict = Depends(current_claims)):
    if (body.quiet_start is None) != (body.quiet_end is None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe o começo e o fim do horário de silêncio")
    async with user_tx(claims) as conn:
        await conn.execute(
            """insert into notification.preferences (user_id, push, email, whatsapp, quiet_start, quiet_end)
               values ((select auth.uid()), $1, $2, $3, $4, $5)
               on conflict (user_id) do update set push = excluded.push, email = excluded.email,
                 whatsapp = excluded.whatsapp, quiet_start = excluded.quiet_start, quiet_end = excluded.quiet_end,
                 updated_at = now()""",
            body.push, body.email, body.whatsapp, body.quiet_start, body.quiet_end)
    return {"ok": True}
