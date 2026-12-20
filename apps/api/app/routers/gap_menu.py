"""Menu de formas de resolver uma lacuna da escala (docs/estudo-escala-e-marketplace.md, 5.2 e 5.4).

As formas internas vêm primeiro: trocar folga, remanejar de outra equipe, hora extra, contratar. O marketplace é a
última opção e só aparece com ele ativado. Cada escolha fica registrada em scheduling.gap_resolutions.
"""

from datetime import date, timedelta
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..auth import current_claims
from ..db import user_tx
from ..scheduling.gaps import STRUCTURAL_MAX_WEEKS, blocked_message, structural_streak
from ..scheduling.service import require_team_manager

router = APIRouter(tags=["escalas"])
Choice = Literal["swap", "transfer", "overtime", "hire", "marketplace", "open"]


def swap_options(grid: dict, day: date) -> list[dict]:
    """Quem está de folga no dia da lacuna e pode trocar com um dia da mesma semana em que trabalha e a equipe
    tem sobra. A troca não muda quantos dias a pessoa trabalha na semana (continua 5x2)."""
    by_date = {d["date"]: d for d in grid["days"]}
    monday = day - timedelta(days=day.weekday())
    week = [monday + timedelta(days=i) for i in range(7)]
    out = []
    for e in grid["employees"]:
        if e["days"].get(day.isoformat(), {}).get("kind") != "off":
            continue
        for d2 in week:
            info = by_date.get(d2.isoformat())
            if d2 == day or info is None or info["have"] <= info["need"]:
                continue
            if e["days"].get(d2.isoformat(), {}).get("kind") == "work":
                out.append({"employee_id": e["id"], "name": e["name"], "swap_date": d2.isoformat()})
    return out


async def _context(conn, tenant_id: UUID, version_id: UUID, day: date) -> tuple[dict, dict]:
    from .scheduling import _version_grid   # evita import circular

    grid = await _version_grid(conn, tenant_id, version_id)
    await require_team_manager(conn, tenant_id, grid["version"]["team_id"])
    info = next((d for d in grid["days"] if d["date"] == day.isoformat()), None)
    if info is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dia fora desta escala")
    return grid, info


@router.get("/tenants/{tenant_id}/versions/{version_id}/gaps/{day}")
async def gap_options(tenant_id: UUID, version_id: UUID, day: date, claims: dict = Depends(current_claims)):
    from .marketplace import activation_state
    from .planner import internal_candidates

    async with user_tx(claims) as conn:
        grid, info = await _context(conn, tenant_id, version_id, day)
        team_id = grid["version"]["team_id"]
        future = day >= date.today()
        draft = grid["version"]["status"] == "draft"
        mk = await activation_state(conn, tenant_id)
        blocked = None
        if (info.get("gap") or {}).get("structural") and \
                await structural_streak(conn, tenant_id, team_id, day) > STRUCTURAL_MAX_WEEKS:
            blocked = blocked_message(day)
        history = await conn.fetch(
            """select r.choice, r.slots, r.note, r.detail, r.created_at, u.full_name as created_by
               from scheduling.gap_resolutions r left join identity.user_profiles u on u.user_id = r.created_by
               where r.tenant_id = $1 and r.team_id = $2 and r.gap_date = $3 order by r.created_at desc""",
            tenant_id, team_id, day)
        return {
            "date": day.isoformat(), "need": info["need"], "have": info["have"], "deficit": info["deficit"],
            "gap": info.get("gap"), "peak": info.get("peak"), "future": future,
            "swap": {"available": draft, "options": swap_options(grid, day) if draft and future else []},
            "transfer": {"options": await internal_candidates(conn, tenant_id, team_id, day) if future else []},
            "marketplace": {"active": mk["active"] and not mk["terms_outdated"], "blocked": blocked},
            "history": [{**dict(h), "created_at": h["created_at"].isoformat()} for h in history],
        }


class ResolveIn(BaseModel):
    choice: Choice
    employee_id: UUID | None = None
    swap_date: date | None = None
    slots: int | None = Field(None, ge=1, le=1000)
    note: str | None = Field(None, max_length=500)


