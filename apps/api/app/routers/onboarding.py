"""Atendimento da landing: conversa de cadastro (Claude) e envio do cadastro.

O roteiro (ordem das perguntas e validações) continua no front e é refeito aqui no envio.
O Claude cuida do que um roteiro fixo não resolve: entender respostas soltas ("sou a Ana, da loja X"),
responder dúvidas sobre a Tavat no meio do cadastro e manter o tom. Sem ANTHROPIC_API_KEY, ou se a
chamada falhar, a rota responde `{"enabled": false}` e a landing segue com o roteiro local.
"""

import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from .. import ai, notify, signups
from ..config import get_settings
from ..db import system_tx
from ..ratelimit import limit
from .auth import hash_code

router = APIRouter(prefix="/onboarding", tags=["onboarding"])
log = logging.getLogger("tavat.onboarding")

SYSTEM = """Você é a atendente da Tavat na página de cadastro. Fala português do Brasil, com frases curtas,
calorosas e diretas, como uma pessoa no WhatsApp. Nunca use listas, markdown ou emojis.

O que é a Tavat:
- Tavat Empresas: software de escala para varejo (lojas, shoppings, concessionárias, farmácias). Monta a
  escala 5x2 automaticamente, checa folgas, domingos e limites da CLT, e mostra os dias em que vai faltar gente.
- Tavat Profissionais: marketplace de renda extra, um produto separado da escala. Empresas publicam
  trabalhos pontuais (um imprevisto, um dia de mais movimento) e profissionais autônomos perto da loja
  escolhem se aceitam, nos dias livres, veem a diária antes de aceitar e recebem no Pix.
- A escala é para a equipe da própria empresa. O marketplace não serve para substituir essa equipe.
- Quem tem carteira assinada numa empresa não pode fazer freela nela (a lei proíbe); nas outras, pode.
- O login é pelo CPF e senha. Depois do cadastro a pessoa recebe um código para criar a senha.

Você recebe o campo que está sendo perguntado, a pergunta feita e a mensagem da pessoa. Decida:
- intent "answer": a mensagem responde à pergunta. Em "value", devolva só o valor limpo para o campo
  (ex.: "Sou a Ana Souza, gerente" -> "Ana Souza"). Em "reply", no máximo uma frase curta de reconhecimento,
  ou nada. Não faça a próxima pergunta: o sistema faz.
- intent "question": a pessoa perguntou algo. Responda em "reply" (1 ou 2 frases) só com o que está acima;
  se não souber (preço, contrato, prazos), diga que o time comercial responde pelo WhatsApp depois do
  cadastro. Em "value", string vazia.
- intent "other": não dá para entender ou é fora do assunto. Em "reply", peça de novo de um jeito gentil.
Nunca invente valores, prazos, preços ou promessas. Nunca peça dados além do campo atual."""

SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["answer", "question", "other"]},
        "value": {"type": "string"},
        "reply": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["intent", "value", "reply"],
    "additionalProperties": False,
}


class TurnIn(BaseModel):
    flow: Literal["emp", "pro"]
    field: str = Field(max_length=30)
    question: str = Field(max_length=600)
    value: str = Field(max_length=400)
    history: list[dict] = Field(default_factory=list, max_length=40)


@router.get("/plans")
async def public_plans():
    """Planos públicos (para a página de preços e o cadastro)."""
    async with system_tx() as conn:
        rows = await conn.fetch(
            """select id, name, kind, description, price_per_employee_cents / 100.0 as price_per_employee,
                      min_monthly_cents / 100.0 as min_monthly, max_employees, duration_hours,
                      contact_sales, features from billing.plans where active and public order by sort""")
    # Centavos no banco (ADR-005); a página de preços recebe reais, com os mesmos nomes.
    return [{**dict(r), "price_per_employee": float(r["price_per_employee"]) if r["price_per_employee"] is not None else None,
             "min_monthly": float(r["min_monthly"])} for r in rows]


@router.get("/status")
async def onboarding_status():
    return {"enabled": ai.enabled()}


