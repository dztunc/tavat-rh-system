"""Central de documentação: agente que responde sobre a documentação, pedidos e avaliação das páginas.

- O agente (Claude) recebe a documentação inteira no início da conversa, com cache de prompt, e lê o
  OpenAPI real desta API pelas ferramentas. Só responde para quem está logado, com limite diário.
- Quando algo não existe, ele não registra nada sozinho: chama sugerir_pedido, a tela mostra o botão
  "Registrar como sugestão" e é a pessoa quem confirma (POST /help/requests).
- Pedidos vão para o backoffice e, com CLICKUP_API_TOKEN e CLICKUP_LIST_ID, para o ClickUp pelo worker.
"""

import json
import logging
import time
from datetime import date
from typing import Literal
from uuid import UUID

import asyncpg
import httpx
from anthropic.lib.tools import beta_async_tool
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from redis.asyncio import Redis

from .. import ai
from ..auth import current_claims
from ..config import get_settings
from ..db import system_tx, user_tx
from ..ratelimit import limit
from .admin import _plain, _require
from .assistant import ChatMsg

router = APIRouter(prefix="/help", tags=["docs"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])
log = logging.getLogger("tavat.help")

SYSTEM = """Você é o assistente da documentação da Tavat. A Tavat vende um software de escala 5x2 para a equipe
própria das empresas (RH, gerentes e colaboradores) e, como produto separado, o marketplace Tavat
Profissionais, que aproxima empresas e profissionais autônomos para trabalhos pontuais.
Responda em português do Brasil, curto e direto, para quem está lendo a documentação.

Regras:
- Sobre lacunas da escala, apresente primeiro as soluções internas (trocar folga, remanejar, hora extra,
  contratar para a equipe). O marketplace é uma opção para imprevistos e picos, nunca para substituir a
  equipe fixa.
- Responda só com base na documentação abaixo e no OpenAPI (ferramentas listar_endpoints e ver_endpoint).
  Nunca invente telas, botões, campos, preços ou prazos.
- Cite as páginas que usou como links markdown com o caminho exato da documentação, por exemplo
  [Gerar e publicar uma escala](/docs/escalas/gerar). Use só caminhos que aparecem na documentação.
- Seja honesto sobre o que não existe. Se a documentação diz que algo é planejado, diga "ainda não é possível
  hoje" e, se ela disser, quando está previsto. Se não está em lugar nenhum, diga que não existe e não está
  no plano publicado.
- Quando a resposta for "ainda não é possível" ou "não existe", chame sugerir_pedido com um título curto e uma
  descrição do que a pessoa quer. Isso só mostra um botão; quem registra é a pessoa. Não diga que registrou.
- Para perguntas de API, use as ferramentas para conferir o método, o caminho e os campos, e mostre um exemplo
  curto (curl, JavaScript fetch ou Python, o que a pessoa pedir; padrão curl). Caminhos começam com /api.
- Você não tem acesso a dados de empresas, colaboradores ou escalas e não executa nada no sistema.
- Fora do assunto Tavat, diga educadamente que só responde sobre a Tavat.
- Formato: parágrafos curtos e listas simples. Sem tabelas largas e sem títulos."""

_DOCS: dict = {"text": "", "at": 0.0}
_redis: Redis | None = None


async def docs_text() -> str:
    """Documentação em texto puro, servida pelo web. Cache de 10 minutos; se falhar, usa a última cópia."""
    now = time.monotonic()
    if _DOCS["text"] and now - _DOCS["at"] < 600:
        return _DOCS["text"]
    try:
        async with httpx.AsyncClient(timeout=10) as http:
            r = await http.get(get_settings().docs_source_url)
            r.raise_for_status()
            _DOCS.update(text=r.text, at=now)
    except Exception:   # noqa: BLE001
        log.warning("Documentação indisponível em %s", get_settings().docs_source_url)
        if not _DOCS["text"]:
            return ""
    return _DOCS["text"]


def _resolve(node, spec: dict, depth: int = 0):
    """Troca $ref pelos esquemas de components, até 4 níveis (o bastante para ler os campos)."""
    if isinstance(node, dict):
        ref = node.get("$ref")
        if ref and ref.startswith("#/components/schemas/"):
            if depth >= 4:
                return {"type": "object", "title": ref.rsplit("/", 1)[-1]}
            return _resolve(spec["components"]["schemas"][ref.rsplit("/", 1)[-1]], spec, depth + 1)
        return {k: _resolve(v, spec, depth) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v, spec, depth) for v in node]
    return node


