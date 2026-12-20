"""Importação de colaboradores por CSV.

Colunas (cabeçalho obrigatório; maiúsculas e acentos são ignorados):
  cpf*, nome*, email, telefone, matricula, cargo, data_admissao,
  cnpj_empresa, unidade, departamento, equipe

- Separador `;` ou `,`; codificação UTF-8 ou Latin-1 (Excel).
- unidade/departamento/equipe são criados se ainda não existirem.
- cnpj_empresa só é necessário quando o cliente tem mais de uma empresa cadastrada.
- O arquivo é validado inteiro antes de gravar: ou entra tudo, ou nada.
"""

import csv
import io
import re
import unicodedata
from datetime import date, datetime
from uuid import UUID

from fastapi import HTTPException, status

from . import cpf as cpf_util

COLUMNS = {"cpf", "nome", "email", "telefone", "matricula", "cargo", "data_admissao",
           "cnpj_empresa", "unidade", "departamento", "equipe"}
MAX_ROWS = 60_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _key(header: str) -> str:
    text = unicodedata.normalize("NFKD", header).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _parse_date(value: str) -> date | None:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError


def parse_employees_csv(raw: bytes) -> tuple[list[dict], list[dict]]:
    text = _decode(raw)
    if not text.strip():
        return [], [{"line": 0, "message": "Arquivo vazio"}]
    first = text.splitlines()[0]
    delimiter = ";" if first.count(";") >= first.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    headers = [_key(h) for h in next(reader)]
    missing = {"cpf", "nome"} - set(headers)
    if missing:
        return [], [{"line": 1, "message": f"Colunas obrigatórias ausentes: {', '.join(sorted(missing))}"}]
    unknown = [h for h in headers if h and h not in COLUMNS]

    rows, errors, seen = [], [], {}
    for line_no, values in enumerate(reader, start=2):
        if not any(v.strip() for v in values):
            continue
        if len(rows) + len(errors) >= MAX_ROWS:
            errors.append({"line": line_no, "message": f"Limite de {MAX_ROWS} linhas por arquivo"})
            break
        rec = {h: (values[i].strip() if i < len(values) else "") for i, h in enumerate(headers) if h in COLUMNS}
        problems = []
        cpf = cpf_util.normalize(rec.get("cpf"))
        if not cpf_util.is_valid(cpf):
            problems.append("CPF inválido")
        elif cpf in seen:
            problems.append(f"CPF repetido (linha {seen[cpf]})")
        if not rec.get("nome"):
            problems.append("Nome vazio")
        email = rec.get("email") or None
        if email and not EMAIL_RE.match(email):
            problems.append("E-mail inválido")
        admission = None
        if rec.get("data_admissao"):
            try:
                admission = _parse_date(rec["data_admissao"])
            except ValueError:
                problems.append("Data de admissão inválida (use dd/mm/aaaa)")
        cnpj = re.sub(r"\D", "", rec.get("cnpj_empresa", "")) or None
        if cnpj and len(cnpj) != 14:
            problems.append("CNPJ da empresa inválido")
        org = [rec.get("unidade", ""), rec.get("departamento", ""), rec.get("equipe", "")]
        if any(org) and not all(org):
            problems.append("Informe unidade, departamento e equipe juntos")

        if problems:
            errors.append({"line": line_no, "message": "; ".join(problems)})
            continue
        seen[cpf] = line_no
        phone = re.sub(r"\D", "", rec.get("telefone", "")) or None
        rows.append({
            "cpf": cpf, "full_name": rec["nome"], "email": email, "phone": phone,
            "registration": rec.get("matricula") or None, "job_title": rec.get("cargo") or None,
            "admission_date": admission, "cnpj": cnpj,
            "branch": org[0] or None, "department": org[1] or None, "team": org[2] or None,
            "line": line_no,
        })
    if unknown and not errors and not rows:
        errors.append({"line": 1, "message": f"Colunas desconhecidas: {', '.join(unknown)}"})
    return rows, errors


async def _resolve_teams(conn, tenant_id: UUID, rows: list[dict]) -> dict[tuple, UUID]:
    companies = await conn.fetch("select id, cnpj from organization.companies where tenant_id = $1", tenant_id)
    by_cnpj = {c["cnpj"]: c["id"] for c in companies}
    errors, team_ids = [], {}
    for r in rows:
        if not r["team"]:
            continue
        if r["cnpj"]:
            company_id = by_cnpj.get(r["cnpj"])
            if not company_id:
                errors.append({"line": r["line"], "message": f"Empresa com CNPJ {r['cnpj']} não cadastrada"})
                continue
        elif len(companies) == 1:
            company_id = companies[0]["id"]
        else:
            errors.append({"line": r["line"], "message": "Informe cnpj_empresa (há mais de uma empresa ou nenhuma)"})
            continue
        key = (company_id, r["branch"], r["department"], r["team"])
        if key in team_ids:
            continue
        branch_id = await _get_or_create(conn, "organization.branches", "company_id", tenant_id, company_id, r["branch"])
        dept_id = await _get_or_create(conn, "organization.departments", "branch_id", tenant_id, branch_id, r["department"])
        team_ids[key] = await _get_or_create(conn, "organization.teams", "department_id", tenant_id, dept_id, r["team"])
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"errors": errors})
    for r in rows:
        r["company_id"] = by_cnpj.get(r["cnpj"]) if r["cnpj"] else (companies[0]["id"] if len(companies) == 1 else None)
    return team_ids


async def _get_or_create(conn, table: str, parent_col: str, tenant_id: UUID, parent_id: UUID, name: str) -> UUID:
    found = await conn.fetchval(
        f"select id from {table} where tenant_id = $1 and {parent_col} = $2 and lower(name) = lower($3)",
        tenant_id, parent_id, name)
    if found:
        return found
    return await conn.fetchval(
        f"insert into {table} (tenant_id, {parent_col}, name) values ($1, $2, $3) returning id",
        tenant_id, parent_id, name)


async def upsert_employees(conn, tenant_id: UUID, rows: list[dict]) -> dict:
    team_ids = await _resolve_teams(conn, tenant_id, rows)
    team_col = [
        team_ids.get((r.get("company_id"), r["branch"], r["department"], r["team"])) if r["team"] else None
        for r in rows
    ]
    result = await conn.fetch(
        """
        insert into workforce.employees
          (tenant_id, cpf, full_name, email, phone, registration, job_title, admission_date, team_id)
        select $1, * from unnest($2::text[], $3::text[], $4::text[], $5::text[], $6::text[], $7::text[],
                                 $8::date[], $9::uuid[])
        on conflict (tenant_id, cpf) do update set
          full_name      = excluded.full_name,
          email          = coalesce(excluded.email, workforce.employees.email),
          phone          = coalesce(excluded.phone, workforce.employees.phone),
          registration   = coalesce(excluded.registration, workforce.employees.registration),
          job_title      = coalesce(excluded.job_title, workforce.employees.job_title),
          admission_date = coalesce(excluded.admission_date, workforce.employees.admission_date),
          team_id        = coalesce(excluded.team_id, workforce.employees.team_id)
        returning (xmax = 0) as inserted
        """,
        tenant_id,
        [r["cpf"] for r in rows], [r["full_name"] for r in rows], [r["email"] for r in rows],
        [r["phone"] for r in rows], [r["registration"] for r in rows], [r["job_title"] for r in rows],
        [r["admission_date"] for r in rows], team_col,
    )
    created = sum(1 for r in result if r["inserted"])
    return {"created": created, "updated": len(result) - created, "valid_rows": len(rows)}
