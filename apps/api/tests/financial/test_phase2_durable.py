"""Financeiro, Fase 2, etapa 1: fila recuperável pelo banco (ADR-009, RISK-FIN-R9), aplicada às mensagens."""

import asyncio
import uuid

import asyncpg
import pytest
import pytest_asyncio

from app import durable, worker

from ..conftest import ADMIN_DATABASE_URL

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _conn():
    return await asyncpg.connect(ADMIN_DATABASE_URL, statement_cache_size=0)   # preparação como postgres


async def _msg(conn, **cols) -> uuid.UUID:
    """Mensagem simulada de teste. `next_attempt_at` antigo põe ela na frente da recuperação."""
    base = {"channel": "simulated", "to_address": "teste@tavat.local", "template": "teste_fila",
            "secret": "123456"} | cols
    keys = list(base)
    sql = (f"insert into notification.outbox ({', '.join(keys)}) values "
           f"({', '.join(f'${i + 1}' for i in range(len(keys)))}) returning id")
    return await conn.fetchval(sql, *base.values())


async def _row(conn, nid):
    return dict(await conn.fetchrow("select * from notification.outbox where id = $1", nid))


@pytest_asyncio.fixture(loop_scope="session")
async def conn():
    c = await _conn()
    yield c
    await c.execute("delete from notification.outbox where template = 'teste_fila'")
    await c.close()


async def test_caminho_rapido_envia_e_limpa_o_codigo(conn):
    nid = await _msg(conn)
    assert await worker.send_notification({"job_try": 1}, str(nid)) == "enviada"
    r = await _row(conn, nid)
    assert (r["status"], r["provider_message_id"], r["secret"], r["locked_until"], r["attempts"]) == \
        ("sent", "simulated", None, None, 1)
    # O job repetido (Redis entregou duas vezes) não envia de novo.
    assert await worker.send_notification({"job_try": 1}, str(nid)) == "sent"
    assert (await _row(conn, nid))["attempts"] == 1


async def test_dois_workers_nao_pegam_a_mesma_mensagem(conn):
    nid = await _msg(conn)
    a, b = await _conn(), await _conn()
    try:
        got = await asyncio.gather(durable.claim_one(a, worker.OUTBOX, nid), durable.claim_one(b, worker.OUTBOX, nid))
    finally:
        await a.close()
        await b.close()
    assert sum(g is not None for g in got) == 1


async def test_recuperacao_envia_o_que_o_redis_nao_entregou(conn):
    # Sem Redis, só a linha existe: o cron acha e envia.
    nid = await _msg(conn, created_at=await conn.fetchval("select now() - interval '1 minute'"),
                     next_attempt_at=await conn.fetchval("select timestamptz '2000-01-01'"))
    out = await worker.recover_notifications({})
    assert out.get("enviada", 0) >= 1
    assert (await _row(conn, nid))["status"] == "sent"


async def test_recuperacao_espera_o_caminho_rapido(conn):
    nid = await _msg(conn, next_attempt_at=await conn.fetchval("select timestamptz '2000-01-01'"))
    rows = await durable.claim_due(conn, worker.OUTBOX, limit=500)
    assert nid not in {r["id"] for r in rows}            # nova demais: o Redis ainda deve entregar


async def test_lease_vencido_e_retomado(conn):
    # Worker caiu no meio: lease vencido, a mensagem volta para a fila.
    nid = await _msg(conn, attempts=1, locked_until=await conn.fetchval("select now() - interval '1 second'"))
    assert await durable.claim_one(conn, worker.OUTBOX, nid) is not None
    # Lease ainda valendo: ninguém mais pega.
    nid2 = await _msg(conn, locked_until=await conn.fetchval("select now() + interval '1 minute'"))
    assert await durable.claim_one(conn, worker.OUTBOX, nid2) is None


async def test_falha_agenda_nova_tentativa_com_backoff(conn, monkeypatch):
    async def quebra(n, params):
        raise RuntimeError("provedor fora")
    monkeypatch.setattr(worker, "_dispatch", quebra)
    nid = await _msg(conn)
    assert await worker.send_notification({}, str(nid)) == "nova tentativa"
    r = await _row(conn, nid)
    assert (r["status"], r["attempts"], r["locked_until"], r["secret"]) == ("pending", 1, None, "123456")
    assert "provedor fora" in r["error"]
    wait = (r["next_attempt_at"] - r["last_attempt_at"]).total_seconds()
    assert 29 <= wait <= 31
    # Antes do horário agendado ninguém tenta de novo.
    assert await durable.claim_one(conn, worker.OUTBOX, nid) is None
    assert [durable.backoff_s(worker.OUTBOX, n) for n in (1, 2, 3, 4)] == [30, 60, 120, 240]


async def test_dead_letter_no_limite_de_tentativas(conn, monkeypatch, caplog):
    async def quebra(n, params):
        raise RuntimeError("número inválido")
    monkeypatch.setattr(worker, "_dispatch", quebra)
    nid = await _msg(conn, attempts=worker.OUTBOX.max_attempts - 1)
    with caplog.at_level("ERROR", logger="tavat.durable"):
        assert await worker.send_notification({}, str(nid)) == "falhou"
    r = await _row(conn, nid)
    assert (r["status"], r["secret"], r["attempts"]) == ("failed", None, worker.OUTBOX.max_attempts)
    assert any("dead-letter" in m for m in caplog.messages)          # alerta


async def test_mensagem_velha_expira_em_vez_de_enviar(conn, monkeypatch):
    enviadas = []

    async def anota(n, params):
        enviadas.append(n["id"])
        return "x"
    monkeypatch.setattr(worker, "_dispatch", anota)
    nid = await _msg(conn, created_at=await conn.fetchval("select now() - interval '25 hours'"))
    assert await worker.send_notification({}, str(nid)) == "expirada"
    r = await _row(conn, nid)
    assert (r["status"], r["secret"], enviadas) == ("failed", None, [])
    assert "expirada" in r["error"]