def _tools(request: Request, actions: list[dict]):
    spec = request.app.openapi()

    @beta_async_tool
    async def listar_endpoints(tag: str = "") -> str:
        """Lista os endpoints da API da Tavat (método, caminho, seção e resumo), lidos do OpenAPI real.

        Args:
            tag: filtra por seção (auth, tenants, escalas, planner, marketplace, onboarding, assistant, docs, infra). Vazio = todas.
        """
        out = []
        for path, ops in spec["paths"].items():
            for method, op in ops.items():
                tags = op.get("tags") or []
                if "admin" in tags or (tag and tag not in tags):
                    continue
                desc = (op.get("description") or "").strip().split("\n")[0]
                out.append(f"{method.upper()} /api{path} [{', '.join(tags)}] {op.get('summary', '')}"
                           + (f": {desc}" if desc else ""))
        return "\n".join(out) or "Nenhum endpoint nessa seção."

    @beta_async_tool
    async def ver_endpoint(method: str, path: str) -> str:
        """Detalhes de um endpoint: parâmetros, corpo e respostas, com os esquemas resolvidos.

        Args:
            method: GET, POST, PUT, PATCH ou DELETE.
            path: caminho como aparece em listar_endpoints (com ou sem o prefixo /api).
        """
        p = path.removeprefix("/api") or "/"
        op = spec["paths"].get(p, {}).get(method.lower())
        if not op or "admin" in (op.get("tags") or []):
            return "Endpoint não encontrado. Use listar_endpoints para ver os caminhos."
        return json.dumps(_resolve(op, spec), ensure_ascii=False)[:12000]

    @beta_async_tool
    async def sugerir_pedido(titulo: str, descricao: str) -> str:
        """Mostra o botão "Registrar como sugestão" para algo que a Tavat ainda não faz. A pessoa confirma.

        Args:
            titulo: título curto do pedido (até 120 caracteres), ex.: "Colaborador escolher a própria folga".
            descricao: o que a pessoa quer e por quê, em 1 a 3 frases.
        """
        if not any(a["type"] == "request" for a in actions):
            actions.append({"type": "request", "title": titulo.strip()[:120], "description": descricao.strip()[:1500]})
        return "Botão mostrado para a pessoa confirmar."

    return [listar_endpoints, ver_endpoint, sugerir_pedido]


async def _who(claims: dict) -> str:
    """Papel de quem pergunta (sem dados pessoais), para a resposta valer para o caso dela."""
    async with user_tx(claims) as conn:
        roles = await conn.fetch(
            """select m.role, p.name as plan from identity.memberships m
               join platform.tenants t on t.id = m.tenant_id and t.status = 'active'
               left join billing.subscriptions s on s.tenant_id = m.tenant_id and s.status <> 'cancelled'
               left join billing.plans p on p.id = s.plan_id
               where m.user_id = $1::uuid and m.active""", claims["sub"])
        staff = await conn.fetchval(
            "select role from identity.platform_admins where user_id = $1::uuid and active", claims["sub"])
        pro = await conn.fetchval("select status from professionals.profiles where user_id = $1::uuid", claims["sub"])
    parts = [f"{r['role']} (plano {r['plan'] or 'sem assinatura'})" for r in roles]
    if staff:
        parts.append(f"equipe Tavat ({staff})")
    if pro:
        parts.append(f"profissional Tavat ({pro})")
    return ", ".join(parts) or "usuário sem empresa"


async def _count_today(sub: str) -> int:
    """Conta a pergunta do dia (Redis). Sem Redis, não bloqueia."""
    global _redis
    try:
        _redis = _redis or Redis.from_url(get_settings().redis_url)
        key = f"docs-ai:{sub}:{date.today().isoformat()}"
        n = await _redis.incr(key)
        if n == 1:
            await _redis.expire(key, 26 * 3600)
        return int(n)
    except Exception:   # noqa: BLE001
        return 0


@router.get("/status")
async def help_status() -> dict:
    """Se o chat da documentação está ligado (precisa da chave do Claude). Público."""
    return {"ai": ai.enabled(), "daily_limit": get_settings().docs_ai_daily_limit}


class HelpIn(BaseModel):
    messages: list[ChatMsg] = Field(min_length=1, max_length=20)
    page: str | None = Field(None, max_length=200, description="Caminho da página aberta, ex.: /docs/escalas/gerar")


