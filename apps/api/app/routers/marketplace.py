"""Marketplace (anexo 1): profissionais, vagas, candidaturas, aceite imediato, trabalhos e avaliações."""

from datetime import date, time, timedelta
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from .. import inbox, waves
from ..auth import current_claims
from ..billing import require_plan
from ..db import system_tx, user_tx
from ..scheduling.gaps import STRUCTURAL_MAX_WEEKS, blocked_message, structural_streak
from ..scheduling.service import fmt_time

router = APIRouter(tags=["marketplace"])
NEW_JOB_PUSH_LIMIT = 30   # vaga por candidatura avisa os 30 mais compatíveis; aceite imediato usa as ondas (waves.py)


def _rows(rows) -> list[dict]:
    out = []
    for r in rows:
        d = dict(r)
        for k, v in d.items():
            if isinstance(v, time):
                d[k] = fmt_time(v)
        out.append(d)
    return out


async def _staff_marketplace(conn, tenant_id: UUID):
    """Publicar no marketplace exige o marketplace ativado pela empresa (termos próprios aceitos) e a empresa
    verificada. Não depende da assinatura da escala: são produtos separados (docs/estudo-escala-e-marketplace.md)."""
    await _staff(conn, tenant_id)
    st = await activation_state(conn, tenant_id)
    if not st["active"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "O marketplace não está ativado para a sua empresa. O admin da empresa ativa em Vagas.")
    if st["terms_outdated"]:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Há uma nova versão dos termos do marketplace. O admin da empresa aceita em Vagas.")
    if not await conn.fetchval("select verification.tenant_verified($1)", tenant_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Sua empresa precisa ser verificada pela Tavat para usar o marketplace. "
                            "O admin da empresa envia os documentos na tela Verificação.")


