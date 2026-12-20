"""Termos de uso e política de privacidade com versão, e o registro de quem aceitou o quê."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from .. import staff
from ..auth import current_claims
from ..db import pool, system_tx, user_tx
from ..ratelimit import client_ip

router = APIRouter(tags=["legal"])
Kind = Literal["terms", "privacy", "marketplace"]
LOGIN_KINDS = ("terms", "privacy")   # aceitos no login; os do marketplace são aceitos pelo admin, na ativação


@router.get("/legal/{kind}")
async def current_document(kind: Kind) -> dict:
    """Versão vigente (pública: as páginas /termos e /privacidade leem daqui)."""
    async with pool().acquire() as conn:
        row = await conn.fetchrow(
            """select id, kind, version, title, summary, body_md, published_at from platform.legal_documents
               where kind = $1 and published_at is not null order by published_at desc limit 1""", kind)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Documento não publicado")
    return dict(row)


async def pending_for(conn, user_id: str) -> list[dict]:
    rows = await conn.fetch(
        """select c.id, c.kind, c.version, c.title, c.summary from platform.legal_current c
           where c.kind = any($2::text[])
             and not exists (select 1 from identity.legal_acceptances a
                             where a.user_id = $1::uuid and a.document_id = c.id)
           order by c.kind desc""", user_id, list(LOGIN_KINDS))
    return [dict(r) for r in rows]


class AcceptIn(BaseModel):
    document_ids: list[UUID] = Field(min_length=1, max_length=4)


@router.post("/me/legal/accept")
async def accept(body: AcceptIn, request: Request, claims: dict = Depends(current_claims)) -> dict:
    async with system_tx() as conn:
        ok = await conn.fetchval("select count(*) from platform.legal_current where id = any($1::uuid[]) "
                                 "and kind = any($2::text[])", [str(d) for d in body.document_ids], list(LOGIN_KINDS))
        if ok != len(body.document_ids):
            raise HTTPException(status.HTTP_409_CONFLICT, "Há uma versão mais nova dos termos. Recarregue a página.")
        await conn.execute(
            """insert into identity.legal_acceptances (user_id, document_id, ip, user_agent)
               select $1::uuid, unnest($2::uuid[]), $3::inet, left($4, 300) on conflict do nothing""",
            claims["sub"], [str(d) for d in body.document_ids], _inet(client_ip(request)),
            request.headers.get("user-agent", ""))
        return {"pending": await pending_for(conn, claims["sub"])}


def _inet(ip: str) -> str | None:
    import ipaddress
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


# ---------------------------------------------------------------- backoffice
@router.get("/admin/legal")
async def versions(claims: dict = Depends(current_claims)) -> list[dict]:
    async with user_tx(claims) as conn:
        await staff.require(conn, "view")
    async with system_tx() as conn:
        rows = await conn.fetch(
            """select d.id, d.kind, d.version, d.title, d.summary, d.published_at, d.created_at,
                      (select count(*)::int from identity.legal_acceptances a where a.document_id = d.id) as acceptances
               from platform.legal_documents d order by d.kind, d.created_at desc""")
    return [dict(r) for r in rows]


class PublishIn(BaseModel):
    kind: Kind
    version: str = Field(pattern=r"^[0-9]+(\.[0-9]+){0,2}$")
    title: str = Field(min_length=3, max_length=120)
    summary: str = Field(min_length=3, max_length=500)
    body_md: str = Field(min_length=50, max_length=100_000)


@router.post("/admin/legal", status_code=201)
async def publish(body: PublishIn, claims: dict = Depends(current_claims)) -> dict:
    """Publica uma versão nova. Todos passam a ver o aviso e precisam aceitar para continuar."""
    async with user_tx(claims) as conn:
        await staff.require(conn, "legal.publish")
    async with system_tx() as conn:
        try:
            did = await conn.fetchval(
                """insert into platform.legal_documents (kind, version, title, summary, body_md, published_at, created_by)
                   values ($1, $2, $3, $4, $5, now(), $6::uuid) returning id""",
                body.kind, body.version, body.title, body.summary, body.body_md, claims["sub"])
        except Exception as exc:   # noqa: BLE001
            if "unique" in str(exc).lower():
                raise HTTPException(status.HTTP_409_CONFLICT, "Essa versão já existe") from exc
            raise
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ('00000000-0000-0000-0000-000000000000', $1::uuid, 'LEGAL_PUBLISHED', 'platform.legal_documents', $2, $3)""",
            claims["sub"], did, {"kind": body.kind, "version": body.version})
    return {"id": str(did)}