@router.post("/turn", dependencies=[Depends(limit("onb-turn", 40, 600))])
async def turn(body: TurnIn):
    if not ai.enabled():
        return {"enabled": False}
    s = get_settings()
    # Só o texto da conversa; nenhum dado já preenchido (CPF, telefone...) vai para o modelo.
    recent = [f"{'Tavat' if h.get('bot') else 'Pessoa'}: {str(h.get('text', ''))[:300]}" for h in body.history[-8:]]
    prompt = (
        f"Fluxo: {'cadastro de empresa' if body.flow == 'emp' else 'cadastro de profissional'}\n"
        f"Conversa recente:\n" + "\n".join(recent) + "\n\n"
        f"Campo atual: {body.field}\nPergunta feita: {body.question}\n"
        f"<mensagem_da_pessoa>\n{body.value}\n</mensagem_da_pessoa>"
    )
    usage = ai.Usage("onboarding")
    try:
        msg = await ai.client().beta.messages.create(
            model=s.claude_model,
            max_tokens=1024,
            system=ai.system_blocks(SYSTEM),
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": s.onboarding_effort, "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=[ai.FALLBACK_BETA],
            fallbacks="default",
        )
    except Exception:   # noqa: BLE001 — qualquer falha cai no roteiro local
        log.exception("Claude indisponível no onboarding")
        await usage.save("error")
        return {"enabled": False}
    usage.add(msg)
    if msg.stop_reason in ("refusal", "max_tokens"):
        await usage.save("refusal" if msg.stop_reason == "refusal" else "empty", msg.stop_reason)
        return {"enabled": False}
    try:
        out = json.loads(ai.text_of(msg))
    except ValueError:
        await usage.save("empty", msg.stop_reason)
        return {"enabled": False}
    await usage.save("ok", msg.stop_reason)
    return {"enabled": True, "intent": out["intent"], "value": out["value"].strip(),
            "reply": [r for r in out["reply"] if r.strip()][:2]}


class SubmitIn(BaseModel):
    flow: Literal["emp", "pro"]
    data: dict


@router.post("/submit", status_code=201, dependencies=[Depends(limit("onb-submit", 6, 3600))])
async def submit(body: SubmitIn):
    s = get_settings()
    clean = signups.validate(body.flow, body.data)
    kind = "company" if body.flow == "emp" else "professional"
    async with system_tx() as conn:
        if await conn.fetchval("select 1 from identity.user_profiles where cpf = $1", clean["cpf"]):
            # Nunca redefinir a senha de uma conta existente a partir de um formulário público.
            raise HTTPException(status.HTTP_409_CONFLICT, {
                "code": "account_exists",
                "message": "Já existe uma conta com este CPF. Entre com sua senha"
                           + (" e complete o perfil de renda extra no app." if kind == "professional"
                              else ". Para cadastrar outra empresa, fale com o time da Tavat."),
            })
        await conn.execute("update platform.signups set status = 'cancelled' where cpf = $1 and status = 'pending'",
                           clean["cpf"])
        signup_id = await conn.fetchval(
            """insert into platform.signups (kind, cpf, full_name, email, phone, data)
               values ($1, $2, $3, $4, $5, $6) returning id""",
            kind, clean["cpf"], clean["full_name"], clean["email"], clean["phone"], clean["data"])
        code = f"{secrets.randbelow(1_000_000):06d}"
        await conn.execute(
            "insert into identity.activation_codes (signup_id, code_hash, expires_at) values ($1, $2, $3)",
            signup_id, hash_code(str(signup_id), code),
            datetime.now(timezone.utc) + timedelta(hours=s.activation_code_ttl_hours))
        sent_to = await notify.send_code_to(conn, code=code, purpose="activation", phone=clean["phone"],
                                            email=clean["email"], name=clean["full_name"])
    out = {"signup_id": str(signup_id), "kind": kind, "first_access_path": "/primeiro-acesso", "sent_to": sent_to}
    if s.dev:
        out["dev_code"] = code      # só em desenvolvimento; em produção vai por WhatsApp ou e-mail
    return out
