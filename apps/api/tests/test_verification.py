"""Fase 2: verificação de profissional (documentos + selfie) e de empresa (CNPJ + sócios), fila do backoffice e regras.

Os casos de exemplo (Paula e empresa B) começam verificados; cada teste volta o caso a "não verificado",
percorre o fluxo inteiro e no fim devolve o estado original, apagando os arquivos que enviou."""

from contextlib import asynccontextmanager
from datetime import date, timedelta

import pytest

from app import db, kyc

from .conftest import TENANT_B, USERS
from .test_phase1 import promoted

pytestmark = pytest.mark.asyncio(loop_scope="session")

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n" + b"0" * 64
PAULA = "c0000000-0000-0000-0000-00000000000a"


@asynccontextmanager
async def reset_case(*, user_id: str | None = None, tenant_id: str | None = None):
    col, val = ("user_id", user_id) if user_id else ("tenant_id", tenant_id)
    async with db.system_tx() as conn:
        old = await conn.fetchrow(f"select id, status, data from verification.cases where {col} = $1::uuid", val)
        await conn.execute(f"update verification.cases set status = 'none', data = '{{}}' where {col} = $1::uuid", val)
    try:
        yield old["id"]
    finally:
        async with db.system_tx() as conn:
            paths = await conn.fetch(
                "select storage_path from verification.documents where case_id = $1 and storage_path is not null",
                old["id"])
            await kyc.delete_files([p["storage_path"] for p in paths])
            await conn.execute("delete from verification.documents where case_id = $1", old["id"])
            await conn.execute("update verification.cases set status = $2, data = $3 where id = $1",
                               old["id"], old["status"], old["data"])


async def up(client, url, headers, type_id, data=PNG, name="foto.png"):
    return await client.post(url, headers=headers, data={"type_id": type_id}, files={"file": (name, data)})


async def test_profissional_verificacao(client, h):
    async with reset_case(user_id=PAULA) as case_id:
        v = (await client.get("/me/verification", headers=h("pro"))).json()
        assert v["status"] == "none" and v["can_upload"]
        assert "Selfie" in v["missing"]
        required = [t["id"] for t in v["types"] if t["required"]]

        # sem verificação não se candidata (regra no banco)
        async with db.system_tx() as conn:
            assert not await conn.fetchval("select verification.professional_verified($1::uuid)", PAULA)

        # arquivo que não é imagem nem PDF é recusado, mesmo com nome .png
        r = await up(client, "/me/verification/documents", h("pro"), "selfie", data=b"MZ\x90\x00fake", name="x.png")
        assert r.status_code == 422
        # selfie não aceita PDF
        r = await up(client, "/me/verification/documents", h("pro"), "selfie", data=PDF, name="x.pdf")
        assert r.status_code == 422
        r = await client.post("/me/verification/submit", headers=h("pro"))
        assert r.status_code == 422 and "Falta enviar" in r.json()["detail"]

        for t in required:
            r = await up(client, "/me/verification/documents", h("pro"), t)
            assert r.status_code == 201, r.text
        r = await client.post("/me/verification/submit", headers=h("pro"))
        assert r.status_code == 200 and r.json()["status"] == "pending"
        r = await up(client, "/me/verification/documents", h("pro"), "selfie")
        assert r.status_code == 409          # em análise não troca documento

        # outra pessoa não vê os arquivos de Paula; a análise vê
        r_docs = (await client.get("/me/verification", headers=h("pro"))).json()["documents"]
        selfie = next(d for d in r_docs if d["type_id"] == "selfie")
        r = await client.get(f"/me/verification/documents/{selfie['id']}/file", headers=h("rh_a"))
        assert r.status_code == 404
        r = await client.get(f"/me/verification/documents/{selfie['id']}/file", headers=h("pro"))
        assert r.status_code == 200 and r.content == PNG and r.headers["cache-control"] == "no-store"

        # fila do backoffice (equipe Tavat)
        assert (await client.get("/admin/verification", headers=h("rh_a"))).status_code == 403
        q = (await client.get("/admin/verification?status_=pending&subject=professional", headers=h("tavat"))).json()
        assert any(i["id"] == str(case_id) for i in q["items"])
        d = (await client.get(f"/admin/verification/{case_id}", headers=h("tavat"))).json()
        assert d["subject"]["full_name"] == "Paula Profissional" and d["reasons"]
        r = await client.get(f"/admin/verification/documents/{selfie['id']}/file", headers=h("tavat"))
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"

        # aprovar o caso antes dos documentos não pode
        r = await client.post(f"/admin/verification/{case_id}", json={"action": "approve"}, headers=h("tavat"))
        assert r.status_code == 422
        # recusa a selfie e devolve o caso
        r = await client.post(f"/admin/verification/documents/{selfie['id']}", headers=h("tavat"),
                              json={"action": "reject", "reason_id": "selfie_nao_confere", "note": "rosto cortado"})
        assert r.status_code == 200
        r = await client.post(f"/admin/verification/{case_id}", json={"action": "reject"}, headers=h("tavat"))
        assert r.status_code == 200 and r.json()["status"] == "rejected"
        v = (await client.get("/me/verification", headers=h("pro"))).json()
        assert v["status"] == "rejected" and v["missing"] == ["Selfie"]
        assert "rosto cortado" in next(x for x in v["documents"] if x["type_id"] == "selfie")["reject_reason"]

        # reenvia, a análise aprova tudo e o caso fica verificado
        assert (await up(client, "/me/verification/documents", h("pro"), "selfie")).status_code == 201
        assert (await client.post("/me/verification/submit", headers=h("pro"))).status_code == 200
        d = (await client.get(f"/admin/verification/{case_id}", headers=h("tavat"))).json()
        for x in d["documents"]:
            if x["status"] == "pending":
                r = await client.post(f"/admin/verification/documents/{x['id']}", json={"action": "approve"},
                                      headers=h("tavat"))
                assert r.status_code == 200
        r = await client.post(f"/admin/verification/{case_id}", json={"action": "approve"}, headers=h("tavat"))
        assert r.status_code == 200, r.text
        v = (await client.get("/me/verification", headers=h("pro"))).json()
        assert v["status"] == "verified"
        addr = next(x for x in v["documents"] if x["type_id"] == "comprovante_endereco_pf")
        assert addr["expires_at"] is not None          # comprovante vale 12 meses
        async with db.system_tx() as conn:
            assert await conn.fetchval("select verification.professional_verified($1::uuid)", PAULA)


