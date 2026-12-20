"""Fase 0 do relatório de lacunas: suspensão vale de verdade, marketplace exige plano, login tem limite."""

from datetime import date, timedelta

import pytest

from app import db
from app.config import get_settings

from .conftest import TENANT_B, USERS

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _set_tenant_status(status: str) -> None:
    async with db.system_tx() as conn:
        await conn.execute("update platform.tenants set status = $2 where id = $1::uuid", TENANT_B, status)


async def test_empresa_suspensa_perde_acesso_e_volta(client, h):
    r = await client.get(f"/tenants/{TENANT_B}/employees", headers=h("rh_b"))
    assert r.status_code == 200 and r.json()["total"] > 0
    await _set_tenant_status("suspended")
    try:
        r = await client.get(f"/tenants/{TENANT_B}/employees", headers=h("rh_b"))
        assert r.status_code == 403 or r.json()["total"] == 0, r.text
        r = await client.get(f"/tenants/{TENANT_B}/opportunities", headers=h("rh_b"))
        assert r.status_code == 403, r.text
        # Leitura direta com as permissões do usuário (o que a RLS deixa passar).
        from app.auth import decode_token
        tok = h("rh_b")["Authorization"].split()[1]
        async with db.user_tx(decode_token(tok)) as conn:
            assert await conn.fetchval("select count(*) from workforce.employees where tenant_id = $1::uuid", TENANT_B) == 0
            assert await conn.fetchval("select count(*) from organization.teams where tenant_id = $1::uuid", TENANT_B) == 0
        me = (await client.get("/me", headers=h("rh_b"))).json()
        assert all(m["tenant_id"] != TENANT_B for m in me["memberships"])
        # O profissional não vê vagas da empresa suspensa no feed.
        feed = (await client.get("/me/opportunities", headers=h("pro"))).json()
        assert all(o["company"] != "Grupo Exemplo B" for o in feed)
    finally:
        await _set_tenant_status("active")
    r = await client.get(f"/tenants/{TENANT_B}/employees", headers=h("rh_b"))
    assert r.status_code == 200 and r.json()["total"] > 0


async def test_plano_de_escala_vencido_nao_bloqueia_o_marketplace(client, h):
    """Mudou com a prioridade 4 do estudo escala × marketplace: o marketplace é outro produto, sem mensalidade.
    Plano de escala vencido bloqueia a escala, não a vaga aberta à mão (que depende só da ativação do marketplace)."""
    created = None
    async with db.system_tx() as conn:
        before = await conn.fetchval("select ends_at from billing.subscriptions where tenant_id = $1::uuid", TENANT_B)
        await conn.execute("update billing.subscriptions set ends_at = now() - interval '1 hour' where tenant_id = $1::uuid",
                           TENANT_B)
    try:
        from fastapi import HTTPException

        from app.billing import require_plan
        async with db.system_tx() as conn:
            with pytest.raises(HTTPException) as exc:
                await require_plan(conn, TENANT_B, "escala")
        assert exc.value.status_code == 402 and "terminou" in exc.value.detail
        body = {"title": "Teste plano vencido", "area_id": 3, "work_date": str(date.today() + timedelta(days=3)),
                "start_time": "10:00", "end_time": "18:00", "daily_rate": 150, "fill_mode": "review",
                "city": "Goiânia", "state": "GO"}
        r = await client.post(f"/tenants/{TENANT_B}/opportunities", headers=h("rh_b"), json=body)
        assert r.status_code == 201, r.text
        created = r.json()["id"]
    finally:
        async with db.system_tx() as conn:
            await conn.execute("update billing.subscriptions set ends_at = $2 where tenant_id = $1::uuid", TENANT_B, before)
            if created:
                await conn.execute("delete from notification.inbox where data ->> 'opportunity_id' = $1", created)
                await conn.execute("delete from marketplace.opportunities where id = $1::uuid", created)


async def test_login_tem_limite_por_cpf(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit", True)
    from app import ratelimit
    cpf = USERS["colab_a"]
    try:
        await ratelimit._conn().delete(f"rl:login-cpf:{cpf}")
    except Exception:   # noqa: BLE001
        pytest.skip("Redis indisponível")
    codes = []
    for _ in range(12):
        r = await client.post("/auth/login", json={"cpf": cpf, "password": "senha-errada"})
        codes.append(r.status_code)
    await ratelimit._conn().delete(f"rl:login-cpf:{cpf}", "rl:login-ip:127.0.0.1")
    assert 429 in codes and codes.index(429) == 10, codes
