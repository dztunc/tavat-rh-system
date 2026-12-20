"""Cadastros feitos pela landing (empresa e profissional).

O cadastro fica pendente até o primeiro acesso com o código (hoje mostrado na tela em desenvolvimento;
na etapa 2, enviado por WhatsApp). No primeiro acesso a conta é criada e o cadastro "materializado":
- empresa: tenant + empresa (CNPJ) + unidade + administrador + assinatura em teste;
- profissional: perfil profissional + áreas + disponibilidade semanal.
A identidade é única por CPF: se a pessoa já tem conta (ex.: é funcionária de um cliente), o cadastro
de profissional é ligado à mesma conta.
"""

import re
import unicodedata
from datetime import date, time, timedelta

from fastapi import HTTPException, status

from . import cpf as cpf_util

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DAYS = {"Dom": 0, "Seg": 1, "Ter": 2, "Qua": 3, "Qui": 4, "Sex": 5, "Sáb": 6}
SIZE = {"Até 10": 8, "11 a 30": 20, "31 a 80": 50, "Mais de 80": 120}


def digits(v: str | None) -> str:
    return re.sub(r"\D", "", v or "")


def cnpj_ok(c: str) -> bool:
    c = digits(c)
    if len(c) != 14 or c == c[0] * 14:
        return False

    def dv(n: int) -> int:
        weights = list(range(n - 7, 1, -1)) + list(range(9, 1, -1))
        s = sum(int(c[i]) * w for i, w in enumerate(weights[-n:]))
        r = s % 11
        return 0 if r < 2 else 11 - r
    return dv(12) == int(c[12]) and dv(13) == int(c[13])


def _bad(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, msg)


def validate(flow: str, data: dict) -> dict:
    """Mesmas validações da landing, refeitas no servidor."""
    d = {k: (str(v).strip() if v is not None else "") for k, v in data.items()}
    cpf = cpf_util.normalize(d.get("cpf"))
    if not cpf_util.is_valid(cpf):
        raise _bad("CPF inválido")
    if len(d.get("nome", "")) < 3:
        raise _bad("Informe o nome")
    if d.get("email") and not EMAIL_RE.match(d["email"]):
        raise _bad("E-mail inválido")
    if len(digits(d.get("tel"))) not in (10, 11):
        raise _bad("Celular inválido")
    if d.get("termos") != "Aceito":
        raise _bad("É preciso aceitar os termos")
    out = {"cpf": cpf, "full_name": d["nome"], "email": d.get("email") or None, "phone": digits(d.get("tel")),
           "data": {k: v for k, v in d.items() if k not in ("cpf", "tel", "email", "termos")}}
    if flow == "emp":
        if not cnpj_ok(d.get("cnpj", "")):
            raise _bad("CNPJ inválido")
        if len(d.get("emp", "")) < 2:
            raise _bad("Informe o nome da empresa")
        out["data"]["cnpj"] = digits(d["cnpj"])
    elif flow == "pro":
        if len(d["nome"].split()) < 2:
            raise _bad("Informe nome e sobrenome")
        if not d.get("dias"):
            raise _bad("Informe os dias livres")
    else:
        raise _bad("Fluxo inválido")
    return out


def _slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:50] or "empresa"


def _city(place: str) -> tuple[str | None, str | None]:
    """'Vila Mariana · São Paulo' / 'Setor Bueno, Goiânia - GO' -> ('São Paulo', None) / ('Goiânia', 'GO')."""
    if not place:
        return None, None
    part = re.split(r"[·,]", place)[-1].strip()
    m = re.match(r"^(.*?)\s*[-/]\s*([A-Za-z]{2})$", part)
    return (m.group(1).strip(), m.group(2).upper()) if m else (part, None)


DEMO_PLAN = "demo-48h"