async def _staff(conn, tenant_id: UUID):
    if not await conn.fetchval("select marketplace.is_company_staff($1)", tenant_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta empresa")


# ---------------------------------------------------------------- ativação (produto à parte)
async def activation_state(conn, tenant_id: UUID) -> dict:
    a = await conn.fetchrow(
        """select a.activated_at, a.deactivated_at, d.version as accepted_version,
                  (select full_name from identity.user_profiles u where u.user_id = a.activated_by) as activated_by
           from marketplace.activations a join platform.legal_documents d on d.id = a.document_id
           where a.tenant_id = $1""", tenant_id)
    cur = await conn.fetchrow("select id, version, title, summary from platform.legal_current where kind = 'marketplace'")
    active = bool(a and a["deactivated_at"] is None)
    return {"active": active, "activated_at": a["activated_at"] if a else None,
            "activated_by": a["activated_by"] if a else None,
            "deactivated_at": a["deactivated_at"] if a else None,
            "accepted_version": a["accepted_version"] if a else None,
            "terms": dict(cur) if cur else None,
            "terms_outdated": bool(active and cur and a["accepted_version"] != cur["version"])}


async def _tenant_admin(conn, tenant_id: UUID):
    if not await conn.fetchval("select identity.has_role($1, array['tenant_admin'])", tenant_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só o admin da empresa ativa ou desativa o marketplace")


@router.get("/tenants/{tenant_id}/marketplace")
async def marketplace_status(tenant_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _staff(conn, tenant_id)
        st = await activation_state(conn, tenant_id)
        st["verified"] = await conn.fetchval("select verification.tenant_verified($1)", tenant_id)
        st["can_manage"] = await conn.fetchval("select identity.has_role($1, array['tenant_admin'])", tenant_id)
    return st


class ActivateIn(BaseModel):
    document_id: UUID   # versão dos termos do marketplace que o admin leu e aceitou


@router.post("/tenants/{tenant_id}/marketplace/activate")
async def activate_marketplace(tenant_id: UUID, body: ActivateIn, claims: dict = Depends(current_claims)):
    """O admin aceita os termos do marketplace em nome da empresa. Também serve para aceitar uma versão nova."""
    async with user_tx(claims) as conn:
        await _tenant_admin(conn, tenant_id)
        current = await conn.fetchval("select id from platform.legal_current where kind = 'marketplace'")
        if current != body.document_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "Há uma versão mais nova dos termos. Recarregue a página.")
    async with system_tx() as conn:
        await conn.execute(
            """insert into marketplace.activations (tenant_id, document_id, activated_by)
               values ($1, $2, $3::uuid)
               on conflict (tenant_id) do update set document_id = excluded.document_id,
                 activated_by = excluded.activated_by, activated_at = now(), deactivated_at = null,
                 deactivated_by = null""", tenant_id, body.document_id, claims["sub"])
        await conn.execute(
            """insert into identity.legal_acceptances (user_id, document_id) values ($1::uuid, $2)
               on conflict do nothing""", claims["sub"], body.document_id)
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
               values ($1, $2::uuid, 'MARKETPLACE_ACTIVATED', 'marketplace.activations', $1, $3)""",
            tenant_id, claims["sub"], {"document_id": str(body.document_id)})
        return await activation_state(conn, tenant_id)


@router.post("/tenants/{tenant_id}/marketplace/deactivate")
async def deactivate_marketplace(tenant_id: UUID, claims: dict = Depends(current_claims)):
    """Desativa: nada novo é publicado. Vagas já publicadas seguem até serem concluídas ou canceladas."""
    async with user_tx(claims) as conn:
        await _tenant_admin(conn, tenant_id)
    async with system_tx() as conn:
        await conn.execute(
            """update marketplace.activations set deactivated_at = now(), deactivated_by = $2::uuid
               where tenant_id = $1 and deactivated_at is null""", tenant_id, claims["sub"])
        await conn.execute(
            """insert into audit.events (tenant_id, actor_id, action, entity, entity_id)
               values ($1, $2::uuid, 'MARKETPLACE_DEACTIVATED', 'marketplace.activations', $1)""",
            tenant_id, claims["sub"])
        return await activation_state(conn, tenant_id)


# ---------------------------------------------------------------- catálogos
@router.get("/areas")
async def areas(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        return [dict(r) for r in await conn.fetch("select id, slug, name from professionals.areas order by name")]


@router.get("/cep/{cep}")
async def cep_lookup(cep: str, claims: dict = Depends(current_claims)):
    """Só com login (não vira proxy aberto da BrasilAPI). O navegador não fala com o serviço externo."""
    from .. import kyc
    from ..signups import digits
    cep = digits(cep)
    if len(cep) != 8:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CEP precisa ter 8 dígitos")
    return await kyc.lookup_cep(cep)


@router.get("/cities")
async def cities(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        return [dict(r) for r in await conn.fetch("select name, state from platform.cities order by name")]


# ---------------------------------------------------------------- perfil profissional
class Slot(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start_time: time
    end_time: time


class ProfessionalIn(BaseModel):
    headline: str | None = Field(None, max_length=120)
    bio: str | None = Field(None, max_length=1000)
    city: str
    state: str = Field(min_length=2, max_length=2)
    max_distance_km: int = Field(15, ge=1, le=500)
    daily_rate: float | None = Field(None, ge=0)
    hourly_rate: float | None = Field(None, ge=0)
    area_ids: list[int] = Field(min_length=1)
    slots: list[Slot] = Field(default_factory=list)
    share_availability: bool = True
    active: bool = True
    # não receber nem ver vagas abaixo da própria diária (o preço também é do profissional)
    hide_below_rate: bool | None = None


async def _professional(conn, user_id: str) -> dict | None:
    p = await conn.fetchrow("select * from professionals.profiles where user_id = $1::uuid", user_id)
    if p is None:
        return None
    areas = await conn.fetch(
        "select a.id, a.name from professionals.profile_areas pa join professionals.areas a on a.id = pa.area_id "
        "where pa.user_id = $1::uuid order by a.name", user_id)
    slots = await conn.fetch(
        "select weekday, start_time, end_time from availability.weekly_slots where user_id = $1::uuid "
        "order by weekday, start_time", user_id)
    consent = await conn.fetchval(
        "select shared_with_marketplace from availability.sharing_consents where user_id = $1::uuid", user_id)
    rating = await conn.fetchrow("select * from matching.rating($1::uuid)", user_id)
    return {
        "headline": p["headline"], "bio": p["bio"], "city": p["city"], "state": p["state"],
        "max_distance_km": p["max_distance_km"], "status": p["status"],
        "daily_rate": float(p["daily_rate"]) if p["daily_rate"] is not None else None,
        "hourly_rate": float(p["hourly_rate"]) if p["hourly_rate"] is not None else None,
        "hide_below_rate": p["hide_below_rate"],
        "areas": [dict(a) for a in areas], "slots": _rows(slots), "share_availability": bool(consent),
        "avg_rating": float(rating["avg_rating"]) if rating["avg_rating"] is not None else None,
        "jobs_done": rating["jobs_done"],
    }


@router.get("/me/professional")
async def get_professional(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        return {"profile": await _professional(conn, claims["sub"])}


@router.put("/me/professional")
async def put_professional(body: ProfessionalIn, claims: dict = Depends(current_claims)):
    uid = claims["sub"]
    async with user_tx(claims) as conn:
        loc = await conn.fetchval("select platform.city_location($1, $2)", body.city, body.state)
        await conn.execute(
            """insert into professionals.profiles (user_id, headline, bio, city, state, location, max_distance_km,
                 daily_rate, hourly_rate, status, hide_below_rate)
               values ($1::uuid, $2, $3, $4, upper($5), $6, $7, $8, $9, $10, coalesce($11, false))
               on conflict (user_id) do update set headline = excluded.headline, bio = excluded.bio,
                 city = excluded.city, state = excluded.state, location = excluded.location,
                 max_distance_km = excluded.max_distance_km, daily_rate = excluded.daily_rate,
                 hourly_rate = excluded.hourly_rate,
                 hide_below_rate = coalesce($11, professionals.profiles.hide_below_rate),
                 status = case when professionals.profiles.status = 'blocked' then 'blocked' else excluded.status end""",
            uid, body.headline, body.bio, body.city, body.state, loc, body.max_distance_km, body.daily_rate,
            body.hourly_rate, "active" if body.active else "paused", body.hide_below_rate)
        await conn.execute("delete from professionals.profile_areas where user_id = $1::uuid", uid)
        await conn.execute(
            "insert into professionals.profile_areas (user_id, area_id) select $1::uuid, unnest($2::smallint[])",
            uid, body.area_ids)
        await conn.execute("delete from availability.weekly_slots where user_id = $1::uuid", uid)
        for s in body.slots:
            if s.end_time <= s.start_time:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Horário de disponibilidade inválido")
            await conn.execute(
                "insert into availability.weekly_slots (user_id, weekday, start_time, end_time) values ($1::uuid, $2, $3, $4)",
                uid, s.weekday, s.start_time, s.end_time)
        await conn.execute(
            """insert into availability.sharing_consents (user_id, shared_with_marketplace, consented_at, revoked_at)
               values ($1::uuid, $2, case when $2 then now() end, case when not $2 then now() end)
               on conflict (user_id) do update set shared_with_marketplace = $2,
                 consented_at = case when $2 then now() else availability.sharing_consents.consented_at end,
                 revoked_at = case when not $2 then now() end""", uid, body.share_availability)
        return {"profile": await _professional(conn, uid)}


# ---------------------------------------------------------------- dados para receber (DEC-FIN-E)
# Repasse por Pix sempre na chave do próprio titular: o CPF do cadastro ou o CNPJ do MEI. Os mesmos campos servem
# para abrir a subconta do Asaas no modelo 2 (POST /v3/accounts) sem pedir nada de novo.
class PayoutIn(BaseModel):
    birth_date: date
    postal_code: str = Field(min_length=8, max_length=9)
    street: str = Field(min_length=2, max_length=200)
    address_number: str = Field(min_length=1, max_length=20)
    complement: str | None = Field(None, max_length=100)
    district: str = Field(min_length=2, max_length=100)
    address_city: str = Field(min_length=2, max_length=100)
    address_state: str = Field(min_length=2, max_length=2)
    monthly_income: float = Field(gt=0, le=10_000_000)
    mei_cnpj: str | None = None
    pix_key_type: Literal["cpf", "cnpj"] = "cpf"
    pix_confirmed: bool


def _mask(doc: str) -> str:
    return f"{doc[:3]}.***.***-{doc[-2:]}" if len(doc) == 11 else f"{doc[:2]}.***.***/****-{doc[-2:]}"


async def _payout(conn, uid: str) -> dict | None:
    row = await conn.fetchrow(
        """select p.*, u.cpf from professionals.payout_profiles p join identity.user_profiles u on u.user_id = p.user_id
           where p.user_id = $1::uuid""", uid)
    if row is None:
        return None
    d = {k: row[k] for k in ("birth_date", "postal_code", "street", "address_number", "complement", "district",
                             "address_city", "address_state", "mei_cnpj", "pix_key_type")}
    d["monthly_income"] = float(row["monthly_income"])
    d["pix_key"] = _mask(row["mei_cnpj"] if row["pix_key_type"] == "cnpj" else row["cpf"])   # nunca o documento inteiro
    return d


@router.get("/me/professional/payout")
async def get_payout(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        return {"payout": await _payout(conn, claims["sub"])}


@router.put("/me/professional/payout")
async def put_payout(body: PayoutIn, claims: dict = Depends(current_claims)):
    from ..signups import cnpj_ok, digits
    uid = claims["sub"]
    today = date.today()
    age = today.year - body.birth_date.year - ((today.month, today.day) < (body.birth_date.month, body.birth_date.day))
    if age < 18 or age > 100:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Para trabalhar pela Tavat é preciso ter 18 anos ou mais")
    cep = digits(body.postal_code)
    if len(cep) != 8:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CEP inválido")
    mei = digits(body.mei_cnpj) or None
    if mei and not cnpj_ok(mei):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CNPJ do MEI inválido")
    if body.pix_key_type == "cnpj" and not mei:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Chave Pix por CNPJ só para quem é MEI")
    if not body.pix_confirmed:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Confirme que o documento escolhido é uma chave Pix sua: o repasse vai para ela")
    async with user_tx(claims) as conn:
        if not await conn.fetchval("select 1 from professionals.profiles where user_id = $1::uuid", uid):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Crie seu perfil profissional antes")
        await conn.execute(
            """insert into professionals.payout_profiles (user_id, birth_date, postal_code, street, address_number,
                 complement, district, address_city, address_state, monthly_income, mei_cnpj, pix_key_type, pix_confirmed_at)
               values ($1::uuid, $2, $3, $4, $5, $6, $7, $8, upper($9), $10, $11, $12, now())
               on conflict (user_id) do update set birth_date = excluded.birth_date, postal_code = excluded.postal_code,
                 street = excluded.street, address_number = excluded.address_number, complement = excluded.complement,
                 district = excluded.district, address_city = excluded.address_city,
                 address_state = excluded.address_state, monthly_income = excluded.monthly_income,
                 mei_cnpj = excluded.mei_cnpj, pix_key_type = excluded.pix_key_type,
                 pix_confirmed_at = now(), updated_at = now()""",
            uid, body.birth_date, cep, body.street.strip(), body.address_number.strip(),
            (body.complement or "").strip() or None, body.district.strip(), body.address_city.strip(),
            body.address_state, body.monthly_income, mei, body.pix_key_type)
        return {"payout": await _payout(conn, uid)}


# ---------------------------------------------------------------- lado do profissional
@router.get("/me/opportunities")
async def feed(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        return _rows(await conn.fetch("select * from matching.feed(100)"))


class ApplyIn(BaseModel):
    message: str | None = Field(None, max_length=500)


@router.post("/opportunities/{opportunity_id}/apply", status_code=201)
async def apply(opportunity_id: UUID, body: ApplyIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        o = await conn.fetchrow("select tenant_id, title, team_id, branch_id, work_date, fill_mode "
                                "from marketplace.opportunities where id = $1", opportunity_id)
        tenant = o["tenant_id"] if o else None
        if tenant is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Vaga não encontrada ou indisponível para você")
        if o["fill_mode"] == "instant":
            raise HTTPException(status.HTTP_409_CONFLICT, "Esta vaga é de aceite imediato: toque em Aceitar")
        try:
            aid = await conn.fetchval(
                """insert into marketplace.applications (tenant_id, opportunity_id, professional_id, message)
                   values ($1, $2, $3::uuid, $4) returning id""", tenant, opportunity_id, claims["sub"], body.message)
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, "Você já se candidatou a esta vaga") from exc
        except asyncpg.CheckViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, exc.args[0] if exc.args else "Candidatura não permitida") from exc
        except asyncpg.InsufficientPrivilegeError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Ative seu perfil profissional para se candidatar") from exc
    async with system_tx() as conn:
        who = await conn.fetchval("select matching.display_name($1::uuid)", claims["sub"])
        await inbox.add(await inbox.company_staff(conn, tenant, team_id=o["team_id"], branch_id=o["branch_id"]),
                        kind="application_new", tenant_id=tenant, path="/vagas", conn=conn,
                        title=f"Nova candidatura: {o['title']}",
                        body=f"{who} se candidatou para {o['work_date'].strftime('%d/%m')}. Veja o perfil e decida.",
                        data={"opportunity_id": str(opportunity_id), "application_id": str(aid)})
    return {"id": str(aid)}


def _db_error(exc: Exception) -> str:
    return (exc.args[0] if exc.args else "Não foi possível agora").split("\n")[0]


async def recurrence_notice(conn, professional_id: str, tenant_id, work_date, start_time=None,
                            team_id=None, branch_id=None) -> None:
    """Avisa a empresa quando um profissional chega a 80% de algum limite de recorrência com ela.

    Os limites mantêm o trabalho eventual (docs/modelo-intermediacao-anexo-respostas.md, 2.2). Com o trabalho já
    criado, as contagens de marketplace.recurrence incluem um trabalho hipotético a mais: por isso o "- 1" nelas.
    As sequências (semanas e mesmo horário) já contam a semana do trabalho, então são as reais.
    """
    r = await conn.fetchrow(
        """select r.week_jobs - 1 as week_jobs, r.jobs_30d - 1 as jobs_30d, r.jobs_90d - 1 as jobs_90d,
                  r.week_streak, r.slot_streak, l.*
             from marketplace.recurrence($1::uuid, $2::uuid, $3, $4) r cross join marketplace.rules l""",
        professional_id, tenant_id, work_date, start_time)
    checks = [
        ("week_jobs", "max_jobs_week", "{n} de {m} trabalhos permitidos na semana"),
        ("jobs_30d", "max_jobs_30d", "{n} de {m} trabalhos permitidos em 30 dias"),
        ("jobs_90d", "max_jobs_90d", "{n} de {m} trabalhos permitidos em 90 dias"),
        ("week_streak", "max_consecutive_weeks", "{n} de {m} semanas seguidas permitidas"),
        ("slot_streak", "max_same_slot_streak", "{n} de {m} vezes seguidas no mesmo dia e horário"),
    ]
    near = [(key, text.format(n=r[key], m=r[lim])) for key, lim, text in checks
            if r[key] >= float(r["warn_ratio"]) * r[lim]]
    if not near:
        return
    week = work_date.isocalendar()
    dedupe = f"recurrence:{professional_id}:{tenant_id}:{week.year}-{week.week}:{','.join(k for k, _ in near)}"
    if not await inbox.once(dedupe, conn=conn):
        return
    who = await conn.fetchval("select matching.display_name($1::uuid)", professional_id)
    await inbox.add(await inbox.company_staff(conn, tenant_id, team_id=team_id, branch_id=branch_id),
                    kind="recurrence_near_limit", tenant_id=tenant_id, path="/vagas", conn=conn, push=False,
                    title=f"{who} está perto do limite com a sua empresa",
                    body=f"{who} chegou a {'; '.join(t for _, t in near)}. Os limites mantêm o trabalho eventual e "
                         "protegem a sua empresa. Se a demanda se repete, o caminho é ter alguém na equipe, com "
                         "carteira: fixo ou intermitente.")


@router.post("/opportunities/{opportunity_id}/accept", status_code=201)
async def accept(opportunity_id: UUID, claims: dict = Depends(current_claims)):
    """Aceite imediato: quem aceitar primeiro leva. Pode desfazer em até 5 minutos sem penalidade."""
    async with user_tx(claims) as conn:
        try:
            eid = await conn.fetchval("select marketplace.instant_accept($1)", opportunity_id)
        except asyncpg.NoDataFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Vaga não encontrada") from exc
        except asyncpg.CheckViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _db_error(exc)) from exc
    async with system_tx() as conn:
        g = await conn.fetchrow(
            """select o.tenant_id, o.title, o.team_id, o.branch_id, o.work_date, o.start_time,
                      matching.display_name($2::uuid) as who
               from marketplace.opportunities o where o.id = $1""", opportunity_id, claims["sub"])
        await inbox.add(await inbox.company_staff(conn, g["tenant_id"], team_id=g["team_id"], branch_id=g["branch_id"]),
                        kind="offer_accepted", tenant_id=g["tenant_id"], path="/vagas", conn=conn,
                        title=f"{g['who']} aceitou: {g['title']}",
                        body=f"Trabalho confirmado para {g['work_date'].strftime('%d/%m')} às "
                             f"{g['start_time'].strftime('%H:%M')}.",
                        data={"opportunity_id": str(opportunity_id), "engagement_id": str(eid)})
        await recurrence_notice(conn, claims["sub"], g["tenant_id"], g["work_date"], g["start_time"],
                                g["team_id"], g["branch_id"])
    return {"engagement_id": str(eid), "undo_seconds": 300}


@router.post("/opportunities/{opportunity_id}/decline")
async def decline(opportunity_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await conn.execute("select marketplace.decline_offer($1)", opportunity_id)
    return {"ok": True}


@router.post("/me/engagements/{engagement_id}/undo")
async def undo(engagement_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        try:
            opp = await conn.fetchval("select marketplace.undo_accept($1)", engagement_id)
        except asyncpg.NoDataFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Trabalho não encontrado") from exc
        except asyncpg.CheckViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _db_error(exc)) from exc
    async with system_tx() as conn:
        o = await conn.fetchrow("select tenant_id, title, team_id, branch_id from marketplace.opportunities where id = $1",
                                opp)
        who = await conn.fetchval("select matching.display_name($1::uuid)", claims["sub"])
        await inbox.add(await inbox.company_staff(conn, o["tenant_id"], team_id=o["team_id"], branch_id=o["branch_id"]),
                        kind="offer_undone", tenant_id=o["tenant_id"], path="/vagas", conn=conn,
                        title=f"{who} desistiu: {o['title']}",
                        body="Desistiu nos primeiros 5 minutos. A vaga voltou a ficar aberta para outros profissionais.",
                        data={"opportunity_id": str(opp)})
    return {"ok": True}


@router.post("/applications/{application_id}/withdraw")
async def withdraw(application_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        r = await conn.execute(
            "update marketplace.applications set status = 'withdrawn' where id = $1 and professional_id = $2::uuid "
            "and status = 'applied'", application_id, claims["sub"])
    if r.endswith(" 0"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Candidatura não pode ser retirada")
    return {"ok": True}


@router.get("/me/engagements")
async def my_engagements(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        return _rows(await conn.fetch("select * from matching.my_engagements()"))


class ProActionIn(BaseModel):
    action: Literal["check_out", "review"]
    rating: int | None = Field(None, ge=1, le=5)
    comment: str | None = Field(None, max_length=1000)


async def _tell_company(conn, engagement_id, kind: str, title: str, body: str | None = None) -> None:
    """Avisa a equipe da empresa sobre um trabalho. {who} no título vira o nome do profissional."""
    g = await conn.fetchrow(
        """select g.tenant_id, o.id as opportunity_id, o.title, o.team_id, o.branch_id,
                  matching.display_name(g.professional_id) as who
           from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
           where g.id = $1""", engagement_id)
    await inbox.add(await inbox.company_staff(conn, g["tenant_id"], team_id=g["team_id"], branch_id=g["branch_id"]),
                    kind=kind, tenant_id=g["tenant_id"], path="/vagas", conn=conn,
                    title=title.format(who=g["who"], title=g["title"]), body=body or g["title"],
                    data={"engagement_id": str(engagement_id), "opportunity_id": str(g["opportunity_id"])})


@router.post("/me/engagements/{engagement_id}")
async def professional_action(engagement_id: UUID, body: ProActionIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        try:
            await conn.fetchval("select matching.professional_action($1, $2, $3, $4)",
                                engagement_id, body.action, body.rating, body.comment)
        except (asyncpg.CheckViolationError, asyncpg.NoDataFoundError, asyncpg.UniqueViolationError) as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, "Ação não permitida agora") from exc
    if body.action == "check_out":
        async with system_tx() as conn:
            await _tell_company(conn, engagement_id, "engagement_check_out", "{who} encerrou o turno")
    return {"ok": True}


class CheckInIn(BaseModel):
    """Chegada: a localização do aparelho (a até 200 m da unidade) ou o código de 4 dígitos do gerente."""
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    code: str | None = Field(None, pattern=r"^\d{4}$")


@router.post("/me/engagements/{engagement_id}/check-in")
async def check_in(engagement_id: UUID, body: CheckInIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        try:
            method = await conn.fetchval("select matching.check_in($1, $2, $3, $4)",
                                         engagement_id, body.lat, body.lng, body.code)
        except asyncpg.NoDataFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Trabalho não encontrado") from exc
        except asyncpg.CheckViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _db_error(exc)) from exc
        late = await conn.fetchval("select late from engagements.engagements where id = $1", engagement_id)
    async with system_tx() as conn:
        await _tell_company(conn, engagement_id, "engagement_check_in",
                            "{who} chegou" + (" com atraso" if late else ""),
                            "Chegada pelo código do local." if method == "code" else "Chegada pela localização do app.")
    return {"ok": True, "method": method, "late": late}


class CancelIn(BaseModel):
    reason: str | None = Field(None, max_length=300)


async def _fill_after_cancel(conn, opportunity_id) -> str:
    """Um posto ficou livre. Primeiro aciona a próxima reserva (se houver e ainda der tempo); senão reabre a vaga.
    Devolve 'reserve', 'reopened' ou 'full' (nenhum posto livre). A nova onda de ofertas, se for o caso, sai depois da transação."""
    rid = await conn.fetchval("select marketplace.reserve_activate($1)", opportunity_id)
    if rid:
        x = await conn.fetchrow(
            """select x.professional_id, x.tenant_id, o.title, o.work_date, o.start_time, r.reserve_response_min
               from marketplace.reserves x join marketplace.opportunities o on o.id = x.opportunity_id
               cross join marketplace.rules r where x.id = $1""", rid)
        await inbox.add([x["professional_id"]], kind="reserve_activated", tenant_id=x["tenant_id"], path="/", conn=conn,
                        title=f"Sua reserva foi acionada: {x['title']}",
                        body=f"Um posto ficou livre para {x['work_date'].strftime('%d/%m')} às "
                             f"{x['start_time'].strftime('%H:%M')}. Responda em até {x['reserve_response_min']} minutos. "
                             "Se não puder, o único efeito é não receber o valor da reserva.",
                        data={"reserve_id": str(rid), "opportunity_id": str(opportunity_id)})
        return "reserve"
    r = await conn.execute(
        """update marketplace.opportunities o set status = 'open' where id = $1 and status = 'filled'
             and (select count(*) from engagements.engagements g
                   where g.opportunity_id = o.id and g.status <> 'cancelled') < o.slots""", opportunity_id)
    return "full" if r.endswith(" 0") else "reopened"


async def _reoffer(opportunity_id) -> None:
    """Vaga de aceite imediato reaberta: oferece de novo a quem ainda não recebeu."""
    async with system_tx() as conn:
        mode = await conn.fetchval("select fill_mode from marketplace.opportunities where id = $1 and status = 'open'",
                                   opportunity_id)
    if mode == "instant":
        await waves.start(opportunity_id)


@router.post("/me/engagements/{engagement_id}/cancel")
async def professional_cancel(engagement_id: UUID, body: CancelIn, claims: dict = Depends(current_claims)):
    """Cancelamento pelo profissional depois dos 5 minutos de desfazer. Com menos de 24 h para o início, ele perde a
    prioridade da onda 1 por 7 dias (consequência compensatória, nada disciplinar; modelo-intermediacao 4.5)."""
    async with user_tx(claims) as conn:
        try:
            r = await conn.fetchrow("select * from marketplace.professional_cancel($1, $2)", engagement_id, body.reason)
        except asyncpg.NoDataFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Trabalho não encontrado") from exc
        except asyncpg.CheckViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _db_error(exc)) from exc
    async with system_tx() as conn:
        outcome = await _fill_after_cancel(conn, r["opportunity_id"])
        await _tell_company(conn, engagement_id, "engagement_cancelled_by_pro", "{who} cancelou: {title}",
                            "Acionamos a próxima reserva da vaga." if outcome == "reserve"
                            else "A vaga voltou a ficar aberta para outros profissionais.")
    if outcome == "reopened":
        await _reoffer(r["opportunity_id"])
    return {"ok": True, "late": r["late"], "outcome": outcome}


# ---------------------------------------------------------------- reserva paga (lado do profissional)
@router.get("/me/reserves/feed")
async def reserve_feed(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        return _rows(await conn.fetch("select * from matching.reserve_feed()"))


@router.get("/me/reserves")
async def my_reserves(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        return _rows(await conn.fetch("select * from matching.my_reserves()"))


@router.post("/opportunities/{opportunity_id}/reserve", status_code=201)
async def reserve(opportunity_id: UUID, claims: dict = Depends(current_claims)):
    """Reserva paga: disponibilidade só no horário da vaga, paga mesmo sem acionamento (modelo-intermediacao 4.7)."""
    async with user_tx(claims) as conn:
        try:
            rid = await conn.fetchval("select marketplace.reserve_accept($1)", opportunity_id)
        except asyncpg.NoDataFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Reserva não encontrada") from exc
        except asyncpg.CheckViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _db_error(exc)) from exc
    async with system_tx() as conn:
        o = await conn.fetchrow("select tenant_id, title, team_id, branch_id, work_date from marketplace.opportunities "
                                "where id = $1", opportunity_id)
        who = await conn.fetchval("select matching.display_name($1::uuid)", claims["sub"])
        await inbox.add(await inbox.company_staff(conn, o["tenant_id"], team_id=o["team_id"], branch_id=o["branch_id"]),
                        kind="reserve_new", tenant_id=o["tenant_id"], path="/vagas", conn=conn,
                        title=f"{who} ficou de reserva: {o['title']}",
                        body=f"Se alguém cancelar até 2 h antes, a reserva é acionada para {o['work_date'].strftime('%d/%m')}.",
                        data={"opportunity_id": str(opportunity_id), "reserve_id": str(rid)})
    return {"id": str(rid)}


@router.post("/me/reserves/{reserve_id}/release")
async def release_reserve(reserve_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        try:
            await conn.execute("select marketplace.reserve_release($1)", reserve_id)
        except asyncpg.NoDataFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Reserva não encontrada") from exc
        except asyncpg.CheckViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _db_error(exc)) from exc
    return {"ok": True}


class RespondIn(BaseModel):
    accept: bool


@router.post("/me/reserves/{reserve_id}/respond")
async def respond_reserve(reserve_id: UUID, body: RespondIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        try:
            eid = await conn.fetchval("select marketplace.reserve_respond($1, $2)", reserve_id, body.accept)
        except asyncpg.NoDataFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Reserva não encontrada") from exc
        except asyncpg.CheckViolationError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, _db_error(exc)) from exc
        opp = await conn.fetchval("select opportunity_id from marketplace.reserves where id = $1", reserve_id)
    async with system_tx() as conn:
        if eid:
            await _tell_company(conn, eid, "reserve_confirmed", "{who} assumiu o posto: {title}",
                                "A reserva acionada confirmou o trabalho.")
            outcome = None
        else:
            outcome = await _fill_after_cancel(conn, opp)
    if outcome == "reopened":
        await _reoffer(opp)
    return {"ok": True, "engagement_id": str(eid) if eid else None}


# ---------------------------------------------------------------- lado da empresa
class OpportunityIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    description: str | None = Field(None, max_length=2000)
    area_id: int
    work_date: date
    start_time: time
    end_time: time
    slots: int = Field(1, ge=1, le=200)
    daily_rate: float = Field(gt=0)
    branch_id: UUID | None = None
    team_id: UUID | None = None
    city: str | None = None
    state: str | None = None
    # instant: o primeiro que aceitar leva (modelo Uber, padrão). review: recebe candidaturas e a empresa escolhe.
    fill_mode: Literal["instant", "review"] = "instant"
    # orientações do local (onde se apresentar, segurança, uniforme por exigência sanitária): não são ordens
    site_notes: str | None = Field(None, max_length=1000)
    # reserva paga: profissionais disponíveis só no horário da vaga, acionados se alguém cancelar (opcional)
    reserve_slots: int = Field(0, ge=0, le=20)


WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


async def service_title(conn, area_id: int, work_date: date) -> str:
    """Título de vaga gerada a partir da escala: o serviço e o dia, nunca o nome da equipe de CLTs.

    A vaga é uma demanda pontual, não a ocupação de um posto da equipe (docs/modelo-intermediacao.md, 4.3).
    """
    area = await conn.fetchval("select name from professionals.areas where id = $1", area_id)
    return f"{area or 'Diária'} · {WEEKDAYS[work_date.weekday()]} {work_date.strftime('%d/%m')}"


async def create_opportunity(conn, tenant_id: UUID, body: OpportunityIn, user_id: str,
                             source: str = "manual", version_id: UUID | None = None, draft: bool = False,
                             gap_kind: str | None = None) -> UUID:
    """Grava a vaga. draft=True: rascunho, ninguém é avisado até a empresa publicar (publish_opportunity).
    gap_kind: tipo da lacuna que originou a vaga da ponte (scheduling/gaps.py); vaga manual não tem."""
    if body.end_time <= body.start_time:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Horário inválido")
    if body.work_date < date.today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data da vaga já passou")
    city, state, loc = body.city, body.state, None
    if body.branch_id:
        b = await conn.fetchrow(
            "select city, state, location from organization.branches where tenant_id = $1 and id = $2",
            tenant_id, body.branch_id)
        if b:
            city, state, loc = city or b["city"], state or b["state"], b["location"]
    if not city:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe a cidade ou a unidade da vaga")
    if loc is None:
        loc = await conn.fetchval("select platform.city_location($1, $2)", city, state)
    return await conn.fetchval(
        """insert into marketplace.opportunities (tenant_id, branch_id, team_id, area_id, title, description, work_date,
             start_time, end_time, slots, daily_rate, city, state, location, source, schedule_version_id, created_by,
             fill_mode, site_notes, status, published_at, published_by, gap_kind, reserve_slots)
           values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17::uuid, $18, $19,
                   case when $20 then 'draft' else 'open' end, case when $20 then null else now() end,
                   case when $20 then null else $17::uuid end, $21, $22)
           returning id""",
        tenant_id, body.branch_id, body.team_id, body.area_id, body.title, body.description, body.work_date,
        body.start_time, body.end_time, body.slots, body.daily_rate, city, state, loc, source, version_id, user_id,
        body.fill_mode, body.site_notes, draft, gap_kind, body.reserve_slots)


@router.get("/tenants/{tenant_id}/opportunities")
async def list_opportunities(tenant_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _staff(conn, tenant_id)
        rows = await conn.fetch(
            """select o.id, o.title, a.name as area, o.work_date, o.start_time, o.end_time, o.slots, o.daily_rate,
                      o.city, o.status, o.source, o.fill_mode, o.gap_kind,
                      (select count(*) from marketplace.applications x where x.opportunity_id = o.id and x.status = 'applied') as pending,
                      (select count(*) from engagements.engagements g where g.opportunity_id = o.id and g.status <> 'cancelled') as hired
               from marketplace.opportunities o join professionals.areas a on a.id = o.area_id
               where o.tenant_id = $1 order by o.work_date desc, o.created_at desc limit 200""", tenant_id)
    return _rows(rows)


@router.post("/tenants/{tenant_id}/opportunities", status_code=201)
async def post_opportunity(tenant_id: UUID, body: OpportunityIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _staff_marketplace(conn, tenant_id)
        oid = await create_opportunity(conn, tenant_id, body, claims["sub"])
    return await announce(oid, claims)


async def announce(oid, claims: dict) -> dict:
    """Avisa os profissionais de uma vaga recém-publicada. Chame depois que a transação da publicação terminou.
    Roda como quem publicou: os candidatos só são calculados para a equipe da empresa."""
    async with user_tx(claims) as conn:
        o = await conn.fetchrow(
            """select o.tenant_id, o.title, o.work_date, o.start_time, o.end_time, o.daily_rate, o.fill_mode,
                      coalesce((select trade_name from organization.companies c where c.tenant_id = o.tenant_id
                                order by created_at limit 1), t.name) as company
               from marketplace.opportunities o join platform.tenants t on t.id = o.tenant_id where o.id = $1""", oid)
        n = await conn.fetchval("select count(*) from matching.candidates($1, 500)", oid)
        top = [] if o["fill_mode"] == "instant" else await conn.fetch(
            "select professional_id from matching.candidates($1, $2)", oid, NEW_JOB_PUSH_LIMIT)
    if o["fill_mode"] == "instant":
        return {"id": str(oid), "compatible_professionals": n, "notified": await waves.start(oid)}
    await inbox.add([r["professional_id"] for r in top], kind="opportunity_new", tenant_id=o["tenant_id"], path="/",
                    title=f"Vaga perto de você: {o['title']}",
                    body=f"{o['company']} · {o['work_date'].strftime('%d/%m')} das {o['start_time'].strftime('%H:%M')} às "
                         f"{o['end_time'].strftime('%H:%M')} · diária R$ {float(o['daily_rate']):,.2f}".replace(",", "X")
                         .replace(".", ",").replace("X", "."),
                    data={"opportunity_id": str(oid)})
    return {"id": str(oid), "compatible_professionals": n, "notified": len(top)}


class DraftIn(BaseModel):
    """O que a empresa revisa no rascunho antes de publicar. O valor é decidido aqui, na vaga."""
    title: str | None = Field(None, min_length=3, max_length=120)
    description: str | None = Field(None, max_length=2000)
    start_time: time | None = None
    end_time: time | None = None
    slots: int | None = Field(None, ge=1, le=200)
    daily_rate: float | None = Field(None, gt=0)
    fill_mode: Literal["instant", "review"] | None = None
    site_notes: str | None = Field(None, max_length=1000)
    reserve_slots: int | None = Field(None, ge=0, le=20)


@router.patch("/tenants/{tenant_id}/opportunities/{opportunity_id}")
async def edit_draft(tenant_id: UUID, opportunity_id: UUID, body: DraftIn, claims: dict = Depends(current_claims)):
    fields = body.model_dump(exclude_unset=True)
    async with user_tx(claims) as conn:
        await _staff(conn, tenant_id)
        o = await conn.fetchrow("select status, start_time, end_time from marketplace.opportunities "
                                "where tenant_id = $1 and id = $2 for update", tenant_id, opportunity_id)
        if o is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Vaga não encontrada")
        if o["status"] != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para editar a vaga enquanto ela é rascunho")
        if (fields.get("end_time") or o["end_time"]) <= (fields.get("start_time") or o["start_time"]):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Horário inválido")
        if fields:
            cols = list(fields)
            await conn.execute(
                f"update marketplace.opportunities set {', '.join(f'{c} = ${i + 3}' for i, c in enumerate(cols))} "
                "where tenant_id = $1 and id = $2", tenant_id, opportunity_id, *[fields[c] for c in cols])
    return {"ok": True}


@router.post("/tenants/{tenant_id}/opportunities/{opportunity_id}/publish")
async def publish_opportunity(tenant_id: UUID, opportunity_id: UUID, claims: dict = Depends(current_claims)):
    """A empresa revisou o rascunho e escolheu publicar. Só agora os profissionais são avisados."""
    async with user_tx(claims) as conn:
        await _staff_marketplace(conn, tenant_id)
        o = await conn.fetchrow("select status, work_date from marketplace.opportunities "
                                "where tenant_id = $1 and id = $2 for update", tenant_id, opportunity_id)
        if o is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Vaga não encontrada")
        if o["status"] != "draft":
            raise HTTPException(status.HTTP_409_CONFLICT, "Essa vaga já foi publicada ou descartada")
        if o["work_date"] < date.today():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data da vaga já passou")
        await conn.execute(
            """update marketplace.opportunities set status = 'open', published_at = now(), published_by = $3::uuid
               where tenant_id = $1 and id = $2""", tenant_id, opportunity_id, claims["sub"])
    return await announce(opportunity_id, claims)


@router.get("/tenants/{tenant_id}/opportunities/{opportunity_id}")
async def opportunity_detail(tenant_id: UUID, opportunity_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _staff(conn, tenant_id)
        o = await conn.fetchrow(
            """select o.*, a.name as area from marketplace.opportunities o join professionals.areas a on a.id = o.area_id
               where o.tenant_id = $1 and o.id = $2""", tenant_id, opportunity_id)
        if o is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Vaga não encontrada")
        applicants = await conn.fetch("select * from matching.applicants($1)", opportunity_id)
        candidates = await conn.fetch("select * from matching.candidates($1, 50)", opportunity_id)
        code = await conn.fetchval("select code from marketplace.checkin_codes where opportunity_id = $1", opportunity_id)
        work = {str(r["id"]): dict(r) for r in await conn.fetch(
            """select g.id, g.check_in_at, g.check_in_method, g.late, g.check_out_at, g.worked_minutes, g.company_owes,
                      g.dismissed_at, g.no_show_by, g.cancelled_by,
                      marketplace.starts_at(o.work_date, o.start_time) + make_interval(mins => r.no_show_after_min)
                        as no_show_from,
                      marketplace.starts_at(o.work_date, o.start_time) - make_interval(hours => r.free_cancel_hours)
                        as free_cancel_until, r.company_late_cancel_pct
               from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
               cross join marketplace.rules r where g.opportunity_id = $1""", opportunity_id)}
    async with system_tx() as conn:
        reserves = await conn.fetch(
            """select x.id, x.status, x.fee, marketplace.reserve_fee_due(x.status, x.fee) as fee_due, x.activated_at,
                      matching.display_name(x.professional_id) as display_name, x.created_at
               from marketplace.reserves x where x.opportunity_id = $1 order by x.created_at""", opportunity_id)
    keep = ("id", "title", "description", "area", "work_date", "start_time", "end_time", "slots", "daily_rate",
            "city", "state", "status", "source", "fill_mode", "site_notes", "published_at", "gap_kind", "reserve_slots")
    people = []
    for a in _rows(applicants):
        extra = work.get(str(a["engagement_id"])) if a.get("engagement_id") else None
        if extra:
            extra.pop("id")
            a.update(_rows([extra])[0])
        people.append(a)
    return {"opportunity": _rows([{k: o[k] for k in keep}])[0] | {"checkin_code": code},
            "applicants": people, "candidates": _rows(candidates), "reserves": _rows(reserves)}


@router.post("/tenants/{tenant_id}/opportunities/{opportunity_id}/cancel")
async def cancel_opportunity(tenant_id: UUID, opportunity_id: UUID, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _staff(conn, tenant_id)
        await conn.execute("update marketplace.opportunities set status = 'cancelled' where tenant_id = $1 and id = $2 "
                           "and status in ('draft', 'open')", tenant_id, opportunity_id)
    return {"ok": True}


class DecisionIn(BaseModel):
    decision: Literal["accept", "reject"]


@router.post("/tenants/{tenant_id}/applications/{application_id}")
async def decide(tenant_id: UUID, application_id: UUID, body: DecisionIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _staff(conn, tenant_id)
        a = await conn.fetchrow(
            """select a.*, o.slots, o.daily_rate, o.status as opp_status from marketplace.applications a
               join marketplace.opportunities o on o.id = a.opportunity_id
               where a.tenant_id = $1 and a.id = $2 for update of o""", tenant_id, application_id)
        if a is None or a["status"] != "applied":
            raise HTTPException(status.HTTP_409_CONFLICT, "Candidatura não está pendente")
        if body.decision == "reject":
            await conn.execute("update marketplace.applications set status = 'rejected', decided_at = now() where id = $1",
                               application_id)
            title = await conn.fetchval("select title from marketplace.opportunities where id = $1", a["opportunity_id"])
        if body.decision == "reject":
            await inbox.add([a["professional_id"]], kind="application_rejected", tenant_id=tenant_id, path="/",
                            title=f"Vaga preenchida: {title}",
                            body="A empresa escolheu outra pessoa desta vez. Continue de olho nas vagas perto de você.")
            return {"ok": True}
        if a["opp_status"] != "open":
            raise HTTPException(status.HTTP_409_CONFLICT, "A vaga não está mais aberta")
        hired = await conn.fetchval(
            "select count(*) from engagements.engagements where opportunity_id = $1 and status <> 'cancelled'",
            a["opportunity_id"])
        if hired >= a["slots"]:
            raise HTTPException(status.HTTP_409_CONFLICT, "Todas as vagas já foram preenchidas")
        await conn.execute("update marketplace.applications set status = 'accepted', decided_at = now() where id = $1",
                           application_id)
        try:
            async with conn.transaction():
                eid = await conn.fetchval(
                    """insert into engagements.engagements (tenant_id, opportunity_id, application_id, professional_id,
                         agreed_rate) values ($1, $2, $3, $4, $5) returning id""",
                    tenant_id, a["opportunity_id"], application_id, a["professional_id"], a["daily_rate"])
        except asyncpg.CheckViolationError as exc:
            # conflito de horário ou limite de recorrência com a empresa
            raise HTTPException(status.HTTP_409_CONFLICT, _db_error(exc)) from exc
        if hired + 1 >= a["slots"]:
            await conn.execute("update marketplace.opportunities set status = 'filled' where id = $1", a["opportunity_id"])
        o = await conn.fetchrow("select title, work_date, start_time, city, team_id, branch_id "
                                "from marketplace.opportunities where id = $1", a["opportunity_id"])
    async with system_tx() as c:
        from ..notify import notify_user
        await notify_user(c, a["professional_id"], template="engagement_confirmed", tenant_id=tenant_id, path="/",
                          subject=f"Você foi escolhido: {o['title']}", cta="Ver o trabalho", mandatory=False,
                          body=f"Trabalho confirmado para {o['work_date'].strftime('%d/%m')} às "
                               f"{o['start_time'].strftime('%H:%M')} em {o['city']}. O endereço completo está no app.")
        await recurrence_notice(c, str(a["professional_id"]), tenant_id, o["work_date"], o["start_time"],
                                o["team_id"], o["branch_id"])
    return {"ok": True, "engagement_id": str(eid)}


class EngagementActionIn(BaseModel):
    action: Literal["check_in", "complete", "no_show", "cancel", "dismiss", "review"]
    rating: int | None = Field(None, ge=1, le=5)
    comment: str | None = Field(None, max_length=1000)


@router.post("/tenants/{tenant_id}/engagements/{engagement_id}")
async def engagement_action(tenant_id: UUID, engagement_id: UUID, body: EngagementActionIn,
                            claims: dict = Depends(current_claims)):
    """Ações da empresa sobre um trabalho. As consequências são simétricas e compensatórias (modelo-intermediacao
    4.5): cancelar com menos de 24 h deve parte da diária ao profissional; dispensar quem chegou deve a diária cheia.
    A falta só pode ser marcada 60 min depois do início sem chegada (antes disso é atraso)."""
    async with user_tx(claims) as conn:
        await _staff(conn, tenant_id)
        g = await conn.fetchrow(
            """select g.*, o.title, marketplace.starts_at(o.work_date, o.start_time) as starts, r.*
               from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
               cross join marketplace.rules r where g.tenant_id = $1 and g.id = $2 for update of g""",
            tenant_id, engagement_id)
        if g is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Trabalho não encontrado")
        if body.action == "review":
            if g["status"] != "completed" or not body.rating:
                raise HTTPException(status.HTTP_409_CONFLICT, "Avalie depois de concluir, com nota de 1 a 5")
            try:
                await conn.execute(
                    """insert into reputation.reviews (tenant_id, engagement_id, reviewer, rating, comment, created_by)
                       values ($1, $2, 'company', $3, $4, $5::uuid)""",
                    tenant_id, engagement_id, body.rating, body.comment, claims["sub"])
            except asyncpg.UniqueViolationError as exc:
                raise HTTPException(status.HTTP_409_CONFLICT, "Já avaliado") from exc
            return {"ok": True}
        allowed = {"check_in": ("confirmed",), "complete": ("checked_in",), "no_show": ("confirmed",),
                   "cancel": ("confirmed",), "dismiss": ("checked_in",)}
        if g["status"] not in allowed[body.action]:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Não é possível no status {g['status']}")
        now = await conn.fetchval("select now()")
        owes = 0.0
        if body.action == "check_in":
            if now < g["starts"] - timedelta(minutes=g["checkin_early_min"]):
                raise HTTPException(status.HTTP_409_CONFLICT, "A chegada abre 15 minutos antes do início")
            await conn.execute(
                """update engagements.engagements set status = 'checked_in', check_in_at = now(),
                     check_in_method = 'company', late = now() > $2 where id = $1""",
                engagement_id, g["starts"] + timedelta(minutes=g["late_after_min"]))
        elif body.action == "complete":
            await conn.execute(
                """update engagements.engagements set status = 'completed', check_out_at = coalesce(check_out_at, now()),
                     check_out_by = coalesce(check_out_by, 'company'),
                     worked_minutes = coalesce(worked_minutes, (extract(epoch from now() - check_in_at) / 60)::int)
                   where id = $1""", engagement_id)
        elif body.action == "no_show":
            if now < g["starts"] + timedelta(minutes=g["no_show_after_min"]):
                raise HTTPException(status.HTTP_409_CONFLICT,
                                    f"A falta só pode ser marcada {g['no_show_after_min']} minutos depois do início. "
                                    "Até lá, é atraso.")
            await conn.execute("update engagements.engagements set status = 'no_show', no_show_at = now(), "
                               "no_show_by = 'company' where id = $1", engagement_id)
        elif body.action == "cancel":
            if now >= g["starts"]:
                raise HTTPException(status.HTTP_409_CONFLICT, "O trabalho já começou: use Dispensar depois da chegada")
            if g["starts"] - now < timedelta(hours=g["free_cancel_hours"]):
                owes = round(float(g["agreed_rate"]) * float(g["company_late_cancel_pct"]) / 100, 2)
            await conn.execute(
                """update engagements.engagements set status = 'cancelled', cancelled_at = now(), cancelled_by = 'company',
                     cancel_reason = $2, company_owes = $3 where id = $1""",
                engagement_id, body.comment or "Cancelado pela empresa", owes)
            await conn.execute("update marketplace.opportunities set status = 'open' where id = $1 and status = 'filled'",
                               g["opportunity_id"])
        elif body.action == "dismiss":
            owes = float(g["agreed_rate"])
            await conn.execute(
                """update engagements.engagements set status = 'cancelled', cancelled_at = now(), cancelled_by = 'company',
                     cancel_reason = $2, dismissed_at = now(), company_owes = $3,
                     check_out_at = now(), check_out_by = 'company' where id = $1""",
                engagement_id, body.comment or "Dispensado na chegada", owes)
        title = g["title"]
    money = f"R$ {owes:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    msg = {"cancel": ("engagement_cancelled", f"Trabalho cancelado: {title}",
                      "A empresa cancelou este trabalho. Ele saiu da sua agenda."
                      + (f" Como foi com menos de {g['free_cancel_hours']} h, você recebe {money}." if owes else "")),
           "dismiss": ("engagement_dismissed", f"Dispensa registrada: {title}",
                       f"A empresa dispensou o trabalho depois da sua chegada. Você recebe a diária cheia ({money})."),
           "no_show": ("engagement_no_show", f"Falta registrada: {title}",
                       "A empresa registrou que você não compareceu. Por 30 dias, você não recebe as ofertas "
                       "exclusivas da primeira onda; as outras vagas continuam abertas para você. Se não for verdade, "
                       "fale com o suporte."),
           "check_in": ("engagement_checked_in", f"Chegada confirmada: {title}",
                        "A empresa confirmou a sua chegada."),
           "complete": ("engagement_completed", f"Trabalho concluído: {title}",
                        "Conte como foi: avalie a empresa no app.")}[body.action]
    async with system_tx() as c:
        if body.action == "no_show":
            await c.execute("select marketplace.hold($1, $2, 'no_show')", g["professional_id"], engagement_id)
        if body.action == "cancel":
            from ..notify import notify_user
            await notify_user(c, g["professional_id"], template=msg[0], subject=msg[1], body=msg[2], cta="Abrir a Tavat",
                              path="/", tenant_id=tenant_id, mandatory=False)
        else:
            await inbox.add([g["professional_id"]], kind=msg[0], title=msg[1], body=msg[2], path="/",
                            tenant_id=tenant_id, conn=c)
    if body.action == "cancel":
        await _reoffer(g["opportunity_id"])
    return {"ok": True, "company_owes": owes}


@router.post("/tenants/{tenant_id}/opportunities/{opportunity_id}/reserves/activate")
async def activate_reserve(tenant_id: UUID, opportunity_id: UUID, claims: dict = Depends(current_claims)):
    """A empresa aciona a próxima reserva (por exemplo, sabe que alguém não vai vir). Até 2 h antes do início."""
    async with user_tx(claims) as conn:
        await _staff(conn, tenant_id)
        ok = await conn.fetchval("select 1 from marketplace.opportunities where tenant_id = $1 and id = $2",
                                 tenant_id, opportunity_id)
        if not ok:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Vaga não encontrada")
    async with system_tx() as conn:
        rid = await conn.fetchval("select id from marketplace.reserves where opportunity_id = $1 "
                                  "and status = 'activation_pending'", opportunity_id)
        if rid:
            raise HTTPException(status.HTTP_409_CONFLICT, "Já há uma reserva acionada aguardando resposta")
        if await _fill_after_cancel(conn, opportunity_id) != "reserve":
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "Não há reserva disponível ou o prazo de acionamento (2 h antes) acabou")
    return {"ok": True}


# ---------------------------------------------------------------- escala -> marketplace
# Facilitação opcional: a empresa leva os dados de uma lacuna para o marketplace sem redigitar. A escala e o
# marketplace são produtos separados (docs/estudo-escala-e-marketplace.md).
class GapsIn(BaseModel):
    dates: list[date] | None = None
    area_id: int | None = None
    daily_rate: float | None = Field(None, gt=0)


@router.post("/tenants/{tenant_id}/versions/{version_id}/opportunities", status_code=201)
async def opportunities_from_gaps(tenant_id: UUID, version_id: UUID, body: GapsIn,
                                  claims: dict = Depends(current_claims)):
    """Leva os turnos sem cobertura de uma escala para o marketplace como rascunhos. Nada é publicado nem avisado:
    a empresa revisa cada vaga e publica uma a uma (publish_opportunity)."""
    from .scheduling import _version_grid   # evita import circular

    async with user_tx(claims) as conn:
        await _staff_marketplace(conn, tenant_id)
        await require_plan(conn, tenant_id, "escala")   # a ponte é recurso da escala; o marketplace não tem plano
        grid = await _version_grid(conn, tenant_id, version_id)
        team_id = grid["version"]["team_id"]
        s = await conn.fetchrow("select * from scheduling.team_settings where tenant_id = $1 and team_id = $2",
                                tenant_id, team_id)
        area = body.area_id or (s["marketplace_area_id"] if s else None)
        rate = body.daily_rate or (float(s["marketplace_daily_rate"]) if s and s["marketplace_daily_rate"] else None)
        if not area or not rate:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Defina a área e o valor da diária (nas regras da equipe ou aqui)")
        branch = await conn.fetchval(
            """select d.branch_id from organization.teams t join organization.departments d
                 on d.tenant_id = t.tenant_id and d.id = t.department_id where t.tenant_id = $1 and t.id = $2""",
            tenant_id, team_id)
        shift = grid["shift"] or {"start": "09:00", "end": "18:00"}
        wanted = {d.isoformat() for d in body.dates} if body.dates else None
        created, blocked = [], []
        for day in grid["days"]:   # em ordem de data: o corte das 3 semanas conta os rascunhos desta chamada
            if day["deficit"] <= 0 or (wanted and day["date"] not in wanted):
                continue
            wd = date.fromisoformat(day["date"])
            if wd < date.today():
                continue
            for kind in ("unforeseen", "peak", "structural"):
                slots = day["gap"][kind]
                if slots <= 0:
                    continue
                if kind == "structural" and await structural_streak(conn, tenant_id, team_id, wd) > STRUCTURAL_MAX_WEEKS:
                    blocked.append({"date": day["date"], "slots": slots, "message": blocked_message(wd)})
                    continue
                oid = await create_opportunity(conn, tenant_id, OpportunityIn(
                    title=await service_title(conn, area, wd), area_id=area,
                    description="Demanda pontual de atendimento neste dia.",
                    work_date=wd, start_time=time.fromisoformat(shift["start"]),
                    end_time=time.fromisoformat(shift["end"]), slots=slots, daily_rate=rate,
                    branch_id=branch, team_id=team_id), claims["sub"], "coverage_gap", version_id, draft=True,
                    gap_kind=kind)
                created.append({"id": str(oid), "date": day["date"], "slots": slots, "gap_kind": kind})
        # Registro da escolha, dia a dia (prova de que o marketplace foi uma opção entre outras).
        for d in sorted({c["date"] for c in created}):
            ids = [c["id"] for c in created if c["date"] == d]
            await conn.execute(
                """insert into scheduling.gap_resolutions (tenant_id, team_id, version_id, gap_date, choice, slots,
                     detail, created_by) values ($1, $2, $3, $4, 'marketplace', $5, $6, $7::uuid)""",
                tenant_id, team_id, version_id, date.fromisoformat(d),
                sum(c["slots"] for c in created if c["date"] == d), {"opportunities": ids}, claims["sub"])
    return {"created": created, "blocked": blocked, "drafts": True}
