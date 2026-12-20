"""Acesso ao PostgreSQL.

Duas formas, e só duas:
- `user_tx(claims)`: transação como o papel `authenticated`, com as claims do JWT.
  É o caminho padrão de toda requisição de usuário; o RLS se aplica.
- `system_tx()`: transação privilegiada. Só para operações que o usuário ainda não
  pode fazer por conta própria (login por CPF, primeiro acesso). Use com parcimônia.
"""

import json
from contextlib import asynccontextmanager
from typing import AsyncIterator

import asyncpg

from .config import get_settings

_pool: asyncpg.Pool | None = None


async def _init_conn(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def open_pool() -> None:
    global _pool
    _pool = await asyncpg.create_pool(
        get_settings().database_url, min_size=1, max_size=10, init=_init_conn,
        statement_cache_size=0,  # compatível com o pooler do Supabase em modo transaction
    )


async def close_pool() -> None:
    if _pool:
        await _pool.close()


def pool() -> asyncpg.Pool:
    assert _pool is not None, "pool não inicializado"
    return _pool


@asynccontextmanager
async def user_tx(claims: dict) -> AsyncIterator[asyncpg.Connection]:
    async with pool().acquire() as conn, conn.transaction():
        await conn.execute(
            "select set_config('request.jwt.claims', $1, true), set_config('role', 'authenticated', true)",
            json.dumps(claims),
        )
        yield conn


@asynccontextmanager
async def system_tx() -> AsyncIterator[asyncpg.Connection]:
    async with pool().acquire() as conn, conn.transaction():
        yield conn