@router.post("/tenants/{tenant_id}/versions/{version_id}/gaps/{day}")
async def resolve_gap(tenant_id: UUID, version_id: UUID, day: date, body: ResolveIn,
                      claims: dict = Depends(current_claims)):
    from .marketplace import GapsIn, opportunities_from_gaps
    from .planner import internal_candidates

    detail: dict = {}
    async with user_tx(claims) as conn:
        grid, info = await _context(conn, tenant_id, version_id, day)
        team_id = grid["version"]["team_id"]
        if body.choice in ("swap", "transfer", "marketplace") and day < date.today():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Esse dia já passou")

        if body.choice == "swap":
            if grid["version"]["status"] != "draft":
                raise HTTPException(status.HTTP_409_CONFLICT,
                                    "Para trocar folgas, crie uma nova versão (rascunho) desta escala")
            opt = next((o for o in swap_options(grid, day) if o["employee_id"] == str(body.employee_id)
                        and body.swap_date and o["swap_date"] == body.swap_date.isoformat()), None)
            if opt is None:
                raise HTTPException(status.HTTP_409_CONFLICT, "Essa troca de folga não está disponível")
            # A pessoa trabalha no dia da lacuna (com o turno que faria no outro dia) e folga no outro dia.
            await conn.execute(
                """update scheduling.assignments a set kind = 'work', start_time = s.start_time,
                     end_time = s.end_time, shift_id = s.shift_id
                   from scheduling.assignments s
                   where s.version_id = $1 and s.employee_id = $2 and s.work_date = $4
                     and a.version_id = $1 and a.employee_id = $2 and a.work_date = $3""",
                version_id, body.employee_id, day, body.swap_date)
            await conn.execute(
                """update scheduling.assignments set kind = 'off', start_time = null, end_time = null, shift_id = null
                   where version_id = $1 and employee_id = $2 and work_date = $3""",
                version_id, body.employee_id, body.swap_date)
            detail = {"employee": opt["name"], "swap_date": opt["swap_date"]}

        elif body.choice == "transfer":
            cand = {c["id"]: c for c in await internal_candidates(conn, tenant_id, team_id, day)}.get(str(body.employee_id))
            if cand is None:
                raise HTTPException(status.HTTP_409_CONFLICT,
                                    "Essa pessoa não pode ser remanejada nesse dia (folga dela ou a equipe dela ficaria descoberta)")
            try:
                await conn.execute(
                    """insert into scheduling.transfers (tenant_id, employee_id, from_team_id, to_team_id, work_date, created_by)
                       select $1, e.id, e.team_id, $3, $4, $5::uuid from workforce.employees e
                       where e.tenant_id = $1 and e.id = $2""",
                    tenant_id, body.employee_id, team_id, day, claims["sub"])
            except asyncpg.InsufficientPrivilegeError as exc:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Só o RH registra remanejamentos") from exc
            detail = {"employee": cand["full_name"], "from": f"{cand['branch']} · {cand['team']}"}

    if body.choice == "marketplace":
        r = await opportunities_from_gaps(tenant_id, version_id, GapsIn(dates=[day]), claims)
        if not r["created"]:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                r["blocked"][0]["message"] if r["blocked"] else "Não há lacuna para levar ao marketplace")
        # opportunities_from_gaps já registrou a escolha (marketplace) deste dia.
        return {"ok": True, "detail": {"opportunities": [c["id"] for c in r["created"]], "blocked": len(r["blocked"])}}

    async with user_tx(claims) as conn:
        await conn.execute(
            """insert into scheduling.gap_resolutions (tenant_id, team_id, version_id, gap_date, choice, slots, detail,
                 note, created_by) values ($1, $2, $3, $4, $5, $6, $7, $8, $9::uuid)""",
            tenant_id, team_id, version_id, day, body.choice, body.slots or max(1, info["deficit"]), detail,
            body.note, claims["sub"])
    return {"ok": True, "detail": detail}
