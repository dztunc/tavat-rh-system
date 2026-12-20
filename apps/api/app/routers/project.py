"""Central do projeto (backoffice): decisões pendentes, riscos, decisões registradas (ADRs) e consolidações.

Toda a equipe Tavat lê e comenta. Criar e editar: project.edit. Registrar a decisão: project.decide.
As consultas rodam como o usuário (user_tx): o RLS do banco é a última barreira.
"""

from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from ..auth import current_claims
from ..db import user_tx
from .admin import _require

router = APIRouter(prefix="/admin/project", tags=["admin"])

Kind = Literal["decision", "risk", "adr", "note"]
Status = Literal["open", "in_progress", "decided", "resolved", "accepted", "superseded", "archived"]
Priority = Literal["critical", "high", "medium", "low"]

LIST_COLS = """i.id, i.code, i.kind, i.area, i.title, i.summary, i.impact, i.blocks, i.options, i.status, i.priority,
               i.decision_option, i.decided_at, i.related, i.source, i.created_at, i.updated_at,
               (select count(*)::int from platform.project_comments c where c.item_id = i.id) as comments"""


class Option(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    label: str = Field(min_length=2, max_length=120)
    description: str | None = Field(None, max_length=1000)
    recommended: bool = False


class ItemIn(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{1,29}$")
    kind: Kind
    area: str = Field("geral", min_length=2, max_length=40)
    title: str = Field(min_length=3, max_length=200)
    summary: str | None = Field(None, max_length=800)
    body_md: str | None = Field(None, max_length=60000)
    impact: str | None = Field(None, max_length=3000)
    blocks: str | None = Field(None, max_length=800)
    options: list[Option] = Field(default_factory=list, max_length=10)
    status: Status = "open"
    priority: Priority = "medium"
    related: list[str] = Field(default_factory=list, max_length=20)
    source: str | None = Field(None, max_length=300)


class ItemPatch(BaseModel):
    area: str | None = Field(None, min_length=2, max_length=40)
    title: str | None = Field(None, min_length=3, max_length=200)
    summary: str | None = Field(None, max_length=800)
    body_md: str | None = Field(None, max_length=60000)
    impact: str | None = Field(None, max_length=3000)
    blocks: str | None = Field(None, max_length=800)
    options: list[Option] | None = Field(None, max_length=10)
    status: Status | None = None
    priority: Priority | None = None
    related: list[str] | None = Field(None, max_length=20)
    source: str | None = Field(None, max_length=300)


class DecideIn(BaseModel):
    option: str | None = Field(None, max_length=40)
    decision_md: str = Field(min_length=3, max_length=10000)


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


def _row(r) -> dict:
    return dict(r)


async def _get(conn, item_id: UUID) -> dict:
    r = await conn.fetchrow(
        f"""select {LIST_COLS}, i.body_md, i.decision_md, i.decided_by, p.full_name as decided_by_name
            from platform.project_items i left join identity.user_profiles p on p.user_id = i.decided_by
            where i.id = $1""", item_id)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item não encontrado")
    item = _row(r)
    item["comments_list"] = [_row(c) for c in await conn.fetch(
        """select c.id, c.body, c.created_at, c.author_id, coalesce(p.full_name, 'Equipe Tavat') as author_name
           from platform.project_comments c left join identity.user_profiles p on p.user_id = c.author_id
           where c.item_id = $1 order by c.created_at""", item_id)]
    return item


@router.get("/items")
async def list_items(kind: Kind | None = None, status_: Status | None = Query(None, alias="status"),
                     area: str | None = None, claims: dict = Depends(current_claims)) -> list[dict]:
    async with user_tx(claims) as conn:
        await _require(conn)
        rows = await conn.fetch(
            f"""select {LIST_COLS} from platform.project_items i
                where ($1::text is null or i.kind = $1) and ($2::text is null or i.status = $2)
                  and ($3::text is null or i.area = $3)
                order by case i.status when 'open' then 0 when 'in_progress' then 1 else 2 end,
                         case i.priority when 'critical' then 0 when 'high' then 1 when 'medium' then 2 else 3 end,
                         i.code""", kind, status_, area)
    return [_row(r) for r in rows]


@router.get("/items/{item_id}")
async def get_item(item_id: UUID, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        await _require(conn)
        return await _get(conn, item_id)


@router.post("/items", status_code=201)
async def create_item(body: ItemIn, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        await _require(conn, "project.edit")
        try:
            item_id = await conn.fetchval(
                """insert into platform.project_items (code, kind, area, title, summary, body_md, impact, blocks, options,
                     status, priority, related, source, created_by)
                   values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14::uuid) returning id""",
                body.code, body.kind, body.area, body.title, body.summary, body.body_md, body.impact, body.blocks,
                [o.model_dump() for o in body.options], body.status, body.priority, body.related, body.source,
                claims["sub"])
        except asyncpg.UniqueViolationError:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Já existe um item com o código {body.code}") from None
        return await _get(conn, item_id)


@router.patch("/items/{item_id}")
async def update_item(item_id: UUID, body: ItemPatch, claims: dict = Depends(current_claims)) -> dict:
    changes = body.model_dump(exclude_unset=True)
    if "options" in changes and changes["options"] is not None:
        changes["options"] = [o.model_dump() for o in body.options]
    if changes.get("status") == "decided":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Use “Registrar decisão” para decidir um item")
    async with user_tx(claims) as conn:
        await _require(conn, "project.edit")
        if changes:
            cols = list(changes)
            sets = ", ".join(f"{c} = ${n + 2}" for n, c in enumerate(cols))
            done = await conn.execute(f"update platform.project_items set {sets}, updated_at = now() where id = $1",
                                      item_id, *[changes[c] for c in cols])
            if done.endswith(" 0"):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Item não encontrado")
        return await _get(conn, item_id)


@router.post("/items/{item_id}/decide")
async def decide(item_id: UUID, body: DecideIn, claims: dict = Depends(current_claims)) -> dict:
    """Registra a decisão: qual caminho foi escolhido e por quê. A decisão anterior fica na auditoria."""
    async with user_tx(claims) as conn:
        await _require(conn, "project.decide")
        item = await conn.fetchrow("select kind, options from platform.project_items where id = $1", item_id)
        if item is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Item não encontrado")
        if item["kind"] not in ("decision", "adr"):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Só decisões e ADRs recebem decisão")
        keys = {o.get("key") for o in (item["options"] or [])}
        if body.option is not None and body.option not in keys:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Caminho escolhido não está entre as opções")
        new_status = "decided" if item["kind"] == "decision" else "accepted"
        await conn.execute(
            """update platform.project_items set status = $2, decision_option = $3, decision_md = $4,
                 decided_by = $5::uuid, decided_at = now(), updated_at = now() where id = $1""",
            item_id, new_status, body.option, body.decision_md, claims["sub"])
        return await _get(conn, item_id)


@router.post("/items/{item_id}/comments", status_code=201)
async def comment(item_id: UUID, body: CommentIn, claims: dict = Depends(current_claims)) -> dict:
    async with user_tx(claims) as conn:
        await _require(conn)
        if not await conn.fetchval("select 1 from platform.project_items where id = $1", item_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Item não encontrado")
        await conn.execute("insert into platform.project_comments (item_id, author_id, body) values ($1, $2::uuid, $3)",
                           item_id, claims["sub"], body.body.strip())
        return await _get(conn, item_id)
