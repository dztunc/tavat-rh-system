"""Dados para receber do profissional (DEC-FIN-E): validação, sigilo e exigência na verificação."""

from contextlib import asynccontextmanager
from datetime import date

import pytest

from app import db

from .test_verification import PAULA, reset_case

pytestmark = pytest.mark.asyncio(loop_scope="session")

BODY = {"birth_date": "1994-05-12", "postal_code": "74000-000", "street": "Avenida Goiás", "address_number": "100",
        "district": "Setor Central", "address_city": "Goiânia", "address_state": "go", "monthly_income": 2500,
        "pix_key_type": "cpf", "pix_confirmed": True}


@asynccontextmanager
async def keep_payout():
    """Guarda a linha do seed da Paula e devolve no fim."""
    async with db.system_tx() as conn:
        old = await conn.fetchrow("select * from professionals.payout_profiles where user_id = $1::uuid", PAULA)
    try:
        yield old
    finally:
        async with db.system_tx() as conn:
            await conn.execute("delete from professionals.payout_profiles where user_id = $1::uuid", PAULA)
            if old:
                cols = list(old.keys())
                await conn.execute(
                    f"insert into professionals.payout_profiles ({', '.join(cols)}) "
                    f"values ({', '.join(f'${i + 1}' for i in range(len(cols)))})", *old.values())


async def test_dados_para_receber_validacao_e_mascara(client, h):
    async with keep_payout():
        put = lambda body: client.put("/me/professional/payout", headers=h("pro"), json=body)   # noqa: E731
        minor = date.today().replace(year=date.today().year - 17).isoformat()
        assert (await put(BODY | {"birth_date": minor})).status_code == 422                     # menor de idade
        assert (await put(BODY | {"postal_code": "7400"})).status_code == 422                   # CEP
        assert (await put(BODY | {"pix_confirmed": False})).status_code == 422                  # sem confirmar a chave
        assert (await put(BODY | {"pix_key_type": "cnpj"})).status_code == 422                  # CNPJ sem ser MEI
        assert (await put(BODY | {"mei_cnpj": "11.111.111/1111-11"})).status_code == 422        # CNPJ inválido

        r = await put(BODY)
        assert r.status_code == 200, r.text
        p = r.json()["payout"]
        assert p["address_state"] == "GO" and p["postal_code"] == "74000000" and p["mei_cnpj"] is None
        assert p["pix_key"] == "543.***.***-97"                                                 # nunca o CPF inteiro

        r = await put(BODY | {"mei_cnpj": "11.222.333/0001-81", "pix_key_type": "cnpj"})
        assert r.status_code == 200, r.text
        assert r.json()["payout"]["pix_key"] == "11.***.***/****-81"


async def test_dados_para_receber_sao_sigilosos(client, h):
    # Empresa (rh_a) não vê os dados de ninguém, nem pela API nem direto no banco com o login dela.
    r = (await client.get("/me/professional/payout", headers=h("rh_a"))).json()
    assert r["payout"] is None
    from .conftest import USERS
    async with db.system_tx() as conn:
        rh_a = await conn.fetchval("select user_id from identity.user_profiles where cpf = $1", USERS["rh_a"])
    async with db.user_tx({"sub": str(rh_a), "role": "authenticated"}) as conn:
        assert await conn.fetchval("select count(*) from professionals.payout_profiles") == 0


async def test_verificacao_exige_dados_para_receber(client, h):
    async with keep_payout(), reset_case(user_id=PAULA):
        async with db.system_tx() as conn:
            await conn.execute("delete from professionals.payout_profiles where user_id = $1::uuid", PAULA)
        v = (await client.get("/me/verification", headers=h("pro"))).json()
        assert "Dados para receber" in v["missing"]
        for t in [t["id"] for t in v["types"] if t["required"]]:
            r = await client.post("/me/verification/documents", headers=h("pro"), data={"type_id": t},
                                  files={"file": ("foto.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)})
            assert r.status_code == 201, r.text
        r = await client.post("/me/verification/submit", headers=h("pro"))
        assert r.status_code == 422 and "Dados para receber" in r.json()["detail"]
        assert (await client.put("/me/professional/payout", headers=h("pro"), json=BODY)).status_code == 200
        assert (await client.post("/me/verification/submit", headers=h("pro"))).status_code == 200


async def test_busca_de_cep(client, h):
    assert (await client.get("/cep/74000000")).status_code == 401                             # só com login
    assert (await client.get("/cep/7400", headers=h("pro"))).status_code == 422
    r = await client.get("/cep/74000-000", headers=h("pro"))
    assert r.status_code == 200 and r.json()["city"] == "Goiânia" and r.json()["state"] == "GO"
