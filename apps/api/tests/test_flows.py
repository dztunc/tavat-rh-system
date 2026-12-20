"""Fluxos de RH: login por CPF, importação por CSV e primeiro acesso."""

import pytest

from .conftest import TENANT_A, auth

pytestmark = pytest.mark.asyncio(loop_scope="session")

DIEGO_CPF = "62819482112"


async def test_login_cpf_com_mascara_e_senha_errada(client):
    r = await client.post("/auth/login", json={"cpf": "526.018.159-06", "password": "tavat123"})
    assert r.status_code == 200
    r = await client.post("/auth/login", json={"cpf": "52601815906", "password": "errada"})
    assert r.status_code == 401
    r = await client.post("/auth/login", json={"cpf": "12345678900", "password": "x"})
    assert r.status_code == 422


async def test_me(client, h):
    r = await client.get("/me", headers=h("rh_a"))
    assert r.status_code == 200
    body = r.json()
    assert body["profile"]["cpf"] == "52601815906"
    assert [(m["slug"], m["role"]) for m in body["memberships"]] == [("exemplo-a", "hr")]


async def test_importacao_valida_antes_de_gravar(client, h):
    csv = "CPF;Nome;E-mail;Data Admissão\n71428793860;Ok;ok@x.com;01/02/2025\n11111111111;Ruim;x;31/02/2025\n"
    r = await client.post(f"/tenants/{TENANT_A}/employees/import",
                          files={"file": ("f.csv", csv.encode("latin-1"))}, headers=h("rh_a"))
    assert r.status_code == 200
    body = r.json()
    assert body["created"] == 0 and body["valid_rows"] == 1
    assert body["errors"][0]["line"] == 3 and "CPF inválido" in body["errors"][0]["message"]


async def test_importacao_cria_estrutura_e_e_idempotente(client, h):
    csv = (
        "cpf,nome,cargo,unidade,departamento,equipe\n"
        "714.287.938-60,Importado Um,Caixa,Loja Brasília,Operações,Turno Manhã\n"
        "52998224725,Importado Dois,Repositor,Loja Brasília,Operações,Turno Manhã\n"
    )
    for _ in range(2):
        r = await client.post(f"/tenants/{TENANT_A}/employees/import",
                              files={"file": ("f.csv", csv.encode())}, headers=h("rh_a"))
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["errors"] == [] and body["created"] + body["updated"] == 2
    org = (await client.get(f"/tenants/{TENANT_A}/org", headers=h("rh_a"))).json()
    team = next(t for t in org["teams"] if t["name"] == "Turno Manhã")
    assert team["employees"] == 2
    assert sum(1 for b in org["branches"] if b["name"] == "Loja Brasília") == 1


async def test_primeiro_acesso_com_codigo(client, h):
    emps = (await client.get(f"/tenants/{TENANT_A}/employees?q={DIEGO_CPF}", headers=h("rh_a"))).json()["items"]
    diego = emps[0]
    r = await client.post(f"/tenants/{TENANT_A}/employees/{diego['id']}/activation-code", headers=h("rh_a"))
    assert r.status_code == 200
    code = r.json()["code"]

    wrong = "000000" if code != "000000" else "111111"
    r = await client.post("/auth/activate", json={"cpf": DIEGO_CPF, "code": wrong, "password": "novaSenha1"})
    assert r.status_code == 400

    r = await client.post("/auth/activate", json={"cpf": DIEGO_CPF, "code": code, "password": "novaSenha1"})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]

    r_me = await client.get("/me", headers=auth(token))
    assert r_me.status_code == 200, r_me.text
    me = r_me.json()
    assert me["memberships"][0]["slug"] == "exemplo-a"
    names = {e["full_name"] for e in
             (await client.get(f"/tenants/{TENANT_A}/employees", headers=auth(token))).json()["items"]}
    assert names == {"Diego Sem Acesso"}

    # Código não pode ser reutilizado.
    r = await client.post("/auth/activate", json={"cpf": DIEGO_CPF, "code": code, "password": "outraSenha1"})
    assert r.status_code == 400


async def test_validacao_simula_sem_gravar(client, h):
    csv = "cpf;nome;cnpj_empresa;unidade;departamento;equipe\n87748248800;Simulado;11222333000181;Loja Nova;Dep;Eq\n"
    r = await client.post(f"/tenants/{TENANT_A}/employees/import?dry_run=true",
                          files={"file": ("f.csv", csv.encode())}, headers=h("rh_a"))
    assert r.status_code == 200, r.text
    assert r.json()["dry_run"] and r.json()["created"] == 1
    found = (await client.get(f"/tenants/{TENANT_A}/employees?q=87748248800", headers=h("rh_a"))).json()
    assert found["total"] == 0
    org = (await client.get(f"/tenants/{TENANT_A}/org", headers=h("rh_a"))).json()
    assert not any(b["name"] == "Loja Nova" for b in org["branches"])

    bad = "cpf;nome;cnpj_empresa;unidade;departamento;equipe\n87748248800;X;99888777000100;U;D;E\n"
    r = await client.post(f"/tenants/{TENANT_A}/employees/import?dry_run=true",
                          files={"file": ("f.csv", bad.encode())}, headers=h("rh_a"))
    assert r.status_code == 422 and "não cadastrada" in r.text
