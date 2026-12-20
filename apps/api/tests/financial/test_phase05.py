"""Financeiro, Fase 0.5: regressão das correções críticas (docs/financial, RISK-FIN-R1 a R8)."""

import time
from contextlib import asynccontextmanager

import pytest

from app import db
from app.financial.adapters.gateways import registry
from app.financial.errors import GatewayUnavailable
from app.config import Settings, get_settings
from app.routers import billing

from ..conftest import TENANT_B, USERS
from ..test_phase1 import promoted

pytestmark = pytest.mark.asyncio(loop_scope="session")

INFO = {"billing_name": "Grupo B", "cpf_cnpj": "11.222.333/0001-81", "email": "fin@exemplo.com", "billing_type": "PIX"}


def cfg(**kw) -> Settings:
    base = {"app_env": "production", "billing_provider": "asaas", "asaas_env": "production",
            "asaas_api_key": "chave", "asaas_webhook_token": "token"}
    return Settings(_env_file=None, **(base | kw))


@asynccontextmanager
async def sandbox_b():
    """Assinatura da empresa B como no seed ao final, e o rh_b como admin durante o teste."""
    async with db.system_tx() as conn:
        snap = dict(await conn.fetchrow("select * from billing.subscriptions where tenant_id = $1::uuid", TENANT_B))
    try:
        async with promoted(USERS["rh_b"], TENANT_B):
            yield snap
    finally:
        async with db.system_tx() as conn:
            await conn.execute("delete from billing.invoices where tenant_id = $1::uuid", TENANT_B)
            await conn.execute("delete from billing.customers where tenant_id = $1::uuid", TENANT_B)
            await conn.execute("delete from billing.provider_operations where tenant_id = $1::uuid", TENANT_B)
            await conn.execute("delete from billing.webhook_events where id like 'f05_%'")
            await conn.execute(
                """update billing.subscriptions set plan_id = $2, status = $3, seats = $4, price_per_employee = $5,
                     ends_at = $6, trial_ends_at = $7, provider = $8, provider_subscription_id = $9, billing_type = $10,
                     monthly_value = $11, next_due_date = $12, past_due_since = $13, grace_until = $14,
                     pending_plan_id = null, pending_seats = null, pending_price_per_employee = null,
                     pending_monthly_value = null, pending_since = null where id = $1""",
                snap["id"], snap["plan_id"], snap["status"], snap["seats"], snap["price_per_employee"], snap["ends_at"],
                snap["trial_ends_at"], snap["provider"], snap["provider_subscription_id"], snap["billing_type"],
                snap["monthly_value"], snap["next_due_date"], snap["past_due_since"], snap["grace_until"])


async def contract(client, h, seats: int = 50):
    return await client.post(f"/tenants/{TENANT_B}/billing/subscribe", headers=h("rh_b"),
                             json={"plan_id": "starter", "seats": seats, **INFO})


async def psid_b() -> str:
    async with db.system_tx() as conn:
        return await conn.fetchval("select provider_subscription_id from billing.subscriptions where tenant_id = $1::uuid "
                                   "and status <> 'cancelled'", TENANT_B)


# ------------------------------------------------------------ R1 e R8: gateway e ambiente explícitos
async def test_configuracao_bloqueia_combinacoes_proibidas():
    assert registry.config_errors(cfg()) == []                                              # produção certa
    assert registry.config_errors(cfg(asaas_api_key=""))                                    # sem chave
    assert registry.config_errors(cfg(asaas_webhook_token=""))                              # sem token do webhook
    assert registry.config_errors(cfg(billing_provider="simulated"))                        # simulado em produção
    assert registry.config_errors(cfg(asaas_env="sandbox"))                                 # sandbox em produção
    assert registry.config_errors(cfg(billing_provider="pagarme"))                          # gateway desconhecido
    assert registry.config_errors(cfg(billing_provider=""))                                 # não declarado
    assert registry.config_errors(cfg(app_env="prod"))                                      # ambiente desconhecido
    assert registry.config_errors(cfg(app_env="staging", asaas_env="sandbox")) == []        # homologação no sandbox
    # Desenvolvimento: sem declarar, a chave decide (compatível); declarar asaas sem chave falha.
    dev = cfg(app_env="development", billing_provider="", asaas_api_key="", asaas_webhook_token="")
    assert registry.config_errors(dev) == [] and registry.resolve_provider(dev) == "simulated"
    assert registry.config_errors(cfg(app_env="development", asaas_api_key=""))
    with pytest.raises(RuntimeError):
        registry.check_config(cfg(billing_provider="simulated"))
    assert Settings.model_fields["app_env"].default == "production"                         # padrão restritivo


