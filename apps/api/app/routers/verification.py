"""Verificação dos dois lados do marketplace.

Empresa: consulta do CNPJ na Receita, conferência de quem cadastra no quadro de sócios e documentos.
Profissional: documento com foto, selfie e comprovante de endereço.
A Tavat analisa na fila do backoffice (permissão verification.review). Os arquivos ficam no bucket privado e só saem
por esta API, para o dono ou para a análise.
"""

import re
import uuid as uuidlib
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field

from .. import kyc, staff
from ..auth import current_claims
from ..db import system_tx, user_tx
from ..notify import notify_admins, notify_user

router = APIRouter(tags=["verification"])
ZERO = "00000000-0000-0000-0000-000000000000"
STATUS_LABEL = {"none": "Não verificado", "pending": "Em análise", "verified": "Verificado",
                "rejected": "Pendente de correção", "expired": "Documento vencido", "suspended": "Suspenso"}


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise ValueError


def _cnpj_ok(c: str) -> bool:
    if len(c) != 14 or c == c[0] * 14:
        return False
    def dv(base: str, weights: list[int]) -> int:
        s = sum(int(d) * w for d, w in zip(base, weights)) % 11
        return 0 if s < 2 else 11 - s
    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return dv(c[:12], w1) == int(c[12]) and dv(c[:13], [6] + w1) == int(c[13])


# ---------------------------------------------------------------- consultas comuns
async def _case(conn, *, tenant_id=None, user_id=None, create: bool = True):
    col, val, subject = ("tenant_id", tenant_id, "company") if tenant_id else ("user_id", user_id, "professional")
    row = await conn.fetchrow(f"select * from verification.cases where {col} = $1::uuid", str(val))
    if row is None and create:
        row = await conn.fetchrow(
            f"""insert into verification.cases (subject, {col}) values ($1, $2::uuid)
                on conflict ({col}) do update set updated_at = now() returning *""", subject, str(val))
    return row


async def _types(conn, subject: str, user_id=None) -> list[dict]:
    rows = await conn.fetch(
        """select t.*, a.name as area from verification.document_types t
           left join professionals.areas a on a.id = t.area_id
           where t.subject = $1 and t.active
             and (t.area_id is null or exists (select 1 from professionals.profile_areas pa
                                               where pa.user_id = $2::uuid and pa.area_id = t.area_id))
           order by t.sort, t.name""", subject, str(user_id) if user_id else None)
    return [dict(r) for r in rows]


async def _documents(conn, case_id) -> list[dict]:
    rows = await conn.fetch(
        """select d.id, d.type_id, t.name as type_name, d.mime, d.size_bytes, d.status, d.reject_reason,
                  d.expires_at, d.uploaded_at, d.decided_at, (d.storage_path is not null) as available
           from verification.documents d join verification.document_types t on t.id = d.type_id
           where d.case_id = $1 and d.status <> 'replaced' order by t.sort, d.uploaded_at""", case_id)
    return [dict(r) for r in rows]


def _missing(types: list[dict], docs: list[dict], ok=("pending", "approved")) -> list[str]:
    have = {d["type_id"] for d in docs if d["status"] in ok}
    return [t["name"] for t in types if t["required"] and t["id"] not in have]


def _payload(case, types, docs) -> dict:
    c = dict(case)
    data = c.get("data") or {}
    return {
        "case_id": str(c["id"]), "status": c["status"], "status_label": STATUS_LABEL[c["status"]],
        "submitted_at": c["submitted_at"], "decided_at": c["decided_at"], "decision_note": c["decision_note"],
        "cnpj": data.get("cnpj_lookup"), "partner_match": data.get("partner_match"),
        "types": [{k: t[k] for k in ("id", "name", "required", "formats", "capture", "description",
                                     "validity_months", "area")} for t in types],
        "documents": docs, "missing": _missing(types, docs),
        "can_upload": c["status"] in ("none", "rejected", "expired"),
    }


