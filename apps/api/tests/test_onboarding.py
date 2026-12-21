"""Cadastro pela landing: profissional e empresa, primeiro acesso com código e conta ligada pelo CPF."""

import pytest

from . import fresh

pytestmark = pytest.mark.asyncio(loop_scope="session")

PRO = {"nome": "Rafaela Teste Silva", "funcao": "Vendas e varejo", "dias": "Sáb, Dom",
       "bairro": "Setor Bueno · Goiânia", "cpf": fresh.cpf(masked=True), "tel": "(62) 99876-5432",
       "email": "rafa@example.com", "vinc": "Não", "termos": "Aceito"}
EMP = {"nome": "Otávio Dono", "emp": "Loja Nova Teste", "seg": "Moda", "size": "11 a 30",
       "cnpj": fresh.cnpj(masked=True), "end": "Shopping Flamboyant · Goiânia", "cpf": fresh.cpf(masked=True),
       "email": "otavio@example.com", "tel": "(62) 98888-7777", "termos": "Aceito"}


async def test_turn_without_key_falls_back(client, no_ai_key):
    r = await client.post("/onboarding/turn", json={"flow": "pro", "field": "nome", "question": "Seu nome?",
                                                    "value": "Ana"})
    assert r.status_code == 200 and r.json() == {"enabled": False}


async def test_professional_signup_and_activation(client):
    r = await client.post("/onboarding/submit", json={"flow": "pro", "data": PRO})
    assert r.status_code == 201, r.text
    code = r.json()["dev_code"]
    bad = await client.post("/auth/activate", json={"cpf": PRO["cpf"], "code": "000000", "password": "senhaforte1"})
    assert bad.status_code == 400
    r = await client.post("/auth/activate", json={"cpf": PRO["cpf"], "code": code, "password": "senhaforte1"})
    assert r.status_code == 200, r.text
    tok = {"Authorization": f"Bearer {r.json()['access_token']}"}
    prof = (await client.get("/me/professional", headers=tok)).json()["profile"]
    assert prof["status"] == "active" and prof["city"] == "Goiânia"
    assert [a["name"] for a in prof["areas"]] == ["Vendas e varejo"]
    assert {s["weekday"] for s in prof["slots"]} == {0, 6}

    # Cadastro de novo com o mesmo CPF não pode redefinir a senha
    again = await client.post("/onboarding/submit", json={"flow": "pro", "data": PRO})
    assert again.status_code == 409


async def test_company_signup_creates_tenant(client):
    r = await client.post("/onboarding/submit", json={"flow": "emp", "data": EMP})
    assert r.status_code == 201, r.text
    r = await client.post("/auth/activate", json={"cpf": EMP["cpf"], "code": r.json()["dev_code"],
                                                  "password": "senhaforte1"})
    assert r.status_code == 200, r.text
    tok = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = (await client.get("/me", headers=tok)).json()
    m = next(m for m in me["memberships"] if m["tenant_name"] == "Loja Nova Teste")
    assert m["role"] == "tenant_admin"


async def test_invalid_signup_rejected(client):
    r = await client.post("/onboarding/submit", json={"flow": "emp", "data": {**EMP, "cnpj": "11.111.111/1111-11"}})
    assert r.status_code == 422