async def test_simulacao_fica_fora_do_router_principal():
    """A rota de simulação mora num router que o main.py só registra em desenvolvimento."""
    def paths(r):
        return {getattr(x, "path", "") for x in r.routes}
    assert not any("simulate" in p for p in paths(billing.router))
    assert any("simulate" in p for p in paths(billing.dev_router))


# ------------------------------------------------------------ R3, R5 e R7: operação no gateway
async def test_contratacao_registra_operacoes(client, h):
    async with sandbox_b():
        r = await contract(client, h)
        assert r.status_code == 200, r.text
        async with db.system_tx() as conn:
            ops = await conn.fetch("""select operation, status, external_id, external_reference, subscription_id
                                      from billing.provider_operations where tenant_id = $1::uuid order by created_at""",
                                   TENANT_B)
        kinds = [(o["operation"], o["status"]) for o in ops]
        assert ("create_customer", "succeeded") in kinds and ("create_subscription", "succeeded") in kinds
        sub_op = next(o for o in ops if o["operation"] == "create_subscription")
        assert sub_op["external_reference"].startswith("tavat-sub-") and sub_op["subscription_id"]
        assert sub_op["external_id"] == await psid_b()
        # Contratar de novo atualiza a mesma assinatura no gateway, não cria outra.
        assert (await contract(client, h, seats=60)).status_code == 200
        async with db.system_tx() as conn:
            assert await conn.fetchval("""select count(*) from billing.provider_operations where tenant_id = $1::uuid
                                          and operation = 'create_subscription'""", TENANT_B) == 1


async def test_timeout_fica_desconhecido_e_concilia_sem_duplicar(client, h, monkeypatch):
    async with sandbox_b():
        async with db.system_tx() as conn:          # empresa sem assinatura no gateway ainda
            await conn.execute("update billing.subscriptions set provider_subscription_id = null where tenant_id = $1::uuid",
                               TENANT_B)
        created = []

        async def timeout(**kw):
            created.append(kw["external_reference"])
            raise GatewayUnavailable()
        monkeypatch.setattr(registry.get("simulated"), "create_subscription", timeout)
        r = await contract(client, h)
        assert r.status_code == 503
        async with db.system_tx() as conn:
            op = await conn.fetchrow("""select status, external_reference from billing.provider_operations
                                        where tenant_id = $1::uuid and operation = 'create_subscription'""", TENANT_B)
            assert op["status"] == "unknown"
            assert await psid_b() is None                                 # nada ativado sem confirmação

        # Nova tentativa: concilia primeiro. O gateway diz que a assinatura existe: adota, não cria outra.
        async def found(ref):
            assert ref == op["external_reference"]
            return "sub_conciliada_1"
        monkeypatch.setattr(registry.get("simulated"), "find_subscription", found)
        r = await contract(client, h)
        assert r.status_code == 200, r.text
        assert len(created) == 1 and await psid_b() == "sub_conciliada_1"
        async with db.system_tx() as conn:
            assert await conn.fetchval("""select status from billing.provider_operations where tenant_id = $1::uuid
                                          and operation = 'create_subscription'""", TENANT_B) == "succeeded"


