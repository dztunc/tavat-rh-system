"""Fila recuperável pelo banco (ADR-009): o PostgreSQL é a fonte da verdade, o Redis só distribui.

Cada fila é uma tabela com `attempts`, `next_attempt_at`, `locked_until`, `last_attempt_at` e `error`. O fluxo:

1. Quem grava a linha também tenta enfileirar no Redis (caminho rápido). Se o Redis falhar, nada se perde.
2. Para processar, o worker "reserva" a linha com um lease (`claim_one` / `claim_due`): `FOR UPDATE SKIP LOCKED`
   só durante a reserva. Nenhum lock fica aberto durante a chamada externa (envio, gateway).
3. Sucesso: quem processou grava o resultado e libera (`done`). Falha: `fail` agenda a próxima tentativa com
   backoff exponencial ou, no limite de tentativas, manda para o dead-letter com alerta.
4. Um cron de recuperação pega o que ficou para trás: enfileiramento que falhou, worker que caiu no meio
   (lease vencido) e tentativas agendadas.

Consumidores precisam ser idempotentes: o lease garante um processador por vez, não "exatamente uma vez".
"""

import logging
from dataclasses import dataclass
from datetime import timedelta

log = logging.getLogger("tavat.durable")


@dataclass(frozen=True)
class Queue:
    name: str                       # para logs e alertas
    table: str                      # schema.tabela (constante do código, nunca vinda de fora)
    pending: str                    # condição SQL de "ainda a processar"
    dead_set: str                   # SET do dead-letter (ex.: "status = 'failed'")
    max_attempts: int = 5
    lease: timedelta = timedelta(minutes=2)
    base_backoff_s: int = 30
    max_backoff_s: int = 3600
    min_age_s: int = 0              # a recuperação ignora linhas mais novas (o caminho rápido ainda vai pegar)
    max_age: timedelta | None = None  # mais velha que isso não é mais tentada (ex.: código que já expirou)
    created_col: str = "created_at"   # coluna com a data de entrada na fila


def backoff_s(q: Queue, attempts: int) -> int:
    """Espera antes da tentativa seguinte: base, 2×base, 4×base... com teto."""
    return min(q.max_backoff_s, q.base_backoff_s * 2 ** max(0, attempts - 1))


def _claim_sql(q: Queue, where: str) -> str:
    return f"""update {q.table} t set locked_until = now() + $1::interval, attempts = t.attempts + 1,
                 last_attempt_at = now()
               where t.id in (select id from {q.table}
                              where {q.pending} and next_attempt_at <= now()
                                and (locked_until is null or locked_until < now()) and {where}
                              order by next_attempt_at
                              for update skip locked {{limit}})
               returning t.*"""


async def claim_one(conn, q: Queue, row_id) -> dict | None:
    """Reserva uma linha específica (caminho rápido). None se já foi feita, está com outro worker ou não venceu."""
    row = await conn.fetchrow(_claim_sql(q, "id = $2").format(limit=""), q.lease, row_id)
    return dict(row) if row else None


async def claim_due(conn, q: Queue, limit: int = 50) -> list[dict]:
    """Reserva até `limit` linhas vencidas (recuperação)."""
    rows = await conn.fetch(_claim_sql(q, f"{q.created_col} <= now() - $2::interval").format(limit="limit $3"),
                            q.lease, timedelta(seconds=q.min_age_s), limit)
    return [dict(r) for r in rows]


async def done(conn, q: Queue, row_id, set_sql: str, *args) -> None:
    """Grava o resultado e libera o lease. `set_sql` usa $2, $3... para `args`."""
    await conn.execute(f"update {q.table} set {set_sql}, locked_until = null, error = null where id = $1", row_id, *args)


async def fail(conn, q: Queue, row: dict, error: str) -> str:
    """Falha numa tentativa: agenda a próxima (backoff) ou manda para o dead-letter. Devolve 'retry' ou 'dead'."""
    error = error[:1000]
    if row["attempts"] >= q.max_attempts:
        await dead(conn, q, row["id"], error)
        return "dead"
    await conn.execute(
        f"""update {q.table} set locked_until = null, error = $2,
              next_attempt_at = now() + make_interval(secs => $3) where id = $1""",
        row["id"], error, backoff_s(q, row["attempts"]))
    return "retry"


async def dead(conn, q: Queue, row_id, error: str) -> None:
    """Dead-letter: não tenta mais. Alerta (log de erro, que o Sentry captura quando configurado)."""
    await conn.execute(f"update {q.table} set {q.dead_set}, locked_until = null, error = $2 where id = $1",
                       row_id, error[:1000])
    log.error("fila %s: item %s foi para o dead-letter: %s", q.name, row_id, error)


def expired(q: Queue, row: dict, now) -> bool:
    return q.max_age is not None and row[q.created_col] < now - q.max_age
