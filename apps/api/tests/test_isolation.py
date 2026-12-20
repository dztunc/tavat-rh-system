"""Isolamento entre empresas (plano, seção 9): leitura, escrita e referência cruzada."""

import asyncpg
import pytest

from app import db
from app.auth import decode_token

from .conftest import TENANT_A, TENANT_B, TEAM_A1

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _names(client, h, who, tenant):
    r = await client.get(f"/tenants/{tenant}/employees?limit=500", headers=h(who))
    assert r.status_code == 200, r.text
    return {e["full_name"] for e in r.json()["items"]}


async def test_rh_ve_somente_o_proprio_tenant(client, h):
    names_a = await _names(client, h, "rh_a", TENANT_A)
    assert {"Carla Colaboradora", "Diego Sem Acesso", "Elisa Equipe Dois"} <= names_a
    assert "Fábio Tenant B" not in names_a
    assert await _names(client, h, "rh_a", TENANT_B) == set()


async def test_rh_de_outro_tenant_nao_le_nem_importa(client, h):
    assert await _names(client, h, "rh_b", TENANT_A) == set()
    r = await client.post(f"/tenants/{TENANT_A}/employees/import",
                          files={"file": ("a.csv", b"cpf;nome\n71428793860;Invasor\n")}, headers=h("rh_b"))
    assert r.status_code == 403
    r = await client.post(f"/tenants/{TENANT_A}/employees/{TEAM_A1}/activation-code", headers=h("rh_b"))
    assert r.status_code == 403


async def test_org_de_outro_tenant_vem_vazia(client, h):
    r = await client.get(f"/tenants/{TENANT_A}/org", headers=h("rh_b"))
    assert r.status_code == 200
    assert all(v == [] for v in r.json().values())


async def test_gerente_ve_somente_as_equipes_que_gerencia(client, h):
    names = await _names(client, h, "gerente_a", TENANT_A)
    assert {"Carla Colaboradora", "Diego Sem Acesso"} <= names
    assert "Elisa Equipe Dois" not in names


async def test_colaborador_ve_somente_a_si(client, h):
    assert await _names(client, h, "colab_a", TENANT_A) == {"Carla Colaboradora"}
    r = await client.post(f"/tenants/{TENANT_A}/employees/import",
                          files={"file": ("a.csv", b"cpf;nome\n71428793860;X\n")}, headers=h("colab_a"))
    assert r.status_code == 403


async def test_rls_bloqueia_escrita_direta_em_outro_tenant(tokens):
    claims = decode_token(tokens["rh_b"])
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with db.user_tx(claims) as conn:
            await conn.execute(
                "insert into workforce.employees (tenant_id, cpf, full_name) values ($1, '71428793860', 'Invasor')",
                TENANT_A)


async def test_fk_composta_impede_referencia_entre_tenants(tokens):
    claims = decode_token(tokens["rh_b"])
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        async with db.user_tx(claims) as conn:
            await conn.execute(
                "insert into workforce.employees (tenant_id, cpf, full_name, team_id) values ($1, '71428793860', 'X', $2)",
                TENANT_B, TEAM_A1)


async def test_sem_token_e_token_invalido(client):
    assert (await client.get(f"/tenants/{TENANT_A}/employees")).status_code == 401
    r = await client.get(f"/tenants/{TENANT_A}/employees", headers={"Authorization": "Bearer abc.def.ghi"})
    assert r.status_code == 401