async def test_timeout_e_gateway_sem_registro_cria_de_novo(client, h, monkeypatch):
    async with sandbox_b():
        async with db.system_tx() as conn:
            await conn.execute("update billing.subscriptions set provider_subscription_id = null where tenant_id = $1::uuid",
                               TENANT_B)
        real = registry.get("simulated").create_subscription
        calls = {"n": 0}

        async def flaky(**kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise GatewayUnavailable()
            return await real(**kw)

        async def not_found(ref):
            return None
        monkeypatch.setattr(registry.get("simulated"), "create_subscription", flaky)
        monkeypatch.setattr(registry.get("simulated"), "find_subscription", not_found)
        assert (await contract(client, h)).status_code == 503
        assert (await contract(client, h)).status_code == 200       # não achou no gateway: pode criar
        async with db.system_tx() as conn:
            rows = [r["status"] for r in await conn.fetch(
                """select status from billing.provider_operations where tenant_id = $1::uuid
                   and operation = 'create_subscription' order by created_at""", TENANT_B)]
        assert rows == ["failed", "succeeded"] and calls["n"] == 2


async def test_contratacao_simultanea_espera(client, h):
    async with sandbox_b():
        async with db.system_tx() as conn:
            await conn.execute("update billing.subscriptions set provider_subscription_id = null where tenant_id = $1::uuid",
                               TENANT_B)
            await conn.execute(
                """insert into billing.provider_operations (id, tenant_id, provider, environment, operation, external_reference)
                   values (gen_random_uuid(), $1::uuid, 'simulated', 'simulated', 'create_subscription', 'tavat-sub-x')""",
                TENANT_B)
        r = await contract(client, h)
        assert r.status_code == 409


# ------------------------------------------------------------ R4 e R5: webhook
async def webhook(client, event_id: str, event: str, payment: dict):
    return await client.post("/billing/webhook/asaas", json={"id": event_id, "event": event, "payment": payment},
                             headers={"asaas-access-token": "token-f05"})


async def test_webhook_nao_volta_status_e_aceita_estorno(client, h):
    s = get_settings()
    s.asaas_webhook_token = "token-f05"
    try:
        async with sandbox_b():
            assert (await contract(client, h)).status_code == 200
            pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": await psid_b(), "value": 250,
                   "dueDate": "2026-12-25", "billingType": "PIX", "status": "RECEIVED", "paymentDate": "2026-12-24"}
            assert (await webhook(client, "f05_1", "PAYMENT_RECEIVED", pay)).json()["result"] == "paid"
            # Evento atrasado de criação (PENDING) depois do pagamento: não volta. Sem gateway para confirmar, fica pago.
            r = await webhook(client, "f05_2", "PAYMENT_CREATED", pay | {"status": "PENDING"})
            assert r.json()["result"] == "paid"
            # Vencido depois de pago também não volta e não põe a assinatura em atraso.
            assert (await webhook(client, "f05_3", "PAYMENT_OVERDUE", pay | {"status": "OVERDUE"})).json()["result"] == "paid"
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["subscription"]["status"] == "active"
            async with db.system_tx() as conn:
                note = await conn.fetchval("select error from billing.webhook_events where id = 'f05_2'")
                assert "não aplicada" in note                              # o evento original fica guardado
            # Estorno é transição legítima.
            assert (await webhook(client, "f05_4", "PAYMENT_REFUNDED", pay | {"status": "REFUNDED"})).json()["result"] == "refunded"
            # 100 reentregas do mesmo evento: um efeito só.
            for _ in range(100):
                assert (await webhook(client, "f05_4", "PAYMENT_REFUNDED", pay | {"status": "REFUNDED"})).json()["result"] == "repetido"
    finally:
        s.asaas_webhook_token = ""


async def test_transicao_duvidosa_confirmada_no_gateway(client, h, monkeypatch):
    s = get_settings()
    s.asaas_webhook_token = "token-f05"
    try:
        async with sandbox_b():
            assert (await contract(client, h)).status_code == 200
            pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": await psid_b(), "value": 250,
                   "dueDate": "2026-12-25", "billingType": "BOLETO", "status": "RECEIVED_IN_CASH", "paymentDate": "2026-12-24"}
            assert (await webhook(client, "f05_5", "PAYMENT_RECEIVED_IN_CASH", pay)).json()["result"] == "paid"

            async def remote(pid):
                return "pending"                                           # o recebimento em dinheiro foi desfeito
            # O evento veio pelo webhook do Asaas: quem confirma é o gateway de origem do evento (router.for_record).
            monkeypatch.setattr(registry.get("asaas"), "get_payment_status", remote)
            r = await webhook(client, "f05_6", "PAYMENT_RECEIVED_IN_CASH_UNDONE", pay | {"status": "PENDING"})
            assert r.json()["result"] == "pending"
    finally:
        s.asaas_webhook_token = ""


