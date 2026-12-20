"""Fase 1: equipe Tavat com papéis, usuários da empresa, esqueci a senha, termos, assinatura e 2 etapas."""

import base64
import hashlib
import hmac
import random
import struct
import time
from contextlib import asynccontextmanager

import pytest

from app import db
from app.config import get_settings

from .conftest import PASSWORD, TENANT_A, TENANT_B, TEAM_A1, USERS, auth

pytestmark = pytest.mark.asyncio(loop_scope="session")


def new_cpf() -> str:
    while True:
        n = [random.randint(0, 9) for _ in range(9)]
        if len(set(n)) == 1:
            continue
        for size in (9, 10):
            s = sum(v * (size + 1 - i) for i, v in enumerate(n[:size]))
            n.append(0 if s * 10 % 11 == 10 else s * 10 % 11)
        return "".join(map(str, n))


def totp(secret: str, at: float | None = None) -> str:
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack(">Q", int((at or time.time()) // 30)), hashlib.sha1).digest()
    o = mac[-1] & 0x0F
    return f"{(struct.unpack('>I', mac[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


@asynccontextmanager
async def promoted(cpf: str, tenant: str, role: str = "tenant_admin"):
    """Dá um papel temporário a um usuário do seed e devolve o original no fim."""
    async with db.system_tx() as conn:
        old = await conn.fetchval(
            """update identity.memberships m set role = $3 from identity.user_profiles p
               where p.user_id = m.user_id and p.cpf = $1 and m.tenant_id = $2::uuid
               returning (select role from identity.memberships where id = m.id)""", cpf, tenant, role)
        assert old, "membro não encontrado"
    try:
        yield
    finally:
        async with db.system_tx() as conn:
            await conn.execute(
                """update identity.memberships m set role = $3 from identity.user_profiles p
                   where p.user_id = m.user_id and p.cpf = $1 and m.tenant_id = $2::uuid""", cpf, tenant, old)


async def activate(client, cpf: str, code: str, password: str = "senha-nova-123") -> dict:
    r = await client.post("/auth/activate", json={"cpf": cpf, "code": code, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


async def drop_staff(user_id: str) -> None:
    """Tira do backoffice a pessoa criada pelo teste (não fica na lista da equipe Tavat)."""
    async with db.system_tx() as conn:
        await conn.execute("delete from identity.platform_admins where user_id = $1::uuid", user_id)


# ------------------------------------------------------------ equipe Tavat
async def test_equipe_tavat_papeis(client, h):
    me = (await client.get("/admin/me", headers=h("tavat"))).json()
    assert me["role"] == "owner" and "staff.manage" in me["permissions"]
    roles = (await client.get("/admin/roles", headers=h("tavat"))).json()
    assert {r["role"] for r in roles} >= {"owner", "sales", "cs", "finance", "account_manager"}

    cpf = new_cpf()
    r = await client.post("/admin/staff", headers=h("tavat"), json={
        "cpf": cpf, "full_name": "Vendedora Teste", "email": f"v{cpf}@exemplo.com", "role": "sales"})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["account"] == "created" and len(out["code"]) == 6
    sess = await activate(client, cpf, out["code"])
    me = (await client.get("/admin/me", headers=auth(sess["access_token"]))).json()
    assert me["role"] == "sales" and "tenants.sales" in me["permissions"] and "staff.manage" not in me["permissions"]
    r = await client.post("/admin/staff", headers=auth(sess["access_token"]), json={
        "cpf": new_cpf(), "full_name": "Não Pode", "email": "x@exemplo.com", "role": "owner"})
    assert r.status_code == 403
    r = await client.patch(f"/admin/staff/{out['user_id']}", headers=h("tavat"), json={"active": False})
    assert r.status_code == 200, r.text
    assert (await client.get("/admin/me", headers=auth(sess["access_token"]))).status_code == 403
    await drop_staff(out["user_id"])


# ------------------------------------------------------------ esqueci a senha
async def test_esqueci_a_senha_por_codigo(client):
    cpf = USERS["colab_a"]
    r = await client.post("/auth/forgot", json={"cpf": cpf})
    assert r.status_code == 202 and r.json()["dev_code"], r.text
    async with db.system_tx() as conn:
        n = await conn.fetchrow(
            """select o.template from notification.outbox o join identity.user_profiles p on p.user_id = o.user_id
               where p.cpf = $1 order by o.created_at desc limit 1""", cpf)
    assert r.json()["sent_to"] is None or n["template"] == "code_reset"
    await activate(client, cpf, r.json()["dev_code"], "outra-senha-99")
    assert (await client.post("/auth/login", json={"cpf": cpf, "password": PASSWORD})).status_code == 401
    assert (await client.post("/auth/login", json={"cpf": cpf, "password": "outra-senha-99"})).status_code == 200
    # O código vale uma vez só.
    r2 = await client.post("/auth/activate", json={"cpf": cpf, "code": r.json()["dev_code"], "password": PASSWORD})
    assert r2.status_code in (400, 401, 422), r2.text
    code = (await client.post("/auth/forgot", json={"cpf": cpf})).json()["dev_code"]
    await activate(client, cpf, code, PASSWORD)
    # CPF sem conta: mesma resposta, sem código.
    r = await client.post("/auth/forgot", json={"cpf": new_cpf()})
    assert r.status_code == 202 and "dev_code" not in r.json()


# ------------------------------------------------------------ usuários da empresa
async def test_usuarios_da_empresa(client, h):
    assert (await client.post(f"/tenants/{TENANT_A}/members", headers=h("rh_a"), json={
        "cpf": new_cpf(), "full_name": "Sem Permissão", "phone": "11999990000", "role": "viewer"})).status_code == 403
    async with promoted(USERS["rh_a"], TENANT_A):
        lst = (await client.get(f"/tenants/{TENANT_A}/members", headers=h("rh_a"))).json()
        assert lst["can_manage"] and any(m["role"] == "manager" for m in lst["items"])
        assert all("*" in m["cpf_masked"] for m in lst["items"] if m["cpf_masked"])     # CPF mascarado
        cpf = new_cpf()
        r = await client.post(f"/tenants/{TENANT_A}/members", headers=h("rh_a"), json={
            "cpf": cpf, "full_name": "Gerente Convidado", "phone": "11988887777", "role": "manager",
            "team_ids": [TEAM_A1]})
        assert r.status_code == 201, r.text
        mid, code = r.json()["membership_id"], r.json()["code"]
        sess = await activate(client, cpf, code)
        me = (await client.get("/me", headers=auth(sess["access_token"]))).json()
        assert any(m["tenant_id"] == TENANT_A and m["role"] == "manager" for m in me["memberships"])
        r = await client.patch(f"/tenants/{TENANT_A}/members/{mid}", headers=h("rh_a"), json={"role": "viewer"})
        assert r.status_code == 200, r.text
        async with db.system_tx() as conn:
            assert await conn.fetchval("select count(*) from identity.management_scopes where membership_id = $1::uuid",
                                       mid) == 0
        assert (await client.patch(f"/tenants/{TENANT_A}/members/{mid}", headers=h("rh_a"),
                                   json={"active": False})).status_code == 200
        me = (await client.get("/me", headers=auth(sess["access_token"]))).json()
        assert all(m["tenant_id"] != TENANT_A for m in me["memberships"])
        async with db.system_tx() as conn:
            await conn.execute("delete from identity.memberships where id = $1::uuid", mid)
        # O único admin não pode se rebaixar (os outros admins da empresa ficam como RH só durante a checagem).
        own = next(m for m in lst["items"] if m["user_id"] == "a0000000-0000-0000-0000-00000000000a")
        async with db.system_tx() as conn:
            others = await conn.fetch(
                """update identity.memberships set role = 'hr' where tenant_id = $1::uuid and role = 'tenant_admin'
                   and id <> $2::uuid returning id""", TENANT_A, own["membership_id"])
        try:
            r = await client.patch(f"/tenants/{TENANT_A}/members/{own['membership_id']}", headers=h("rh_a"),
                                   json={"role": "hr"})
            assert r.status_code == 409
        finally:
            async with db.system_tx() as conn:
                await conn.execute("update identity.memberships set role = 'tenant_admin' where id = any($1::uuid[])",
                                   [o["id"] for o in others])


# ------------------------------------------------------------ termos com versão
async def test_termos_versionados(client, h):
    r = await client.get("/legal/terms")
    assert r.status_code == 200 and r.json()["version"]
    assert (await client.post("/admin/legal", headers=h("rh_a"), json={
        "kind": "terms", "version": "9.9", "title": "Termos de uso", "summary": "Resumo da mudança",
        "body_md": "Texto dos termos. " * 10})).status_code == 403
    version = f"99.{int(time.time()) % 100000}"
    r = await client.post("/admin/legal", headers=h("tavat"), json={
        "kind": "terms", "version": version, "title": "Termos de teste", "summary": "Mudou o prazo",
        "body_md": "Texto dos termos de teste. " * 5})
    assert r.status_code == 201, r.text
    doc = r.json()["id"]
    try:
        me = (await client.get("/me", headers=h("rh_a"))).json()
        assert any(p["id"] == doc for p in me["pending_legal"])
        r = await client.post("/me/legal/accept", headers=h("rh_a"), json={"document_ids": [doc]})
        assert r.status_code == 200 and all(p["id"] != doc for p in r.json()["pending"])
        async with db.system_tx() as conn:
            assert await conn.fetchval("select ip is not null or true from identity.legal_acceptances "
                                       "where document_id = $1::uuid", doc)
    finally:
        async with db.system_tx() as conn:
            await conn.execute("delete from identity.legal_acceptances where document_id = $1::uuid", doc)
            await conn.execute("delete from platform.legal_documents where id = $1::uuid", doc)


# ------------------------------------------------------------ assinatura (modo simulado) e webhook do Asaas
async def test_assinatura_e_webhook(client, h):
    s = get_settings()
    async with db.system_tx() as conn:
        snap = dict(await conn.fetchrow("select * from billing.subscriptions where tenant_id = $1::uuid", TENANT_B))
    assert (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).status_code == 403
    try:
        async with promoted(USERS["rh_b"], TENANT_B):
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["provider"] == "simulated" and {p["id"] for p in ov["plans"]} >= {"starter", "business"}
            r = await client.post(f"/tenants/{TENANT_B}/billing/subscribe", headers=h("rh_b"), json={
                "plan_id": "enterprise", "seats": 10, "billing_name": "Grupo B", "cpf_cnpj": "11222333000181",
                "email": "fin@exemplo.com"})
            assert r.status_code == 422                       # sob consulta: só pela equipe Tavat
            r = await client.post(f"/tenants/{TENANT_B}/billing/subscribe", headers=h("rh_b"), json={
                "plan_id": "starter", "seats": 50, "billing_name": "Grupo B", "cpf_cnpj": "11.222.333/0001-81",
                "email": "fin@exemplo.com", "billing_type": "PIX"})
            assert r.status_code == 200, r.text
            assert r.json()["monthly_value"] == 250.0          # 50 × R$ 5,00 (mínimo R$ 199)
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            sub, inv = ov["subscription"], ov["invoices"][0]
            async with db.system_tx() as conn:
                sub["provider_subscription_id"] = await conn.fetchval(
                    "select provider_subscription_id from billing.subscriptions where tenant_id = $1::uuid", TENANT_B)
            # DEC-FIN-B: a demonstração continua valendo; a contratação fica pendente até o pagamento.
            assert sub["status"] == snap["status"] == "trial" and inv["status"] == "pending"
            assert sub["pending_change"]["plan_id"] == "starter" and sub["pending_change"]["monthly_value"] == 250.0

            # Webhook: sem o token certo, nada.
            s.asaas_webhook_token = "token-de-teste"
            payment = {"id": "pay_teste_" + str(int(time.time())), "subscription": sub["provider_subscription_id"],
                       "value": 250, "netValue": 245.5, "dueDate": "2026-12-25", "billingType": "PIX",
                       "status": "OVERDUE", "invoiceUrl": "https://sandbox.asaas.com/i/x"}
            body = {"id": "evt_" + payment["id"], "event": "PAYMENT_OVERDUE", "payment": payment}
            assert (await client.post("/billing/webhook/asaas", json=body,
                                      headers={"asaas-access-token": "errado"})).status_code == 401
            r = await client.post("/billing/webhook/asaas", json=body, headers={"asaas-access-token": "token-de-teste"})
            assert r.json()["result"] == "overdue", r.text
            r = await client.post("/billing/webhook/asaas", json=body, headers={"asaas-access-token": "token-de-teste"})
            assert r.json()["result"] == "repetido"
            # Fatura de contratação vencida não tira a demonstração vigente.
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["subscription"]["status"] == "trial" and ov["subscription"]["pending_change"] is not None
            # Pagou a contratação: o plano passa a valer.
            r = await client.post("/billing/webhook/asaas", headers={"asaas-access-token": "token-de-teste"}, json={
                "id": "evt1_" + payment["id"], "event": "PAYMENT_RECEIVED",
                "payment": payment | {"status": "RECEIVED", "paymentDate": "2026-12-26"}})
            assert r.json()["result"] == "paid", r.text
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["subscription"]["status"] == "active" and ov["subscription"]["pending_change"] is None
            assert ov["subscription"]["plan_id"] == "starter" and ov["subscription"]["seats"] == 50
            # Mensalidade seguinte vence: agora sim, em atraso com carência.
            payment = payment | {"id": payment["id"] + "_m2", "dueDate": "2027-01-25"}
            body = {"id": "evt_" + payment["id"], "event": "PAYMENT_OVERDUE", "payment": payment}
            r = await client.post("/billing/webhook/asaas", json=body, headers={"asaas-access-token": "token-de-teste"})
            assert r.json()["result"] == "overdue", r.text
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["subscription"]["status"] == "past_due" and ov["grace_days_left"] == 7
            # Passou a data de carência gravada na entrada em atraso: o plano conta como vencido (bloqueia).
            async with db.system_tx() as conn:
                await conn.execute("update billing.subscriptions set past_due_since = now() - interval '8 days', "
                                   "grace_until = now() - interval '1 day' where tenant_id = $1::uuid", TENANT_B)
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["entitlements"]["expired"] is True
            # Pagou: volta a ficar em dia.
            paid = {"id": "evt2_" + payment["id"], "event": "PAYMENT_RECEIVED",
                    "payment": payment | {"status": "RECEIVED", "paymentDate": "2026-12-28"}}
            r = await client.post("/billing/webhook/asaas", json=paid, headers={"asaas-access-token": "token-de-teste"})
            assert r.json()["result"] == "paid"
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["subscription"]["status"] == "active" and ov["entitlements"]["expired"] is False
            # Simulação local (dev): marcar a fatura inicial como paga.
            r = await client.post(f"/tenants/{TENANT_B}/billing/simulate/{inv['id']}?event=paid", headers=h("rh_b"))
            assert r.json()["status"] == "paid", r.text
        # Financeiro da Tavat vê as faturas de todas as empresas.
        r = await client.get("/admin/billing/invoices", headers=h("tavat"))
        assert any(i["tenant_id"] == TENANT_B for i in r.json())
    finally:
        s.asaas_webhook_token = ""
        async with db.system_tx() as conn:
            await conn.execute("delete from billing.invoices where tenant_id = $1::uuid", TENANT_B)
            await conn.execute("delete from billing.customers where tenant_id = $1::uuid", TENANT_B)
            await conn.execute("delete from billing.provider_operations where tenant_id = $1::uuid", TENANT_B)
            await conn.execute(
                """update billing.subscriptions set plan_id = $2, status = $3, seats = $4, price_per_employee = $5,
                     ends_at = $6, trial_ends_at = $7, provider = $8, provider_subscription_id = $9, billing_type = $10,
                     monthly_value = $11, next_due_date = $12, past_due_since = $13, grace_until = $14,
                     pending_plan_id = null, pending_seats = null, pending_price_per_employee = null,
                     pending_monthly_value = null, pending_since = null where id = $1""",
                snap["id"], snap["plan_id"], snap["status"], snap["seats"], snap["price_per_employee"], snap["ends_at"],
                snap["trial_ends_at"], snap["provider"], snap["provider_subscription_id"], snap["billing_type"],
                snap["monthly_value"], snap["next_due_date"], snap["past_due_since"], snap["grace_until"])


async def test_avisos_de_cobranca(client):
    """O job diário escreve na fila: demonstração acabando e fatura vencida, uma vez por dia."""
    from app.worker import daily_billing_notices
    out = await daily_billing_notices({})
    assert set(out) == {"demo", "overdue"}
    again = await daily_billing_notices({})
    assert again == {"demo": 0, "overdue": 0}


# ------------------------------------------------------------ verificação em duas etapas
async def test_duas_etapas_equipe_tavat(client, h):
    s = get_settings()
    cpf = new_cpf()
    r = await client.post("/admin/staff", headers=h("tavat"), json={
        "cpf": cpf, "full_name": "Financeiro Teste", "email": f"f{cpf}@exemplo.com", "role": "finance"})
    sess = await activate(client, cpf, r.json()["code"])
    uid = r.json()["user_id"]
    s.staff_require_2fa = True
    try:
        tok = auth(sess["access_token"])
        me = (await client.get("/admin/me", headers=tok)).json()
        assert me["mfa"] == {"required": True, "aal": "aal1", "ok": False}
        assert (await client.get("/admin/overview", headers=tok)).status_code == 403
        st = (await client.get("/auth/mfa", headers=tok)).json()
        assert st["required"] and not st["enabled"]
        en = (await client.post("/auth/mfa/enroll", headers=tok)).json()
        assert en["qr_code"].startswith("data:image/svg+xml;base64,") and en["secret"]
        bad = await client.post("/auth/mfa/verify", headers=tok, json={"factor_id": en["factor_id"], "code": "000000"})
        assert bad.status_code == 422
        s2 = await client.post("/auth/mfa/verify", headers=tok,
                               json={"factor_id": en["factor_id"], "code": totp(en["secret"])})
        assert s2.status_code == 200, s2.text
        tok2 = auth(s2.json()["access_token"])
        assert (await client.get("/admin/overview", headers=tok2)).status_code == 200
        # Login seguinte: senha certa, mas pede o código.
        lg = (await client.post("/auth/login", json={"cpf": cpf, "password": "senha-nova-123"})).json()
        assert lg["mfa_required"] and lg["factor_id"] == en["factor_id"]
        # A equipe não pode desligar; o owner pode redefinir (celular perdido).
        assert (await client.delete(f"/auth/mfa/{en['factor_id']}", headers=tok2)).status_code == 403
        assert (await client.post(f"/admin/staff/{uid}/reset-2fa", headers=h("tavat"))).status_code == 403  # owner sem 2 etapas
        s.staff_require_2fa = False
        assert (await client.post(f"/admin/staff/{uid}/reset-2fa", headers=h("tavat"))).status_code == 200
        lg = (await client.post("/auth/login", json={"cpf": cpf, "password": "senha-nova-123"})).json()
        assert "mfa_required" not in lg
    finally:
        s.staff_require_2fa = False
        await drop_staff(uid)
