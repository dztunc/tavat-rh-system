"""Regras que protegem o modelo de intermediação (docs/modelo-intermediacao.md): limite de recorrência com a mesma
empresa, recusa sem consequência no ranking, diária mínima do profissional, títulos de vaga como serviço pontual e
vocabulário de intermediação nas telas."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from app import db
from app.routers.marketplace import service_title

from .conftest import TENANT_A

pytestmark = pytest.mark.asyncio(loop_scope="session")
PAULA = "c0000000-0000-0000-0000-00000000000a"
ROOT = Path(__file__).resolve().parents[3]


async def paula_area() -> int:
    async with db.system_tx() as conn:
        return await conn.fetchval(
            "select area_id from professionals.profile_areas where user_id = $1::uuid order by area_id limit 1", PAULA)


async def open_opp(client, h, area, day, rate=150, start="10:00", end="16:00", **extra) -> str:
    """Vaga de aceite imediato já na onda aberta (todos os compatíveis podem aceitar)."""
    r = await client.post(f"/tenants/{TENANT_A}/opportunities", headers=h("rh_a"), json={
        "title": "Teste intermediação", "area_id": area, "work_date": str(day), "start_time": start,
        "end_time": end, "daily_rate": rate, "city": "Goiânia", "state": "GO", **extra})
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    async with db.system_tx() as conn:
        await conn.execute("update marketplace.opportunities set published_at = now() - interval '11 minutes' "
                           "where id = $1::uuid", oid)
    return oid


async def cleanup(created: list[str]) -> None:
    async with db.system_tx() as conn:
        for o in created:
            await conn.execute("delete from engagements.engagements where opportunity_id = $1::uuid", o)
            await conn.execute("delete from marketplace.applications where opportunity_id = $1::uuid", o)
            await conn.execute("delete from marketplace.opportunities where id = $1::uuid", o)
            await conn.execute("delete from notification.inbox where data ->> 'opportunity_id' = $1", o)
        await conn.execute("delete from notification.inbox where kind = 'recurrence_near_limit'")
        await conn.execute("delete from notification.sent_once where key like 'recurrence:%'")
        await conn.execute(DEFAULT_RULES)


DEFAULT_RULES = ("update marketplace.rules set max_jobs_week = 2, max_jobs_30d = 6, max_jobs_90d = 18, "
                 "max_consecutive_weeks = 3, max_same_slot_streak = 3, warn_ratio = 0.80")


def next_weekday(start: date, weekday: int) -> date:
    return start + timedelta(days=(weekday - start.weekday()) % 7)


async def set_rules(**values) -> None:
    sets = ", ".join(f"{k} = {int(v)}" for k, v in values.items())
    async with db.system_tx() as conn:
        await conn.execute(f"update marketplace.rules set {sets}")


async def accept(client, h, opp):
    return await client.post(f"/opportunities/{opp}/accept", headers=h("pro"))


async def test_limites_de_recorrencia(client, h):
    """As cinco janelas do anexo 2.2: semana, mesmo dia e horário, semanas seguidas, 30 dias e 90 dias."""
    area = await paula_area()
    base = next_weekday(date(2027, 3, 1), 0)          # uma segunda-feira sem trabalhos de Paula com a empresa A
    created: list[str] = []

    async def opp(day_offset, start="10:00", end="16:00"):
        oid = await open_opp(client, h, area, base + timedelta(days=day_offset), start=start, end=end)
        created.append(oid)
        return oid

    try:
        # 1. semana (padrão: 2 por semana)
        assert (await accept(client, h, await opp(0))).status_code == 201
        assert (await accept(client, h, await opp(1))).status_code == 201
        blocked = await opp(2)
        r = await accept(client, h, blocked)
        assert r.status_code == 409 and "por semana" in r.json()["detail"], r.text
        # a vaga bloqueada some do feed e do ranking; a empresa foi avisada (2 de 2 na semana = 100%)
        feed = (await client.get("/me/opportunities", headers=h("pro"))).json()
        assert all(f["opportunity_id"] != blocked for f in feed)
        async with db.system_tx() as conn:
            ranked = await conn.fetch("select professional_id from matching.rank_candidates($1::uuid, 300, false)",
                                      blocked)
            assert all(str(x["professional_id"]) != PAULA for x in ranked)
            assert await conn.fetchval("select count(*) from notification.inbox where kind = 'recurrence_near_limit' "
                                       "and tenant_id = $1::uuid", TENANT_A) >= 1

        # 2. mesmo dia e horário: com limite 1, a segunda-feira seguinte às 10:00 bloqueia; às 12:00 passa
        await set_rules(max_jobs_week=7, max_jobs_30d=30, max_jobs_90d=90, max_consecutive_weeks=52,
                        max_same_slot_streak=1)
        r = await accept(client, h, await opp(7))
        assert r.status_code == 409 and "mesmo dia e horário" in r.json()["detail"], r.text
        assert (await accept(client, h, await opp(7, "12:00", "17:00"))).status_code == 201

        # 3. semanas seguidas: já há trabalho nesta semana e na seguinte; com limite 2, a terceira bloqueia
        await set_rules(max_same_slot_streak=52, max_consecutive_weeks=2)
        r = await accept(client, h, await opp(15))
        assert r.status_code == 409 and "semanas seguidas" in r.json()["detail"], r.text
        assert (await accept(client, h, await opp(22))).status_code == 201     # depois de uma semana de pausa

        # 4. 30 dias: 4 trabalhos na janela (dias 0, 1, 7 e 22); com limite 4, o quinto bloqueia
        await set_rules(max_consecutive_weeks=52, max_jobs_30d=4)
        r = await accept(client, h, await opp(23))
        assert r.status_code == 409 and "30 dias" in r.json()["detail"], r.text

        # 5. 90 dias: com limite 4 e 30 dias liberado, o mesmo trabalho bloqueia pela janela longa
        await set_rules(max_jobs_30d=30, max_jobs_90d=4)
        r = await accept(client, h, await opp(60))
        assert r.status_code == 409 and "90 dias" in r.json()["detail"], r.text
    finally:
        await cleanup(created)


async def test_recusar_nao_rebaixa_no_ranking(client, h):
    """Liberdade de recusar: recusas nunca mudam a posição do profissional nas ofertas (modelo-intermediacao 4.4)."""
    area = await paula_area()
    saturday = next_weekday(date(2027, 4, 1), 5)      # Paula tem disponibilidade aos sábados
    created: list[str] = []

    async def position(opp: str) -> int:
        async with db.system_tx() as conn:
            ids = [str(x["professional_id"]) for x in await conn.fetch(
                "select professional_id from matching.rank_candidates($1::uuid, 300, false)", opp)]
        assert PAULA in ids
        return ids.index(PAULA)

    try:
        target = await open_opp(client, h, area, saturday)
        created.append(target)
        before = await position(target)
        for i in range(3):
            other = await open_opp(client, h, area, saturday + timedelta(days=7 * (i + 1)))
            created.append(other)
            async with db.system_tx() as conn:
                await conn.execute("""insert into marketplace.offers (opportunity_id, professional_id, tenant_id, wave)
                                      values ($1::uuid, $2::uuid, $3::uuid, 1) on conflict do nothing""",
                                   other, PAULA, TENANT_A)
            assert (await client.post(f"/opportunities/{other}/decline", headers=h("pro"))).status_code == 200
        assert await position(target) == before
    finally:
        await cleanup(created)


async def test_diaria_minima_e_orientacoes(client, h):
    area = await paula_area()
    created: list[str] = []
    try:
        cheap = await open_opp(client, h, area, date.today() + timedelta(days=9), rate=100,
                               site_notes="Apresente-se na recepção da loja.")
        created.append(cheap)
        feed = (await client.get("/me/opportunities", headers=h("pro"))).json()
        mine = next(f for f in feed if f["opportunity_id"] == cheap)
        assert mine["site_notes"] == "Apresente-se na recepção da loja."
        async with db.system_tx() as conn:
            await conn.execute("update professionals.profiles set hide_below_rate = true where user_id = $1::uuid", PAULA)
        feed = (await client.get("/me/opportunities", headers=h("pro"))).json()
        assert all(f["opportunity_id"] != cheap for f in feed)    # R$ 100 < diária mínima de Paula (R$ 150)
        prof = (await client.get("/me/professional", headers=h("pro"))).json()["profile"]
        assert prof["hide_below_rate"] is True
    finally:
        async with db.system_tx() as conn:
            await conn.execute("update professionals.profiles set hide_below_rate = false where user_id = $1::uuid", PAULA)
        await cleanup(created)


async def test_titulo_de_vaga_da_escala():
    area = await paula_area()
    async with db.system_tx() as conn:
        name = await conn.fetchval("select name from professionals.areas where id = $1", area)
        assert await service_title(conn, area, date(2027, 3, 6)) == f"{name} · sábado 06/03"


# Palavras de relação de emprego que não podem aparecer nos textos do marketplace (modelo-intermediacao 4.9).
# "contratar plano" continua valendo: é a empresa contratando a Tavat.
FORBIDDEN = re.compile(r"contrat(a|ar|ação|ações|ado|ada|e)\b|salári|chefe|supervisor|advertênc|puniç|demiss|"
                       r"\bjornada|funcionári", re.IGNORECASE)
CHECKED = [
    "apps/web/src/components/pro.tsx",
    "apps/web/src/components/marketplace.tsx",
    "apps/api/app/routers/marketplace.py",
    "apps/api/app/waves.py",
    "apps/web/content/docs/profissionais",
    "apps/web/content/docs/marketplace",
]


async def test_vocabulario_de_intermediacao():
    hits = []
    for rel in CHECKED:
        path = ROOT / rel
        files = sorted(path.glob("*.md")) if path.is_dir() else [path]
        for f in files:
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if FORBIDDEN.search(line) and "plano" not in line.lower():
                    hits.append(f"{f.relative_to(ROOT)}:{n}: {line.strip()[:120]}")
    assert not hits, "Vocabulário de emprego no marketplace:\n" + "\n".join(hits)


async def test_vaga_da_escala_nasce_rascunho(client, h):
    """Estudo escala × marketplace, prioridade 2: a ponte cria rascunhos. Ninguém é avisado até a empresa revisar
    (serviço, valor, orientações) e publicar; quem publicou e quando fica registrado."""
    from app.routers.marketplace import OpportunityIn, create_opportunity

    area = await paula_area()
    day = date.today() + timedelta(days=20)
    async with db.system_tx() as conn:
        rh = await conn.fetchval("select created_by from marketplace.opportunities where created_by is not null limit 1")
        oid = str(await create_opportunity(conn, TENANT_A, OpportunityIn(
            title=await service_title(conn, area, day), area_id=area, work_date=day, start_time="10:00",
            end_time="16:00", daily_rate=150, city="Goiânia", state="GO"), str(rh), "coverage_gap", draft=True))
    try:
        async with db.system_tx() as conn:
            o = await conn.fetchrow("select status, published_at, published_by from marketplace.opportunities "
                                    "where id = $1::uuid", oid)
            assert o["status"] == "draft" and o["published_at"] is None and o["published_by"] is None
            assert not await conn.fetchval("select count(*) from notification.inbox where data ->> 'opportunity_id' = $1", oid)
        feed = (await client.get("/me/opportunities", headers=h("pro"))).json()
        assert oid not in {f["opportunity_id"] for f in feed}, "rascunho não aparece para o profissional"
        assert (await client.post(f"/opportunities/{oid}/accept", headers=h("pro"))).status_code >= 400

        # a empresa revisa: decide o valor na vaga e acrescenta orientações
        r = await client.patch(f"/tenants/{TENANT_A}/opportunities/{oid}", headers=h("rh_a"),
                               json={"daily_rate": 175, "site_notes": "Apresentar-se na recepção.", "fill_mode": "instant"})
        assert r.status_code == 200, r.text
        bad = await client.patch(f"/tenants/{TENANT_A}/opportunities/{oid}", headers=h("rh_a"),
                                 json={"start_time": "17:00"})
        assert bad.status_code == 422
        assert (await client.patch(f"/tenants/{TENANT_A}/opportunities/{oid}", headers=h("colab_a"),
                                   json={"daily_rate": 1})).status_code in (403, 404)

        r = await client.post(f"/tenants/{TENANT_A}/opportunities/{oid}/publish", headers=h("rh_a"))
        assert r.status_code == 200, r.text and "notified" in r.json()
        async with db.system_tx() as conn:
            o = await conn.fetchrow("select status, daily_rate, published_at, published_by from marketplace.opportunities "
                                    "where id = $1::uuid", oid)
        assert o["status"] == "open" and float(o["daily_rate"]) == 175
        assert o["published_at"] is not None and o["published_by"] is not None

        # publicada não volta a ser editada nem publicada de novo
        assert (await client.post(f"/tenants/{TENANT_A}/opportunities/{oid}/publish", headers=h("rh_a"))).status_code == 409
        assert (await client.patch(f"/tenants/{TENANT_A}/opportunities/{oid}", headers=h("rh_a"),
                                   json={"daily_rate": 200})).status_code == 409
    finally:
        await cleanup([oid])