async def _store(conn, case, type_id: str, upload: UploadFile, uploader: str, allowed_types: list[dict]) -> dict:
    if case["status"] not in ("none", "rejected", "expired"):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "A verificação está em análise ou em dia: não dá para trocar documentos agora")
    t = next((t for t in allowed_types if t["id"] == type_id), None)
    if t is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Tipo de documento não pedido para você")
    data = await upload.read(kyc.MAX_BYTES + 1)
    mime = kyc.check_file(data, t["formats"])
    doc_id = uuidlib.uuid4()
    owner = case["tenant_id"] or case["user_id"]
    path = f"{case['subject']}/{owner}/{doc_id}.{kyc.EXT[mime]}"
    await kyc.put_file(path, data, mime)
    await conn.execute(
        "update verification.documents set status = 'replaced' where case_id = $1 and type_id = $2 and status <> 'replaced'",
        case["id"], type_id)
    await conn.execute(
        """insert into verification.documents (id, case_id, type_id, storage_path, mime, size_bytes, sha256, uploaded_by)
           values ($1, $2, $3, $4, $5, $6, $7, $8::uuid)""",
        doc_id, case["id"], type_id, path, mime, len(data), kyc.sha256(data), uploader)
    return {"id": str(doc_id), "type_id": type_id, "mime": mime, "size_bytes": len(data)}


