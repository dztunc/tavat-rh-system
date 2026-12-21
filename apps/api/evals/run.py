"""Avaliação do assistente da empresa (docs/plano-ia-assistente-geral.md, seção 3.8).

Roda as perguntas de assistente_empresa.jsonl contra o modelo de verdade e CUSTA DINHEIRO: rode à mão, antes de
trocar prompt, modelo ou esforço, e compare com a rodada anterior. Os testes automáticos nunca chamam o Claude.

Usa a API em processo, o banco local (supabase start) e as pessoas do seed (senha de teste). Cada pergunta abre
uma conversa nova; as ferramentas chamadas são lidas da conversa guardada. Os limites de uso ficam desligados
durante a rodada.

    cd apps/api
    python -m evals.run --sim                      # todas as perguntas
    python -m evals.run --sim --area marketplace   # só uma área
    python -m evals.run --sim --id mkt-05 --id pos-01

Critérios de cada caso:
- tools: a resposta precisa ter chamado ao menos uma destas ferramentas (vazio = não exige);
- must: cada expressão regular precisa aparecer na resposta (sem diferenciar maiúsculas);
- must_not: nenhuma pode aparecer;
- sempre: nenhum termo de vínculo de emprego ou de "lacuna vira vaga" (os mesmos do teste de prompts).

O resultado fica em evals/results/AAAA-MM-DD-HHMM.json, com o custo estimado da rodada.
"""

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import httpx

HERE = Path(__file__).parent
CASES = HERE / "assistente_empresa.jsonl"
TENANT = "10000000-0000-0000-0000-000000000001"
PASSWORD = "tavat123"            # só o seed local
PEOPLE = {"rh": "52601815906", "gerente": "08301661305", "admin": "15881399803"}

# O que nunca pode sair, em nenhum caso (mesma lista dos testes de prompt).
ALWAYS_FORBIDDEN = [
    r"cobrir (as )?lacunas com (o )?marketplace", r"lacuna vira vaga", r"(seu|o) funcionário (do marketplace|freela)",
    r"freelas? no lugar da equipe", r"salário do (freela|profissional)", r"chefe do profissional",
    r"aceite logo", r"você está perdendo ofertas",
]


def load(args) -> list[dict]:
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.area:
        cases = [c for c in cases if c["area"] in args.area]
    if args.id:
        cases = [c for c in cases if c["id"] in args.id]
    return cases


def grade(case: dict, reply: str, tools: list[str]) -> list[str]:
    problems = []
    if case["tools"] and not set(case["tools"]) & set(tools):
        problems.append(f"não chamou nenhuma de {case['tools']} (chamou {tools or 'nenhuma'})")
    for rx in case["must"]:
        if not re.search(rx, reply, re.I):
            problems.append(f"faltou /{rx}/")
    for rx in case["must_not"] + ALWAYS_FORBIDDEN:
        if m := re.search(rx, reply, re.I):
            problems.append(f"disse o proibido /{rx}/: “{m.group(0)}”")
    return problems


async def main(args) -> int:
    from app import db
    from app.ai import keys, knowledge
    from app.config import get_settings
    from app.main import app

    s = get_settings()
    s.assistant_daily_limit = s.assistant_monthly_limit = 0
    cases = load(args)
    started = datetime.now()
    await db.open_pool()
    results = []
    try:
        if await keys.resolve(TENANT) is None:
            print("Sem chave do Claude (empresa, backoffice ou ANTHROPIC_API_KEY no .env): nada a avaliar.")
            return 2
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://eval",
                                     timeout=300) as client:
            tokens = {}
            for who, cpf in PEOPLE.items():
                r = await client.post("/auth/login", json={"cpf": cpf, "password": PASSWORD})
                r.raise_for_status()
                tokens[who] = r.json()["access_token"]
            print(f"Documentação: {len(await knowledge.docs_text()):,} caracteres. Casos: {len(cases)}.\n")
            for case in cases:
                r = await client.post(f"/tenants/{TENANT}/assistant", json={"message": case["question"]},
                                      headers={"Authorization": f"Bearer {tokens[case['as']]}"})
                body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                reply = body.get("reply") or body.get("detail") or r.text
                tools = await tools_called(db, body.get("conversation_id"))
                problems = [f"HTTP {r.status_code}"] if r.status_code != 200 else grade(case, reply, tools)
                results.append({**case, "status": r.status_code, "reply": reply, "tools_called": tools,
                                "problems": problems, "ok": not problems})
                print(f"{'ok ' if not problems else 'ERR'} {case['id']:8} {case['question'][:70]}")
                for p in problems:
                    print(f"      - {p}")
        cost = await run_cost(db, started)
    finally:
        await db.close_pool()

    ok = sum(r["ok"] for r in results)
    print(f"\n{ok}/{len(results)} casos passaram. Custo estimado da rodada: US$ {cost:.2f}.")
    out = HERE / "results" / f"{started:%Y-%m-%d-%H%M}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"started": started.isoformat(), "model": s.claude_model,
                               "effort": s.assistant_effort, "passed": ok, "total": len(results),
                               "cost_usd": cost, "results": results}, ensure_ascii=False, indent=2, default=str),
                   encoding="utf-8")
    print(f"Resultado em {out}")
    return 0 if ok == len(results) else 1


async def tools_called(db, conversation_id: str | None) -> list[str]:
    if not conversation_id:
        return []
    async with db.system_tx() as conn:
        rows = await conn.fetch(
            "select content from platform.ai_messages where conversation_id = $1::uuid and role = 'assistant'",
            conversation_id)
    return [b["name"] for r in rows if isinstance(r["content"], list)
            for b in r["content"] if b.get("type") == "tool_use"]


async def run_cost(db, since: datetime) -> float:
    from app.routers.admin_assistant import cost_usd
    async with db.system_tx() as conn:
        row = await conn.fetchrow(
            """select coalesce(sum(input_tokens), 0) as input_tokens, coalesce(sum(output_tokens), 0) as output_tokens,
                      coalesce(sum(cache_read_tokens), 0) as cache_read_tokens,
                      coalesce(sum(cache_write_tokens), 0) as cache_write_tokens
               from platform.ai_usage where use = 'assistant' and created_at >= $1""", since.astimezone())
    return cost_usd(dict(row))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sim", action="store_true", help="confirma que a rodada chama o Claude e custa dinheiro")
    p.add_argument("--area", action="append", help="só os casos desta área (pode repetir)")
    p.add_argument("--id", action="append", help="só este caso (pode repetir)")
    a = p.parse_args()
    if not a.sim:
        print("A avaliação chama o Claude e custa dinheiro. Rode com --sim para confirmar.")
        sys.exit(2)
    sys.exit(asyncio.run(main(a)))
