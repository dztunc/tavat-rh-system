"""Ferramentas do marketplace, lado da empresa: situação para publicar, trabalhos publicados e candidaturas.

Só leitura. Publicar, aceitar e cancelar continuam na tela de Vagas. As permissões são as mesmas da tela
(marketplace.is_company_staff e o RLS). Profissionais aparecem só em números: a IA não lista pessoas.
"""

from datetime import date
from uuid import UUID

from ...db import user_tx
from ...routers.marketplace import _staff, activation_state
from . import ToolContext, dumps, third_party, tool

LABELS = {
    "marketplace_status": "Conferindo o marketplace da empresa…",
    "list_jobs": "Consultando os trabalhos publicados…",
    "job_details": "Lendo o trabalho…",
}


def _month(month: str) -> tuple[date, date] | None:
    if not month:
        return None
    y, m = (int(x) for x in month.split("-"))
    start = date(y, m, 1)
    return start, date(y + (m == 12), m % 12 + 1, 1)


def tools(ctx: ToolContext) -> list:
    claims, tenant_id = ctx.claims, ctx.tenant_id

    @tool
    async def marketplace_status() -> str:
        """Se a empresa pode publicar trabalhos no marketplace e, se não pode, o motivo (ativação, termos, verificação)."""
        async with user_tx(claims) as conn:
            await _staff(conn, tenant_id)
            st = await activation_state(conn, tenant_id)
            verified = await conn.fetchval("select verification.tenant_verified($1)", tenant_id)
        blocks = []
        if not st["active"]:
            blocks.append("O marketplace não está ativado. O admin da empresa ativa na tela Vagas, aceitando os termos.")
        if st["terms_outdated"]:
            blocks.append("Há uma nova versão dos termos do marketplace. O admin da empresa aceita na tela Vagas.")
        if not verified:
            blocks.append("A empresa ainda não foi verificada pela Tavat. O admin envia os documentos na tela Verificação.")
        return dumps({"can_publish": not blocks, "blocks": blocks, "active": st["active"],
                      "activated_at": st["activated_at"], "verified": bool(verified)})

    @tool
    async def list_jobs(status: str = "", month: str = "") -> str:
        """Trabalhos que a empresa publicou no marketplace, com candidaturas pendentes e contratados. Até 60, dos mais
        recentes.

        Args:
            status: filtra por situação: draft (rascunho), open (aberto), filled (preenchido), cancelled ou closed.
                Vazio = todas.
            month: mês do trabalho no formato AAAA-MM. Vazio = todos.
        """
        period = _month(month)
        async with user_tx(claims) as conn:
            await _staff(conn, tenant_id)
            rows = await conn.fetch(
                """select o.id, o.title, a.name as area, o.work_date, o.start_time, o.end_time, o.slots, o.daily_rate,
                          o.status, o.fill_mode, o.gap_kind,
                          (select count(*) from marketplace.applications x
                            where x.opportunity_id = o.id and x.status = 'applied') as pending,
                          (select count(*) from engagements.engagements g
                            where g.opportunity_id = o.id and g.status <> 'cancelled') as hired
                   from marketplace.opportunities o join professionals.areas a on a.id = o.area_id
                   where o.tenant_id = $1 and ($2 = '' or o.status = $2)
                     and ($3::date is null or (o.work_date >= $3 and o.work_date < $4))
                   order by o.work_date desc, o.created_at desc limit 60""",
                tenant_id, status, period and period[0], period and period[1])
        return dumps([{**dict(r), "id": str(r["id"]), "title": third_party(r["title"]),
                       "daily_rate_reais": float(r["daily_rate"]) if r["daily_rate"] is not None else None,
                       "daily_rate": None} for r in rows])

    @tool
    async def job_details(job_id: str) -> str:
        """Detalhes de um trabalho: horário, vagas, valor, situação, candidaturas e contratações por situação, e
        presença (chegadas, faltas e cancelamentos).

        Args:
            job_id: id do trabalho (de list_jobs).
        """
        async with user_tx(claims) as conn:
            await _staff(conn, tenant_id)
            o = await conn.fetchrow(
                """select o.id, o.title, o.description, o.site_notes, a.name as area, o.work_date, o.start_time,
                          o.end_time, o.slots, o.reserve_slots, o.daily_rate, o.status, o.fill_mode, o.gap_kind,
                          o.source, o.published_at, o.city, o.state
                   from marketplace.opportunities o join professionals.areas a on a.id = o.area_id
                   where o.tenant_id = $1 and o.id = $2""", tenant_id, UUID(job_id))
            if o is None:
                return "Trabalho não encontrado nesta empresa."
            apps = await conn.fetch(
                "select status, count(*) as n from marketplace.applications where opportunity_id = $1 group by status",
                o["id"])
            work = await conn.fetch(
                """select status, count(*) as n, count(*) filter (where late) as late,
                          count(*) filter (where cancelled_by = 'company') as cancelled_by_company
                   from engagements.engagements where opportunity_id = $1 group by status""", o["id"])
        d = dict(o)
        return dumps({**d, "id": str(o["id"]), "title": third_party(o["title"]),
                      "description": third_party(o["description"]), "site_notes": third_party(o["site_notes"]),
                      "daily_rate_reais": float(o["daily_rate"]) if o["daily_rate"] is not None else None,
                      "daily_rate": None,
                      "applications": {r["status"]: r["n"] for r in apps},
                      "engagements": [dict(r) for r in work]})

    return [marketplace_status, list_jobs, job_details]