async def _file(conn, doc_id: UUID, case_filter: str, *args) -> Response:
    row = await conn.fetchrow(
        f"""select d.storage_path, d.mime from verification.documents d
            join verification.cases c on c.id = d.case_id where d.id = $1 and {case_filter}""", doc_id, *args)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Documento não encontrado")
    if row["storage_path"] is None:
        raise HTTPException(status.HTTP_410_GONE, "O arquivo já foi apagado pelo prazo de retenção")
    data = await kyc.get_file(row["storage_path"])
    return Response(data, media_type=row["mime"], headers={
        "Content-Disposition": "inline", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


async def _submit(conn, case, types, extra_missing: list[str]) -> dict:
    if case["status"] not in ("none", "rejected", "expired"):
        raise HTTPException(status.HTTP_409_CONFLICT, "A verificação já está em análise ou concluída")
    docs = await _documents(conn, case["id"])
    missing = _missing(types, docs) + extra_missing
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Falta enviar: " + ", ".join(missing))
    row = await conn.fetchrow(
        """update verification.cases set status = 'pending', submitted_at = now(), decision_note = null,
           updated_at = now() where id = $1 returning *""", case["id"])
    await kyc.send_to_provider(str(case["id"]), docs)
    return _payload(row, types, await _documents(conn, case["id"]))


# ---------------------------------------------------------------- profissional
PAYOUT_LABEL = "Dados para receber"


async def _payout_missing(conn, uid: str) -> list[str]:
    """Sem os dados de repasse (DEC-FIN-E) a verificação não vai para análise: sem verificação não há candidatura."""
    has = await conn.fetchval("select 1 from professionals.payout_profiles where user_id = $1::uuid", uid)
    return [] if has else [PAYOUT_LABEL]


@router.get("/me/verification")
async def my_verification(claims: dict = Depends(current_claims)):
    uid = claims["sub"]
    async with system_tx() as conn:
        if not await conn.fetchval("select 1 from professionals.profiles where user_id = $1::uuid", uid):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Crie seu perfil profissional antes da verificação")
        case = await _case(conn, user_id=uid)
        out = _payload(case, await _types(conn, "professional", uid), await _documents(conn, case["id"]))
        out["missing"] += await _payout_missing(conn, uid)
        return out


@router.post("/me/verification/documents", status_code=201)
async def my_upload(type_id: str = Form(...), file: UploadFile = File(...), claims: dict = Depends(current_claims)):
    uid = claims["sub"]
    async with system_tx() as conn:
        if not await conn.fetchval("select 1 from professionals.profiles where user_id = $1::uuid", uid):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Crie seu perfil profissional antes da verificação")
        case = await _case(conn, user_id=uid)
        return await _store(conn, case, type_id, file, uid, await _types(conn, "professional", uid))


@router.get("/me/verification/documents/{doc_id}/file")
async def my_file(doc_id: UUID, claims: dict = Depends(current_claims)):
    async with system_tx() as conn:
        return await _file(conn, doc_id, "c.user_id = $2::uuid", claims["sub"])


@router.post("/me/verification/submit")
async def my_submit(claims: dict = Depends(current_claims)):
    uid = claims["sub"]
    async with system_tx() as conn:
        case = await _case(conn, user_id=uid)
        out = await _submit(conn, case, await _types(conn, "professional", uid), await _payout_missing(conn, uid))
        return out


# ---------------------------------------------------------------- empresa (admin da empresa)
async def _company_admin(claims: dict, tenant_id: UUID) -> None:
    async with user_tx(claims) as conn:
        if not await conn.fetchval("select identity.has_role($1, array['tenant_admin'])", tenant_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Só o admin da empresa cuida da verificação")


async def _company_view(conn, tenant_id: UUID) -> dict:
    case = await _case(conn, tenant_id=tenant_id)
    out = _payload(case, await _types(conn, "company"), await _documents(conn, case["id"]))
    companies = await conn.fetch(
        "select cnpj, legal_name, trade_name from organization.companies where tenant_id = $1 order by created_at",
        tenant_id)
    out["companies"] = [dict(c) for c in companies]
    return out


@router.get("/tenants/{tenant_id}/verification")
async def company_verification(tenant_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:   # qualquer pessoa da empresa vê o status (selo); só o admin age
        if not await conn.fetchval("select identity.is_member($1)", tenant_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem acesso a esta empresa")
        is_admin = await conn.fetchval("select identity.has_role($1, array['tenant_admin'])", tenant_id)
    async with system_tx() as conn:
        out = await _company_view(conn, tenant_id)
    out["can_manage"] = bool(is_admin)
    return out


class CnpjIn(BaseModel):
    cnpj: str = Field(min_length=14, max_length=18)


@router.post("/tenants/{tenant_id}/verification/cnpj")
async def company_cnpj(tenant_id: UUID, body: CnpjIn, claims: dict = Depends(current_claims)):
    """Consulta o CNPJ na Receita e confere se quem cadastra está no quadro de sócios."""
    await _company_admin(claims, tenant_id)
    cnpj = re.sub(r"\D", "", body.cnpj)
    if not _cnpj_ok(cnpj):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CNPJ inválido")
    async with system_tx() as conn:
        case = await _case(conn, tenant_id=tenant_id)
        if case["status"] not in ("none", "rejected", "expired"):
            raise HTTPException(status.HTTP_409_CONFLICT, "A verificação está em análise ou em dia")
        me = await conn.fetchrow("select full_name, cpf from identity.user_profiles where user_id = $1::uuid",
                                 claims["sub"])
        info = await kyc.lookup_cnpj(cnpj, me["full_name"] if me else "")
        match = kyc.is_partner(me["full_name"] if me else "", me["cpf"] if me else "", info.get("socios") or [])
        await conn.execute(
            """update verification.cases set data = data || jsonb_build_object('cnpj_lookup', $2::jsonb,
                 'partner_match', $3::boolean, 'checked_by', $4::text, 'checked_at', now()), updated_at = now()
               where id = $1""", case["id"], info, match, claims["sub"])
        return await _company_view(conn, tenant_id)


@router.post("/tenants/{tenant_id}/verification/documents", status_code=201)
async def company_upload(tenant_id: UUID, type_id: str = Form(...), file: UploadFile = File(...),
                         claims: dict = Depends(current_claims)):
    await _company_admin(claims, tenant_id)
    async with system_tx() as conn:
        case = await _case(conn, tenant_id=tenant_id)
        return await _store(conn, case, type_id, file, claims["sub"], await _types(conn, "company"))


@router.get("/tenants/{tenant_id}/verification/documents/{doc_id}/file")
async def company_file(tenant_id: UUID, doc_id: UUID, claims: dict = Depends(current_claims)):
    await _company_admin(claims, tenant_id)
    async with system_tx() as conn:
        return await _file(conn, doc_id, "c.tenant_id = $2", tenant_id)


@router.post("/tenants/{tenant_id}/verification/submit")
async def company_submit(tenant_id: UUID, claims: dict = Depends(current_claims)):
    await _company_admin(claims, tenant_id)
    async with system_tx() as conn:
        case = await _case(conn, tenant_id=tenant_id)
        data = case["data"] or {}
        extra = []
        lookup = data.get("cnpj_lookup")
        if not lookup:
            extra.append("consulta do CNPJ")
        elif lookup.get("situacao") != "ATIVA":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"O CNPJ está com situação {lookup.get('situacao') or 'desconhecida'} na Receita")
        types = await _types(conn, "company")
        if lookup and not data.get("partner_match"):   # sem vínculo com o QSA, a procuração passa a ser obrigatória
            types = [t | {"required": True} if t["id"] == "procuracao" else t for t in types]
        return await _submit(conn, case, types, extra)


# ---------------------------------------------------------------- backoffice: fila de análise
async def _reviewer(claims: dict, permission: str = "verification.review") -> None:
    async with user_tx(claims) as conn:
        await staff.require(conn, permission)


@router.get("/admin/verification")
async def queue(status_: Literal["pending", "rejected", "verified", "expired", "suspended", "none", "all"] = "pending",
                subject: Literal["company", "professional", "all"] = "all", claims: dict = Depends(current_claims)):
    await _reviewer(claims)
    async with system_tx() as conn:
        rows = await conn.fetch(
            """select c.id, c.subject, c.status, c.submitted_at, c.decided_at, c.decision_note,
                      coalesce(t.name, p.full_name) as name, c.data -> 'cnpj_lookup' ->> 'cnpj' as cnpj,
                      (c.data ->> 'partner_match')::boolean as partner_match,
                      (select count(*) from verification.documents d where d.case_id = c.id and d.status = 'pending') as docs_pending,
                      extract(epoch from now() - c.submitted_at) / 3600 as waiting_hours
               from verification.cases c
               left join platform.tenants t on t.id = c.tenant_id
               left join identity.user_profiles p on p.user_id = c.user_id
               where ($1 = 'all' or c.status = $1) and ($2 = 'all' or c.subject = $2)
               order by c.submitted_at nulls last limit 200""", status_, subject)
        counts = await conn.fetch("select status, count(*) as n from verification.cases group by status")
    return {"items": [dict(r) | {"waiting_hours": round(float(r["waiting_hours"] or 0), 1),
                                 "status_label": STATUS_LABEL[r["status"]]} for r in rows],
            "counts": {r["status"]: r["n"] for r in counts}}


@router.get("/admin/verification/{case_id}")
async def case_detail(case_id: UUID, claims: dict = Depends(current_claims)):
    await _reviewer(claims)
    async with system_tx() as conn:
        case = await conn.fetchrow("select * from verification.cases where id = $1", case_id)
        if case is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Caso não encontrado")
        if case["subject"] == "company":
            who = await conn.fetchrow(
                """select t.name, (select m.user_id from identity.memberships m where m.tenant_id = t.id
                                    and m.role = 'tenant_admin' and m.active order by m.created_at limit 1) as admin_id
                   from platform.tenants t where t.id = $1""", case["tenant_id"])
            admin = await conn.fetchrow("select full_name, cpf from identity.user_profiles where user_id = $1",
                                        who["admin_id"]) if who and who["admin_id"] else None
            subject = {"name": who["name"] if who else None,
                       "responsible": admin["full_name"] if admin else None,
                       "responsible_cpf": f"***.{admin['cpf'][3:6]}.{admin['cpf'][6:9]}-**" if admin else None}
            types = await _types(conn, "company")
        else:
            p = await conn.fetchrow(
                """select u.full_name, u.cpf, pr.city, pr.state, pr.status as profile_status,
                          array(select a.name from professionals.profile_areas pa join professionals.areas a
                                on a.id = pa.area_id where pa.user_id = u.user_id) as areas
                   from identity.user_profiles u left join professionals.profiles pr on pr.user_id = u.user_id
                   where u.user_id = $1""", case["user_id"])
            subject = dict(p) if p else {}
            if subject.get("cpf"):
                c = subject["cpf"]
                subject["cpf"] = f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}"   # a análise precisa conferir o CPF no documento
            types = await _types(conn, "professional", case["user_id"])
        reasons = await conn.fetch("select id, text from verification.reject_reasons order by sort")
        history = await conn.fetch(
            """select action, created_at, new_data -> 'status' as status, new_data -> 'decision_note' as note
               from audit.events where entity = 'verification.cases' and entity_id = $1
               order by created_at desc limit 20""", case_id)
        out = _payload(case, types, await _documents(conn, case_id))
    return out | {"subject_type": case["subject"], "subject": subject, "reasons": [dict(r) for r in reasons],
                  "history": [dict(h) for h in history]}


@router.get("/admin/verification/documents/{doc_id}/file")
async def review_file(doc_id: UUID, claims: dict = Depends(current_claims)):
    await _reviewer(claims)
    async with system_tx() as conn:
        resp = await _file(conn, doc_id, "true")
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id)
               values ($1::uuid, $2::uuid, 'VERIFICATION_DOC_VIEWED', 'verification.documents', $3)""",
            ZERO, claims["sub"], doc_id)
    return resp


class DocDecisionIn(BaseModel):
    action: Literal["approve", "reject"]
    reason_id: str | None = None
    note: str | None = Field(default=None, max_length=500)
    expires_at: date | None = None     # validade do documento, quando a análise lê a data nele


@router.post("/admin/verification/documents/{doc_id}")
async def decide_document(doc_id: UUID, body: DocDecisionIn, claims: dict = Depends(current_claims)):
    await _reviewer(claims)
    async with system_tx() as conn:
        d = await conn.fetchrow(
            """select d.*, t.validity_months, c.status as case_status from verification.documents d
               join verification.document_types t on t.id = d.type_id
               join verification.cases c on c.id = d.case_id where d.id = $1""", doc_id)
        if d is None or d["status"] == "replaced":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Documento não encontrado")
        if body.action == "approve":
            exp = body.expires_at or (add_months(date.today(), d["validity_months"]) if d["validity_months"] else None)
            await conn.execute(
                """update verification.documents set status = 'approved', reject_reason = null, expires_at = $2,
                   decided_by = $3::uuid, decided_at = now() where id = $1""", doc_id, exp, claims["sub"])
        else:
            reason = await conn.fetchval("select text from verification.reject_reasons where id = $1", body.reason_id)
            if reason is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha o motivo da recusa")
            text = reason + (f": {body.note.strip()}" if body.note and body.note.strip() else "")
            await conn.execute(
                """update verification.documents set status = 'rejected', reject_reason = $2,
                   decided_by = $3::uuid, decided_at = now() where id = $1""", doc_id, text, claims["sub"])
    return {"ok": True}


class CaseDecisionIn(BaseModel):
    action: Literal["approve", "reject", "suspend", "reinstate"]
    note: str | None = Field(default=None, max_length=1000)


@router.post("/admin/verification/{case_id}")
async def decide_case(case_id: UUID, body: CaseDecisionIn, claims: dict = Depends(current_claims)):
    await _reviewer(claims)
    async with system_tx() as conn:
        case = await conn.fetchrow("select * from verification.cases where id = $1 for update", case_id)
        if case is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Caso não encontrado")
        types = await (_types(conn, "company") if case["subject"] == "company"
                       else _types(conn, "professional", case["user_id"]))
        docs = await _documents(conn, case_id)
        new = {"approve": "verified", "reject": "rejected", "suspend": "suspended", "reinstate": "verified"}[body.action]
        if body.action == "approve":
            if case["status"] != "pending":
                raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para aprovar um caso em análise")
            pending = _missing(types, docs, ok=("approved",))
            if pending:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    "Aprove cada documento obrigatório antes: " + ", ".join(pending))
            if case["subject"] == "company":
                lookup = (case["data"] or {}).get("cnpj_lookup") or {}
                if lookup.get("situacao") != "ATIVA":
                    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CNPJ não está ativo na Receita")
        elif body.action == "reject":
            if case["status"] != "pending":
                raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para devolver um caso em análise")
            if not body.note and not any(d["status"] == "rejected" for d in docs):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    "Recuse ao menos um documento ou escreva o que precisa corrigir")
        elif body.action == "suspend":
            if not body.note:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escreva o motivo da suspensão")
        elif case["status"] != "suspended":
            raise HTTPException(status.HTTP_409_CONFLICT, "O caso não está suspenso")
        await conn.execute(
            """update verification.cases set status = $2, decided_at = now(), decided_by = $3::uuid,
               decision_note = $4, updated_at = now() where id = $1""", case_id, new, claims["sub"], body.note)
        await _notify_decision(conn, case, new, body.note)
    return {"ok": True, "status": new}


async def _notify_decision(conn, case, new: str, note: str | None) -> None:
    msgs = {
        "verified": ("Verificação aprovada", "Sua verificação foi aprovada pela Tavat.", "Abrir a Tavat"),
        "rejected": ("Verificação: falta corrigir", "A análise da Tavat pediu correções na sua verificação. "
                     "Veja o que precisa reenviar." + (f" Observação: {note}" if note else ""), "Ver o que falta"),
        "suspended": ("Verificação suspensa", "Sua verificação foi suspensa pela Tavat. "
                      + (f"Motivo: {note}. " if note else "") + "Fale com o suporte se tiver dúvida.", "Abrir a Tavat"),
    }
    subject, body, cta = msgs[new]
    if case["subject"] == "company":
        if new == "verified":
            body = "A Tavat verificou sua empresa. Agora vocês podem publicar vagas no marketplace."
        await notify_admins(conn, case["tenant_id"], template=f"verification_{new}", subject=subject, body=body,
                            cta=cta, path="/verificacao")
    else:
        if new == "verified":
            body = "A Tavat verificou sua identidade. Agora você pode se candidatar às vagas."
        await notify_user(conn, case["user_id"], template=f"verification_{new}", subject=subject, body=body,
                          cta=cta, path="/verificacao")


# ---------------------------------------------------------------- backoffice: tipos de documento
@router.get("/admin/verification-types")
async def list_types(claims: dict = Depends(current_claims)):
    await _reviewer(claims)
    async with system_tx() as conn:
        rows = await conn.fetch(
            """select t.*, a.name as area from verification.document_types t
               left join professionals.areas a on a.id = t.area_id order by t.subject, t.sort, t.name""")
        areas = await conn.fetch("select id, name from professionals.areas order by name")
    return {"items": [dict(r) for r in rows], "areas": [dict(a) for a in areas]}


class TypeIn(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_]{3,40}$")
    name: str = Field(min_length=3, max_length=80)
    subject: Literal["company", "professional"]
    area_id: int | None = None
    required: bool = True
    validity_months: int | None = Field(default=None, ge=1, le=120)
    formats: list[Literal["pdf", "jpg", "png"]] = Field(min_length=1)
    capture: Literal["upload", "camera_document", "camera_selfie"] = "upload"
    review: Literal["manual", "provider"] = "manual"
    description: str | None = Field(default=None, max_length=300)
    active: bool = True
    sort: int = Field(default=100, ge=0, le=999)


@router.put("/admin/verification-types/{type_id}")
async def save_type(type_id: str, body: TypeIn, claims: dict = Depends(current_claims)):
    """Cria ou altera um tipo. Tipos em uso não são apagados: desative para parar de pedir."""
    await _reviewer(claims, "verification.types")
    if type_id != body.id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "O código do tipo não muda")
    async with system_tx() as conn:
        await conn.execute(
            """insert into verification.document_types (id, name, subject, area_id, required, validity_months, formats,
                                                         capture, review, description, active, sort)
               values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
               on conflict (id) do update set name = excluded.name, area_id = excluded.area_id,
                 required = excluded.required, validity_months = excluded.validity_months, formats = excluded.formats,
                 capture = excluded.capture, review = excluded.review, description = excluded.description,
                 active = excluded.active, sort = excluded.sort""",
            body.id, body.name, body.subject, body.area_id, body.required, body.validity_months, body.formats,
            body.capture, body.review, body.description, body.active, body.sort)
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, new_data)
               values ($1::uuid, $2::uuid, 'VERIFICATION_TYPE_SAVED', 'verification.document_types', $3::jsonb)""",
            ZERO, claims["sub"], body.model_dump())
    return {"ok": True}
