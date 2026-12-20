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


async def open_opp(client, h, area, day, rate=150, **extra) -> str:
    """Vaga de aceite imediato já na onda aberta (todos os compatíveis podem aceitar)."""
    r = await client.post(f"/tenants/{TENANT_A}/opportunities", headers=h("rh_a"), json={
        "title": "Teste intermediação", "area_id": area, "work_date": str(day), "start_time": "10:00",
        "end_time": "16:00", "daily_rate": rate, "city": "Goiânia", "state": "GO", **extra})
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
        await conn.execute("update marketplace.rules set max_jobs_month = 8, max_consecutive_weeks = 3, warn_before = 2")


def next_weekday(start: date, weekday: int) -> date:
    return start + timedelta(days=(weekday - start.weekday()) % 7)


async def test_limite_de_recorrencia(client, h):
    area = await paula_area()
    base = next_weekday(date(2027, 3, 1), 0)          # uma segunda-feira sem trabalhos de Paula com a empresa A
    created: list[str] = []
    try:
        async with db.system_tx() as conn:
            await conn.execute("update marketplace.rules set max_jobs_month = 2, max_consecutive_weeks = 52")
        for i in range(3):
            created.append(await open_opp(client, h, area, base + timedelta(days=i)))
        assert (await client.post(f"/opportunities/{created[0]}/accept", headers=h("pro"))).status_code == 201
        assert (await client.post(f"/opportunities/{created[1]}/accept", headers=h("pro"))).status_code == 201
        r = await client.post(f"/opportunities/{created[2]}/accept", headers=h("pro"))
        assert r.status_code == 409 and "eventual" in r.json()["detail"], r.text
        # a vaga bloqueada some do feed e do ranking, e a empresa recebeu o aviso de que ela está perto do limite
        feed = (await client.get("/me/opportunities", headers=h("pro"))).json()
        assert all(f["opportunity_id"] != created[2] for f in feed)
        async with db.system_tx() as conn:
            ranked = await conn.fetch("select professional_id from matching.rank_candidates($1::uuid, 300, false)",
                                      created[2])
            assert all(str(x["professional_id"]) != PAULA for x in ranked)
            assert await conn.fetchval("select count(*) from notification.inbox where kind = 'recurrence_near_limit' "
                                       "and tenant_id = $1::uuid", TENANT_A) >= 1

        # semanas seguidas: com limite de 1 semana, a semana seguinte bloqueia e a outra depois do intervalo libera
        async with db.system_tx() as conn:
            await conn.execute("update marketplace.rules set max_jobs_month = 31, max_consecutive_weeks = 1")
        next_week = await open_opp(client, h, area, base + timedelta(days=7))
        after_gap = await open_opp(client, h, area, base + timedelta(days=14))
        created += [next_week, after_gap]
        r = await client.post(f"/opportunities/{next_week}/accept", headers=h("pro"))
        assert r.status_code == 409 and "semanas seguidas" in r.json()["detail"], r.text
        assert (await client.post(f"/opportunities/{after_gap}/accept", headers=h("pro"))).status_code == 201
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


def test_vocabulario_de_intermediacao():
    hits = []
    for rel in CHECKED:
        path = ROOT / rel
        files = sorted(path.glob("*.md")) if path.is_dir() else [path]
        for f in files:
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if FORBIDDEN.search(line) and "plano" not in line.lower():
                    hits.append(f"{f.relative_to(ROOT)}:{n}: {line.strip()[:120]}")
    assert not hits, "Vocabulário de emprego no marketplace:\n" + "\n".join(hits)
