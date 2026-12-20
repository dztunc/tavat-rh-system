"""Fila do worker (arq). Uma conexão por processo da API."""

import logging

from .config import get_settings

log = logging.getLogger("tavat.queue")
_pool = None


async def enqueue(job: str, *args, defer_s: int | None = None) -> bool:
    """Põe uma tarefa na fila. Sem Redis (testes), devolve False e segue: o registro fica pendente no banco."""
    global _pool
    from arq import create_pool
    from arq.connections import RedisSettings
    try:
        _pool = _pool or await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
        await _pool.enqueue_job(job, *args, _defer_by=defer_s)
        return True
    except Exception as exc:   # noqa: BLE001
        log.warning("não foi possível enfileirar %s: %s", job, exc)
        return False