async def materialize(conn, signup: dict, user_id, plan_id: str = DEMO_PLAN) -> dict:
    """Roda em transação privilegiada (system_tx), depois que a conta existe."""
    data = signup["data"]
    if signup["kind"] == "professional":
        city, state = _city(data.get("bairro", ""))
        loc_row = await conn.fetchrow(
            "select name, state, location from platform.cities where lower(name) = lower($1) "
            "and ($2::text is null or state = $2) limit 1", city or "", state)
        await conn.execute(
            """insert into professionals.profiles (user_id, city, state, location, max_distance_km, status)
               values ($1, $2, $3, $4, 15, 'active')
               on conflict (user_id) do update set status = case when professionals.profiles.status = 'blocked'
                 then 'blocked' else 'active' end""",
            user_id, loc_row["name"] if loc_row else city, loc_row["state"] if loc_row else state,
            loc_row["location"] if loc_row else None)
        area = await conn.fetchval("select id from professionals.areas where lower(name) = lower($1)",
                                   data.get("funcao", ""))
        if area:
            await conn.execute("insert into professionals.profile_areas (user_id, area_id) values ($1, $2) "
                               "on conflict do nothing", user_id, area)
        for label in [x.strip() for x in data.get("dias", "").split(",") if x.strip()]:
            if label in DAYS:
                await conn.execute(
                    "insert into availability.weekly_slots (user_id, weekday, start_time, end_time) values ($1, $2, $3, $4)",
                    user_id, DAYS[label], time(8), time(18))
        await conn.execute(
            """insert into availability.sharing_consents (user_id, shared_with_marketplace, consented_at)
               values ($1, true, now()) on conflict (user_id) do update set shared_with_marketplace = true,
               consented_at = now(), revoked_at = null""", user_id)
        return {"kind": "professional"}

    # empresa criada pelo backoffice: a conta só vira administradora dela
    if data.get("tenant_id"):
        await conn.execute(
            """insert into identity.memberships (tenant_id, user_id, role) values ($1::uuid, $2, 'tenant_admin')
               on conflict (tenant_id, user_id) do update set role = 'tenant_admin', active = true""",
            data["tenant_id"], user_id)
        return {"kind": "company", "tenant_id": data["tenant_id"]}

    # empresa
    name = data.get("emp") or signup["full_name"]
    base = _slug(name)
    slug, n = base, 1
    while await conn.fetchval("select 1 from platform.tenants where slug = $1", slug):
        n += 1
        slug = f"{base}-{n}"
    tenant_id = await conn.fetchval(
        "insert into platform.tenants (name, slug) values ($1, $2) returning id", name, slug)
    company_id = await conn.fetchval(
        "insert into organization.companies (tenant_id, legal_name, trade_name, cnpj) values ($1, $2, $2, $3) returning id",
        tenant_id, name, data.get("cnpj"))
    city, state = _city(data.get("end", ""))
    loc = await conn.fetchval("select platform.city_location($1, $2)", city or "", state)
    await conn.execute(
        "insert into organization.branches (tenant_id, company_id, name, city, state, location) values ($1, $2, $3, $4, $5, $6)",
        tenant_id, company_id, data.get("end") or "Matriz", city, state, loc)
    if user_id:
        await conn.execute(
            "insert into identity.memberships (tenant_id, user_id, role) values ($1, $2, 'tenant_admin')", tenant_id, user_id)
    seats = SIZE.get(data.get("size", ""), int(digits(data.get("size")) or 0))
    await conn.execute(
        """insert into billing.subscriptions (tenant_id, plan_id, status, seats, trial_ends_at, ends_at, notes)
           select $1, p.id, 'trial', $2, (now() + make_interval(hours => p.duration_hours))::date,
                  now() + make_interval(hours => p.duration_hours), $3
           from billing.plans p where p.id = $4""",
        tenant_id, seats, f"Cadastro pela landing · segmento {data.get('seg', '-')}", plan_id)
    return {"kind": "company", "tenant_id": str(tenant_id)}
