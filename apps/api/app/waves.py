"""Ondas do aceite imediato.

Onda 1 (na publicação): os 10 profissionais mais compatíveis recebem a oferta e têm 2 minutos de exclusividade.
Onda 2 (aos 2 minutos, pelo worker): todos os outros compatíveis recebem a oferta.
Onda 3 (aos 10 minutos): a vaga fica aberta no feed para quem é compatível; sem novo push.
Quem pode aceitar em cada momento é decidido no banco (marketplace.instant_accept); aqui só se escolhe quem avisar.
"""

from . import inbox
from .db import system_tx
from .queue import enqueue

WAVE1_SIZE = 10
WAVE2_SIZE = 300
WAVE2_AFTER_S = 120


def _brl(v) -> str:
    return f"R$ {float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


async def _offer(conn, opportunity_id, wave: int, limit: int) -> int:
    o = await conn.fetchrow(
        """select o.id, o.tenant_id, o.title, o.work_date, o.start_time, o.end_time, o.daily_rate, o.status, o.fill_mode,
                  coalesce((select trade_name from organization.companies c where c.tenant_id = o.tenant_id
                            order by created_at limit 1), t.name) as company
           from marketplace.opportunities o join platform.tenants t on t.id = o.tenant_id where o.id = $1::uuid""",
        str(opportunity_id))
    if o is None or o["status"] != "open" or o["fill_mode"] != "instant":
        return 0
    # Onda 1: quem cancelou tarde ou faltou há pouco fica fora da exclusividade (marketplace.priority_holds) e
    # recebe a oferta na onda 2, como todos. Consequência compensatória, sem bloqueio (modelo-intermediacao 4.5).
    rows = await conn.fetch(
        """select r.professional_id from matching.rank_candidates($1::uuid, $2, true) r
           where $3 = 2 or not exists (select 1 from marketplace.priority_holds h
                                        where h.professional_id = r.professional_id and h.until > now())
           limit $4""",
        str(opportunity_id), limit if wave == 2 else limit * 5, wave, limit)
    ids = [r["professional_id"] for r in rows]
    if not ids:
        return 0
    await conn.execute(
        """insert into marketplace.offers (opportunity_id, professional_id, tenant_id, wave)
           select $1::uuid, u, $2, $3 from unnest($4::uuid[]) u on conflict do nothing""",
        str(opportunity_id), o["tenant_id"], wave, ids)
    when = f"{o['work_date'].strftime('%d/%m')} das {o['start_time'].strftime('%H:%M')} às {o['end_time'].strftime('%H:%M')}"
    await inbox.add(ids, kind=f"offer_wave{wave}", tenant_id=o["tenant_id"], path="/", conn=conn,
                    title=(f"Vaga para você: {o['title']}" if wave == 1 else f"Vaga perto de você: {o['title']}"),
                    body=(f"{o['company']} · {when} · {_brl(o['daily_rate'])}. "
                          + ("Só você e poucos outros veem por 2 minutos: quem aceitar primeiro leva."
                             if wave == 1 else "Quem aceitar primeiro leva.")),
                    data={"opportunity_id": str(opportunity_id), "wave": wave})
    return len(ids)


async def start(opportunity_id) -> int:
    """Primeira onda e agenda a segunda. Chame depois que a vaga foi gravada (transação encerrada)."""
    async with system_tx() as conn:
        n = await _offer(conn, opportunity_id, 1, WAVE1_SIZE)
    await enqueue("opportunity_wave2", str(opportunity_id), defer_s=WAVE2_AFTER_S)
    return n


async def second(opportunity_id, conn=None) -> int:
    if conn is not None:
        return await _offer(conn, opportunity_id, 2, WAVE2_SIZE)
    async with system_tx() as c:
        return await _offer(c, opportunity_id, 2, WAVE2_SIZE)
