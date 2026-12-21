"""Papéis com privilégio mínimo (financeiro, Fase 3): o que a api consegue e o que não consegue fazer no banco.

A api roda como tavat_app (DATABASE_URL do conftest). `APP_SYSTEM_TX` é o system_tx de verdade (tavat_system);
`billing_tx` é o da cobrança (tavat_billing). `db.system_tx()` nos testes é o postgres (só para conferir).
"""

import asyncpg
import pytest

from app import db
from app.db import billing_tx

from .conftest import APP_SYSTEM_TX

pytestmark = pytest.mark.asyncio(loop_scope="session")

APP_SCHEMAS = ["attendance", "audit", "availability", "billing", "engagements", "identity", "marketplace", "matching",
               "notification", "organization", "platform", "professionals", "reputation", "scheduling",
               "verification", "workforce"]
# Só a cobrança grava nestas (billing_tx). Tabela nova de dinheiro entra aqui e na migração.
MONEY = ["billing.invoices", "billing.payment_attempts", "billing.payments", "billing.external_references",
         "billing.provider_operations", "billing.customers", "billing.webhook_events", "billing.refunds"]


async def _denied(tx, sql: str, *args) -> bool:
    try:
        async with tx() as conn:
            await conn.execute(sql, *args)
    except asyncpg.InsufficientPrivilegeError:
        return True
    return False


async def test_conexao_sozinha_nao_acessa_nada(client):
    async with db.pool().acquire() as conn:
        assert await conn.fetchval("select current_user") == "tavat_app"
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.fetchval("select count(*) from billing.invoices")


async def test_caminho_privilegiado_nao_mexe_no_esquema(client):
    async with APP_SYSTEM_TX() as conn:
        assert await conn.fetchval("select current_user") == "tavat_system"
    assert await _denied(APP_SYSTEM_TX, "create table platform.x_teste (id int)")
    assert await _denied(APP_SYSTEM_TX, "alter table platform.tenants add column x_teste int")
    assert await _denied(APP_SYSTEM_TX, "drop table billing.payments")
    assert await _denied(APP_SYSTEM_TX, "truncate audit.events")


async def test_caminho_privilegiado_le_mas_nao_grava_dinheiro(client):
    async with APP_SYSTEM_TX() as conn:
        await conn.fetchval("select count(*) from billing.invoices")      # ler pode
        await conn.fetchval("select count(*) from billing.payments")
    assert await _denied(APP_SYSTEM_TX, "update billing.invoices set status = status where false")
    assert await _denied(APP_SYSTEM_TX, "delete from billing.payments where false")
    assert await _denied(APP_SYSTEM_TX, "update billing.payment_attempts set status = status where false")


async def test_auditoria_so_acrescenta(client):
    assert await _denied(APP_SYSTEM_TX, "update audit.events set action = action where false")
    assert await _denied(APP_SYSTEM_TX, "delete from audit.events where false")
    assert await _denied(billing_tx, "delete from audit.events where false")


async def test_cobranca_grava_mas_pagamento_e_imutavel(client):
    async with billing_tx() as conn:
        assert await conn.fetchval("select current_user") == "tavat_billing"
        await conn.execute("update billing.invoices set status = status where false")
    assert await _denied(billing_tx, "update billing.payments set amount_cents = amount_cents where false")
    assert await _denied(billing_tx, "delete from billing.payments where false")
    assert await _denied(billing_tx, "delete from billing.invoices where false")


async def test_autenticacao_so_pelas_funcoes(client):
    assert await _denied(APP_SYSTEM_TX, "delete from auth.sessions where false")
    async with APP_SYSTEM_TX() as conn:
        assert await conn.fetchval("select identity.mfa_factor('00000000-0000-0000-0000-000000000000')") is None
    # Usuário comum não chama as funções do schema auth.
    async with db.pool().acquire() as conn, conn.transaction():
        await conn.execute("select set_config('role', 'authenticated', true)")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("select identity.revoke_sessions('00000000-0000-0000-0000-000000000000')")


async def test_toda_tabela_tem_o_acesso_certo(client):
    """Tabela nova num schema da aplicação: tavat_system lê; as de dinheiro, só a cobrança grava."""
    async with db.system_tx() as conn:   # postgres, para inspecionar
        rows = await conn.fetch(
            """select format('%I.%I', schemaname, tablename) t,
                      has_table_privilege('tavat_system', format('%I.%I', schemaname, tablename), 'select') sel,
                      has_table_privilege('tavat_system', format('%I.%I', schemaname, tablename), 'update') upd
               from pg_tables where schemaname = any($1::text[])""", APP_SCHEMAS)
    sem_leitura = [r["t"] for r in rows if not r["sel"]]
    assert not sem_leitura, f"tavat_system não lê: {sem_leitura}"
    grava_dinheiro = [r["t"] for r in rows if r["t"] in MONEY and r["upd"]]
    assert not grava_dinheiro, f"tavat_system grava dinheiro: {grava_dinheiro}"
    billing_novas = [r["t"] for r in rows if r["t"].startswith("billing.") and r["t"] not in MONEY
                     and r["t"] not in ("billing.plans", "billing.subscriptions")]
    assert not billing_novas, f"tabela nova em billing, decidir se é de dinheiro: {billing_novas}"
