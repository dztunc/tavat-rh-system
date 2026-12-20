"""Limite de requisições por IP para as rotas públicas (custam dinheiro: Claude, cadastros)."""

from fastapi import HTTPException, Request, status
from redis.asyncio import Redis

from .config import get_settings

_redis: Redis | None = None


def _conn() -> Redis:
    global _redis
    if _redis is None:
        _redis = Redis.from_url(get_settings().redis_url)
    return _redis


def client_ip(request: Request) -> str:
    trusted = get_settings().client_ip_header
    if trusted and request.headers.get(trusted):
        return request.headers[trusted].strip()
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


TOO_MANY = "Muitas tentativas. Aguarde alguns minutos."


async def hit(key: str, max_calls: int, window_s: int) -> None:
    """Conta uma tentativa na chave e recusa (429) acima do limite dentro da janela."""
    if not get_settings().rate_limit:
        return
    try:
        r = _conn()
        n = await r.incr(f"rl:{key}")
        if n == 1:
            await r.expire(f"rl:{key}", window_s)
    except Exception:   # noqa: BLE001 — sem Redis, não bloqueia (ambiente de teste)
        return
    if n > max_calls:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY)


def limit(name: str, max_calls: int, window_s: int):
    """Dependência: limite por IP para a rota."""
    async def dep(request: Request) -> None:
        await hit(f"{name}:{client_ip(request)}", max_calls, window_s)
    return dep