async def test_empresa_verificacao(client, h):
    async with reset_case(tenant_id=TENANT_B) as case_id, promoted(USERS["rh_b"], TENANT_B):
        # sem verificação a empresa não publica vagas
        r = await client.post(f"/tenants/{TENANT_B}/opportunities", headers=h("rh_b"), json={
            "title": "Atendente sábado", "area_id": 1, "work_date": str(date.today() + timedelta(days=5)),
            "start_time": "10:00", "end_time": "18:00", "daily_rate": 150})
        assert r.status_code == 403 and "verificada" in r.json()["detail"]

        v = (await client.get(f"/tenants/{TENANT_B}/verification", headers=h("rh_b"))).json()
        assert v["status"] == "none" and v["can_manage"]
        r = await client.post(f"/tenants/{TENANT_B}/verification/cnpj", json={"cnpj": "11.111.111/1111-11"},
                              headers=h("rh_b"))
        assert r.status_code == 422                     # dígitos inválidos
        r = await client.post(f"/tenants/{TENANT_B}/verification/submit", headers=h("rh_b"))
        assert r.status_code == 422 and "CNPJ" in r.json()["detail"]
        r = await client.post(f"/tenants/{TENANT_B}/verification/cnpj", json={"cnpj": "11.222.333/0001-81"},
                              headers=h("rh_b"))
        assert r.status_code == 200, r.text
        assert r.json()["cnpj"]["situacao"] == "ATIVA" and r.json()["partner_match"] is True

        for t in ("contrato_social", "comprovante_endereco_pj", "documento_responsavel"):
            r = await up(client, f"/tenants/{TENANT_B}/verification/documents", h("rh_b"), t, data=PDF, name="d.pdf")
            assert r.status_code == 201, r.text
        assert (await client.post(f"/tenants/{TENANT_B}/verification/submit", headers=h("rh_b"))).status_code == 200

        d = (await client.get(f"/admin/verification/{case_id}", headers=h("tavat"))).json()
        assert d["subject_type"] == "company" and d["cnpj"]["razao_social"]
        for x in d["documents"]:
            await client.post(f"/admin/verification/documents/{x['id']}", json={"action": "approve"}, headers=h("tavat"))
        r = await client.post(f"/admin/verification/{case_id}", json={"action": "approve"}, headers=h("tavat"))
        assert r.status_code == 200, r.text
        # suspensão exige motivo e bloqueia de novo
        r = await client.post(f"/admin/verification/{case_id}", json={"action": "suspend"}, headers=h("tavat"))
        assert r.status_code == 422
        r = await client.post(f"/admin/verification/{case_id}", json={"action": "suspend", "note": "denúncia"},
                              headers=h("tavat"))
        assert r.status_code == 200
        async with db.system_tx() as conn:
            assert not await conn.fetchval("select verification.tenant_verified($1::uuid)", TENANT_B)
        r = await client.post(f"/admin/verification/{case_id}", json={"action": "reinstate"}, headers=h("tavat"))
        assert r.status_code == 200 and r.json()["status"] == "verified"


async def test_tipos_de_documento(client, h):
    t = (await client.get("/admin/verification-types", headers=h("tavat"))).json()
    assert {x["id"] for x in t["items"]} >= {"selfie", "contrato_social"}
    body = {"id": "teste_tipo_tmp", "name": "Tipo de teste", "subject": "professional", "formats": ["pdf"],
            "required": False, "active": False}
    r = await client.put("/admin/verification-types/teste_tipo_tmp", json=body, headers=h("tavat"))
    assert r.status_code == 200
    r = await client.put("/admin/verification-types/teste_tipo_tmp", json=body, headers=h("rh_a"))
    assert r.status_code == 403
    async with db.system_tx() as conn:
        await conn.execute("delete from verification.document_types where id = 'teste_tipo_tmp'")


async def test_validade_e_retencao(client, h):
    """O cron diário vence documentos e devolve o caso para 'documento vencido'."""
    from app.worker import daily_verification
    async with reset_case(user_id=PAULA) as case_id:
        async with db.system_tx() as conn:
            await conn.execute("update verification.cases set status = 'verified' where id = $1", case_id)
            await conn.execute(
                """insert into verification.documents (case_id, type_id, mime, size_bytes, sha256, status, expires_at)
                   values ($1, 'comprovante_endereco_pf', 'image/png', 10, 'x', 'approved', $2)""",
                case_id, date.today() - timedelta(days=1))
        out = await daily_verification({})
        assert out["expired_docs"] >= 1 and out["expired_cases"] >= 1
        v = (await client.get("/me/verification", headers=h("pro"))).json()
        assert v["status"] == "expired" and v["can_upload"]