async def test_webhook_antes_da_assinatura_fica_pendente_e_reprocessa(client, h):
    s = get_settings()
    s.asaas_webhook_token = "token-f05"
    try:
        async with sandbox_b():
            pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": "sub_f05_ainda_nao_gravada", "value": 250,
                   "dueDate": "2026-12-25", "billingType": "PIX", "status": "PENDING"}
            assert (await webhook(client, "f05_7", "PAYMENT_CREATED", pay)).json()["result"] == billing.WAITING
            # Reentrega de evento ainda pendente tenta de novo (não responde "repetido").
            assert (await webhook(client, "f05_7", "PAYMENT_CREATED", pay)).json()["result"] == billing.WAITING
            async with db.system_tx() as conn:
                await conn.execute("""update billing.subscriptions set provider_subscription_id = 'sub_f05_ainda_nao_gravada'
                                      where tenant_id = $1::uuid and status <> 'cancelled'""", TENANT_B)
            assert await billing.process_event("f05_7") == "pending"
            async with db.system_tx() as conn:
                inv = await conn.fetchrow("select subscription_id from billing.invoices where provider_payment_id = $1",
                                          pay["id"])
                assert inv["subscription_id"] is not None
    finally:
        s.asaas_webhook_token = ""


# ------------------------------------------------------------ R6: carência numa data só
async def test_carencia_gravada_na_entrada_em_atraso(client, h):
    s = get_settings()
    s.asaas_webhook_token = "token-f05"
    try:
        async with sandbox_b():
            assert (await contract(client, h)).status_code == 200
            async with db.system_tx() as conn:          # cliente que já paga (demonstração não entra em atraso)
                await conn.execute("""update billing.subscriptions set status = 'active', pending_plan_id = null
                                      where tenant_id = $1::uuid and status <> 'cancelled'""", TENANT_B)
            pay = {"id": f"pay_f05_{time.time_ns()}", "subscription": await psid_b(), "value": 250,
                   "dueDate": "2026-12-25", "billingType": "PIX", "status": "OVERDUE"}
            assert (await webhook(client, "f05_8", "PAYMENT_OVERDUE", pay)).json()["result"] == "overdue"
            async with db.system_tx() as conn:
                days = await conn.fetchval("""select extract(epoch from grace_until - now()) / 86400 from billing.subscriptions
                                              where tenant_id = $1::uuid and status <> 'cancelled'""", TENANT_B)
                assert s.billing_grace_days - 0.1 < float(days) <= s.billing_grace_days
                # Mudar a configuração depois não muda o prazo de quem já está em atraso: banco e API leem a data.
                s.billing_grace_days, old = 30, s.billing_grace_days
                try:
                    ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
                    assert ov["grace_days_left"] == old
                finally:
                    s.billing_grace_days = old
                await conn.execute("""update billing.subscriptions set grace_until = now() - interval '1 minute'
                                      where tenant_id = $1::uuid and status <> 'cancelled'""", TENANT_B)
            ov = (await client.get(f"/tenants/{TENANT_B}/billing", headers=h("rh_b"))).json()
            assert ov["entitlements"]["expired"] is True and ov["grace_days_left"] == 0
            # Pagou: sai do atraso e a data some.
            assert (await webhook(client, "f05_9", "PAYMENT_RECEIVED", pay | {"status": "RECEIVED"})).json()["result"] == "paid"
            async with db.system_tx() as conn:
                assert await conn.fetchval("""select grace_until from billing.subscriptions where tenant_id = $1::uuid
                                              and status <> 'cancelled'""", TENANT_B) is None
    finally:
        s.asaas_webhook_token = ""


async def test_backoffice_marca_atraso_com_a_mesma_regra(client, h):
    async with sandbox_b() as snap:
        body = {"plan_id": snap["plan_id"], "status": "past_due", "seats": snap["seats"] or 10}
        assert (await client.put(f"/admin/tenants/{TENANT_B}/subscription", headers=h("tavat"), json=body)).status_code == 200
        async with db.system_tx() as conn:
            row = await conn.fetchrow("""select past_due_since, grace_until from billing.subscriptions
                                         where tenant_id = $1::uuid and status <> 'cancelled'""", TENANT_B)
        assert row["past_due_since"] and row["grace_until"]
        assert (await client.put(f"/admin/tenants/{TENANT_B}/subscription", headers=h("tavat"),
                                 json=body | {"status": "active"})).status_code == 200
        async with db.system_tx() as conn:
            assert await conn.fetchval("""select grace_until from billing.subscriptions
                                          where tenant_id = $1::uuid and status <> 'cancelled'""", TENANT_B) is None
