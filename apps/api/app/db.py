"""Acesso ao PostgreSQL.

A api e o worker entram como `tavat_app`, que sozinho não acessa nada: cada transação assume um papel
(migração 20261221105716_papeis_privilegio_minimo). Três formas, e só três:
- `user_tx(claims)`: papel `authenticated`, com as claims do JWT. É o caminho padrão de toda requisição
  de usuário; o RLS se aplica.
- `system_tx()`: papel `tavat_system`. Passa por cima do RLS, mas não altera o esquema, não grava fatura
  nem pagamento e só acrescenta na auditoria. Para o que o usuário não pode fazer por conta própria
  (login por CPF, primeiro acesso, jobs). Use com parcimônia.
- `billing_tx()`: papel `tavat_billing`. Só a cobrança: tudo do `system_tx`, mais gravar fatura, tentativa,
  pagamento (só inserir), referências do gateway, operações e eventos do webhook.

`DB_LEAST_PRIVILEGE=false` volta ao comportamento antigo (sem trocar de papel), para o rollback com o
DATABASE_URL do `postgres`.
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
async def _role_tx(role: str) -> AsyncIterator[asyncpg.Connection]:
    async with pool().acquire() as conn, conn.transaction():
        if get_settings().db_least_privilege:
            await conn.execute("select set_config('role', $1, true)", role)
        yield conn


async def connect_system() -> asyncpg.Connection:
    """Conexão avulsa (jobs do worker que fazem vários passos com commits próprios), já no papel tavat_system."""
    conn = await asyncpg.connect(get_settings().database_url, statement_cache_size=0)
    await _init_conn(conn)
    if get_settings().db_least_privilege:
        await conn.execute("set role tavat_system")
    return conn


def system_tx():
    return _role_tx("tavat_system")


def billing_tx():
    return _role_tx("tavat_billing")
