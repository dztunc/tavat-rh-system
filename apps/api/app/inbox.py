"""Avisos dentro do app (o sino) e push.

`add()` grava na caixa de entrada de cada pessoa e enfileira o push; o worker (send_push) confere as preferências,
o horário de silêncio e os aparelhos da pessoa. Quem chama decide o texto; e-mail e WhatsApp continuam em notify.py.

Sempre que o aviso depende de uma ação do usuário (candidatura, aceite, cancelamento), chame `add()` depois que a
transação da ação terminou: se ela falhar, o aviso não sai.
"""

import logging
from contextlib import asynccontextmanager
from uuid import UUID

from .db import system_tx
from .queue import enqueue

log = logging.getLogger("tavat.inbox")
COMPANY_ROLES = ("tenant_admin", "hr", "buyer")


@asynccontextmanager
async def _conn(conn):
    if conn is not None:
        yield conn
    else:
        async with system_tx() as c:
            yield c


async def add(user_ids, *, kind: str, title: str, body: str, path: str | None = None, tenant_id=None,
              data: dict | None = None, push: bool = True, conn=None) -> int:
    """Grava o aviso para cada pessoa (sem repetir) e enfileira o push. Devolve quantas pessoas receberam."""
    ids = sorted({str(u) for u in user_ids if u})
    if not ids:
        return 0
    async with _conn(conn) as c:
        rows = await c.fetch(
            """insert into notification.inbox (user_id, tenant_id, kind, title, body, path, data)
               select u, $2::uuid, $3, $4, $5, $6, $7 from unnest($1::uuid[]) as u returning id""",
            ids, str(tenant_id) if tenant_id else None, kind, title[:140], body[:500], path, data or {})
    if push:
        for r in rows:
            await enqueue("send_push", str(r["id"]), defer_s=2)
    return len(rows)


async def once(key: str, conn=None) -> bool:
    """True só na primeira vez que a chave aparece (lembretes que não podem repetir)."""
    async with _conn(conn) as c:
        return bool(await c.fetchval(
            "insert into notification.sent_once (key) values ($1) on conflict do nothing returning true", key))


async def company_staff(conn, tenant_id: UUID | str, *, team_id=None, branch_id=None,
                        roles=COMPANY_ROLES) -> list[str]:
    """Quem cuida de vagas na empresa: admin, RH e compras; gerentes só se a equipe ou a unidade for deles."""
    rows = await conn.fetch(
        """select distinct m.user_id from identity.memberships m
           where m.tenant_id = $1::uuid and m.active and (
             m.role = any($2::text[])
             or (m.role = 'manager' and (
                   ($3::uuid is not null and exists (select 1 from identity.management_scopes s
                                                    where s.membership_id = m.id and s.team_id = $3::uuid))
                or ($4::uuid is not null and exists (select 1 from identity.branch_scopes b
                                                    where b.membership_id = m.id and b.branch_id = $4::uuid)))))""",
        str(tenant_id), list(roles), str(team_id) if team_id else None, str(branch_id) if branch_id else None)
    return [str(r["user_id"]) for r in rows]


async def team_employees(conn, tenant_id, team_id) -> list[str]:
    """Colaboradores da equipe que já têm acesso ao app (ligados pelo CPF)."""
    rows = await conn.fetch(
        """select distinct p.user_id from workforce.employees e join identity.user_profiles p on p.cpf = e.cpf
           where e.tenant_id = $1::uuid and e.team_id = $2::uuid and e.status <> 'terminated'""",
        str(tenant_id), str(team_id))
    return [str(r["user_id"]) for r in rows]