@router.post("/assistant")
async def help_assistant(body: HelpIn, request: Request, claims: dict = Depends(current_claims)):
    """Pergunta ao agente da documentação. Só para quem está logado; limite diário por pessoa."""
    if not ai.enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "A IA da documentação está desligada.")
    s = get_settings()
    if await _count_today(claims["sub"]) > s.docs_ai_daily_limit:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Você chegou ao limite de {s.docs_ai_daily_limit} perguntas por hoje. A busca continua aberta.")
    docs = await docs_text()
    who = await _who(claims)
    actions: list[dict] = []
    messages = [{"role": m.role, "content": m.text} for m in body.messages]
    while messages and messages[0]["role"] != "user":
        messages = messages[1:]
    if not messages:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Envie uma pergunta.")
    system = [
        {"type": "text", "text": SYSTEM},
        {"type": "text", "text": f"<documentacao>\n{docs or '(documentação indisponível agora)'}\n</documentacao>",
         "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": f"Hoje é {date.today().isoformat()}. Quem pergunta: {who}."
                                 + (f" Página aberta: {body.page}." if body.page else "")},
    ]
    runner = ai.client().beta.messages.tool_runner(
        model=s.claude_model,
        max_tokens=4000,
        system=system,
        tools=_tools(request, actions),
        messages=messages,
        max_iterations=6,
        output_config={"effort": s.docs_effort},
        betas=[ai.FALLBACK_BETA],
        fallbacks="default",
    )
    try:
        final = await runner.until_done()
    except Exception as exc:   # noqa: BLE001
        log.exception("Falha no agente da documentação")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "A IA não respondeu. Tente de novo.") from exc
    if final.stop_reason == "refusal":
        return {"reply": "Não consigo ajudar com esse pedido.", "actions": []}
    return {"reply": ai.text_of(final).strip(), "actions": actions}


class RequestIn(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=3, max_length=2000)
    question: str | None = Field(None, max_length=2000)
    page: str | None = Field(None, max_length=200)
    tenant_id: UUID | None = None
    source: Literal["docs_ai", "docs_form"] = "docs_ai"


_arq = None


async def _enqueue_clickup(request_id: UUID) -> None:
    global _arq
    from arq import create_pool
    from arq.connections import RedisSettings
    try:
        _arq = _arq or await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
        await _arq.enqueue_job("clickup_create_task", str(request_id))
        state, err = "pending", None
    except Exception as exc:   # noqa: BLE001
        log.warning("Fila indisponível para o ClickUp: %s", exc)
        state, err = "failed", "Fila indisponível ao registrar"
    async with system_tx() as conn:
        await conn.execute("update platform.product_requests set clickup_status = $2, clickup_error = $3 where id = $1",
                           request_id, state, err)


@router.post("/requests", status_code=201)
async def create_request(body: RequestIn, claims: dict = Depends(current_claims)):
    """Registra um pedido de funcionalidade (vem do botão "Registrar como sugestão")."""
    try:
        async with user_tx(claims) as conn:
            rid = await conn.fetchval("select platform.create_product_request($1, $2, $3, $4, $5, $6)",
                                      body.title, body.description, body.question, body.page, body.tenant_id,
                                      body.source)
    except asyncpg.CheckViolationError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Limite de pedidos por dia atingido.") from exc
    s = get_settings()
    if s.clickup_api_token and s.clickup_list_id:
        await _enqueue_clickup(rid)
    return {"id": str(rid)}


class FeedbackIn(BaseModel):
    page: str = Field(min_length=1, max_length=200)
    helpful: bool
    comment: str | None = Field(None, max_length=1000)


@router.post("/feedback", status_code=204, dependencies=[Depends(limit("docs-feedback", 30, 3600))])
async def feedback(body: FeedbackIn) -> None:
    """"Este guia ajudou?". Público, sem identificação, com limite por IP."""
    async with system_tx() as conn:
        await conn.execute("insert into platform.docs_feedback (page, helpful, comment) values ($1, $2, $3)",
                           body.page, body.helpful, (body.comment or "").strip() or None)


# ---------------------------------------------------------------- backoffice
@admin_router.get("/requests")
async def admin_requests(status_: str | None = Query(None, alias="status"), claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        return _plain(await conn.fetch("select * from platform.admin_product_requests($1)", status_))


class RequestStatusIn(BaseModel):
    status: Literal["new", "planned", "done", "declined"]


@admin_router.patch("/requests/{request_id}")
async def admin_request_status(request_id: UUID, body: RequestStatusIn, claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn, "requests.manage")
        await conn.execute("select platform.admin_set_request_status($1, $2)", request_id, body.status)
    return {"ok": True}


@admin_router.post("/requests/{request_id}/clickup")
async def admin_request_retry(request_id: UUID, claims: dict = Depends(current_claims)):
    """Tenta de novo criar a tarefa no ClickUp."""
    async with user_tx(claims) as conn:
        await _require(conn, "requests.manage")
    s = get_settings()
    if not (s.clickup_api_token and s.clickup_list_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "ClickUp não configurado (CLICKUP_API_TOKEN e CLICKUP_LIST_ID).")
    await _enqueue_clickup(request_id)
    return {"ok": True}


@admin_router.get("/docs-feedback")
async def admin_docs_feedback(claims: dict = Depends(current_claims)):
    async with user_tx(claims) as conn:
        await _require(conn)
        return _plain(await conn.fetch("select * from platform.admin_docs_feedback()"))
