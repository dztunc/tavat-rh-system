"""Worker assíncrono (arq + Redis).

Aqui entram os processamentos pesados do plano: publicação de escalas, preparação
de cache, notificações e, depois, o motor de escalas (OR-Tools).
Rodar: arq app.worker.WorkerSettings
"""

import json
import logging

import asyncpg
import httpx
from arq import Retry
from arq.connections import RedisSettings
from arq.cron import cron

from .config import get_settings

from .observability import init_sentry

log = logging.getLogger("tavat.worker")
init_sentry("worker")
CLICKUP_API = "https://api.clickup.com/api/v2"
KIND = {"tenant_admin": "administrador da empresa", "hr": "RH", "manager": "gerente", "employee": "colaborador",
        "profissional": "profissional Tavat", "equipe_tavat": "equipe Tavat", "usuario": "usuário"}


async def ping(ctx: dict) -> str:
    return "pong"


async def clickup_create_task(ctx: dict, request_id: str) -> str:
    """Cria no ClickUp a tarefa de um pedido registrado pela IA da documentação.

    Sem dados pessoais: vai o pedido, a pergunta, a página, a empresa e o papel de quem pediu.
    Tenta até 5 vezes (1, 2, 4, 8 min); depois marca como falha e o backoffice pode tentar de novo.
    """
    s = get_settings()
    conn = await asyncpg.connect(s.database_url, statement_cache_size=0)
    try:
        r = await conn.fetchrow(
            """select r.*, t.name as tenant_name from platform.product_requests r
               left join platform.tenants t on t.id = r.tenant_id where r.id = $1::uuid""", request_id)
        if r is None or r["clickup_status"] == "created":
            return "nada a fazer"
        if not (s.clickup_api_token and s.clickup_list_id):
            await conn.execute("update platform.product_requests set clickup_status = 'disabled' where id = $1", r["id"])
            return "ClickUp não configurado"
        lines = [r["description"], ""]
        if r["question"]:
            lines += [f"Pergunta original: {r['question']}", ""]
        lines += [f"Quem pediu: {KIND.get(r['requester_kind'], r['requester_kind'])}"
                  + (f" · {r['tenant_name']}" if r["tenant_name"] else ""),
                  f"Página: {r['page'] or '-'}",
                  f"Origem: {'IA da documentação' if r['source'] == 'docs_ai' else 'formulário da documentação'}",
                  f"Pedido no backoffice: {r['id']}"]
        try:
            async with httpx.AsyncClient(timeout=20) as http:
                resp = await http.post(f"{CLICKUP_API}/list/{s.clickup_list_id}/task",
                                       headers={"Authorization": s.clickup_api_token},
                                       json={"name": r["title"], "description": "\n".join(lines),
                                             "tags": ["tavat-docs"]})
            resp.raise_for_status()
            task = resp.json()
        except Exception as exc:   # noqa: BLE001
            tries = ctx.get("job_try", 1)
            msg = f"{exc.__class__.__name__}: {str(exc)[:200]}"
            if tries < 5:
                await conn.execute("update platform.product_requests set clickup_error = $2 where id = $1", r["id"], msg)
                raise Retry(defer=60 * 2 ** (tries - 1)) from exc
            await conn.execute("update platform.product_requests set clickup_status = 'failed', clickup_error = $2 "
                               "where id = $1", r["id"], msg)
            log.warning("ClickUp falhou para o pedido %s: %s", request_id, msg)
            return "falhou"
        await conn.execute("""update platform.product_requests set clickup_status = 'created', clickup_task_id = $2,
                              clickup_url = $3, clickup_error = null where id = $1""",
                           r["id"], str(task.get("id")), task.get("url"))
        return "criada"
    finally:
        await conn.close()


async def _send_whatsapp(http: httpx.AsyncClient, to: str, code: str) -> str:
    """Modelo de autenticação da Meta: o código vai no corpo e no botão "copiar código"."""
    s = get_settings()
    components = [{"type": "body", "parameters": [{"type": "text", "text": code}]}]
    if s.whatsapp_code_button:
        components.append({"type": "button", "sub_type": "url", "index": "0",
                           "parameters": [{"type": "text", "text": code}]})
    r = await http.post(
        f"https://graph.facebook.com/{s.whatsapp_api_version}/{s.whatsapp_phone_number_id}/messages",
        headers={"Authorization": f"Bearer {s.whatsapp_token}"},
        json={"messaging_product": "whatsapp", "to": to, "type": "template",
              "template": {"name": s.whatsapp_template_code, "language": {"code": s.whatsapp_template_lang},
                           "components": components}})
    if r.status_code >= 400:
        raise RuntimeError(f"Meta {r.status_code}: {r.text[:300]}")
    return (r.json().get("messages") or [{}])[0].get("id", "")


async def _send_email(http: httpx.AsyncClient, to: str, template: str, params: dict, secret: str | None) -> str:
    from .notify import render_email
    s = get_settings()
    subject, text, html = render_email(template, params, secret)
    r = await http.post("https://api.resend.com/emails", headers={"Authorization": f"Bearer {s.resend_api_key}"},
                        json={"from": s.email_from, "to": [to], "subject": subject, "text": text, "html": html})
    if r.status_code >= 400:
        raise RuntimeError(f"Resend {r.status_code}: {r.text[:300]}")
    return r.json().get("id", "")


async def send_notification(ctx: dict, notification_id: str) -> str:
    """Envia uma mensagem da fila. Tenta até 5 vezes; o código é apagado do banco depois do envio ou da falha final."""
    s = get_settings()
    conn = await asyncpg.connect(s.database_url, statement_cache_size=0)
    tries = ctx.get("job_try", 1)
    try:
        n = await conn.fetchrow("select * from notification.outbox where id = $1::uuid", notification_id)
        if n is None:
            if tries < 3:            # a transação que gravou pode ainda não ter terminado
                raise Retry(defer=3)
            return "não encontrada"
        if n["status"] != "pending":
            return n["status"]
        params = n["params"] if isinstance(n["params"], dict) else json.loads(n["params"] or "{}")
        try:
            if n["channel"] == "whatsapp":
                pid = await _send_http(_send_whatsapp, n["to_address"], n["secret"] or "")
            elif n["channel"] == "email":
                pid = await _send_http(_send_email, n["to_address"], n["template"], params, n["secret"])
            else:
                log.info("[envio simulado] %s para %s: %s", n["template"], n["to_address"], n["secret"])
                pid = "simulated"
        except Exception as exc:   # noqa: BLE001
            msg = f"{exc.__class__.__name__}: {str(exc)[:300]}"
            if tries < 5:
                await conn.execute("update notification.outbox set attempts = $2, error = $3 where id = $1",
                                   n["id"], tries, msg)
                raise Retry(defer=30 * 2 ** (tries - 1)) from exc
            await conn.execute("""update notification.outbox set status = 'failed', attempts = $2, error = $3,
                                    secret = null where id = $1""", n["id"], tries, msg)
            log.warning("envio %s falhou: %s", n["id"], msg)
            return "falhou"
        await conn.execute("""update notification.outbox set status = 'sent', attempts = $2, provider_message_id = $3,
                                sent_at = now(), secret = null, error = null where id = $1""", n["id"], tries, pid)
        return "enviada"
    finally:
        await conn.close()


async def _send_http(fn, *args) -> str:
    async with httpx.AsyncClient(timeout=20) as http:
        return await fn(http, *args)


async def daily_billing_notices(ctx: dict) -> dict:
    """Todo dia às 9h: avisa os admins da empresa quando a demonstração acaba em 3 ou 1 dia e quando há fatura vencida.

    Um aviso por empresa e tipo a cada 20 horas (se o worker reiniciar, não repete)."""
    from .notify import notify_admins
    s = get_settings()
    conn = await asyncpg.connect(s.database_url, statement_cache_size=0)
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")
    sent = {"demo": 0, "overdue": 0}
    try:
        async def once(tenant_id, template) -> bool:
            return not await conn.fetchval(
                """select 1 from notification.outbox where tenant_id = $1 and template = $2
                   and created_at > now() - interval '20 hours' limit 1""", tenant_id, template)

        demos = await conn.fetch(
            """select s.tenant_id, ceil(extract(epoch from (s.ends_at - now())) / 86400)::int as days
               from billing.subscriptions s join billing.plans p on p.id = s.plan_id
               join platform.tenants t on t.id = s.tenant_id and t.status = 'active'
               where p.kind in ('trial', 'poc') and s.status in ('trial', 'active') and s.ends_at > now()
                 and s.ends_at < now() + interval '3 days 1 hour'""")
        for d in demos:
            if d["days"] not in (1, 3) or not await once(d["tenant_id"], f"demo_ending_{d['days']}"):
                continue
            when = "amanhã" if d["days"] == 1 else "em 3 dias"
            sent["demo"] += await notify_admins(
                conn, d["tenant_id"], template=f"demo_ending_{d['days']}",
                subject=f"Sua demonstração da Tavat termina {when}",
                body=(f"A demonstração da sua empresa na Tavat termina {when}. Para continuar montando escalas sem "
                      "interrupção, escolha um plano na tela Assinatura."),
                cta="Escolher um plano", path="/assinatura")
        overdue = await conn.fetch(
            """select s.tenant_id, s.past_due_since from billing.subscriptions s
               join platform.tenants t on t.id = s.tenant_id and t.status = 'active'
               where s.status = 'past_due'""")
        for o in overdue:
            if not await once(o["tenant_id"], "invoice_overdue"):
                continue
            sent["overdue"] += await notify_admins(
                conn, o["tenant_id"], template="invoice_overdue", roles=("tenant_admin", "finance"),
                subject="Há uma fatura da Tavat em atraso",
                body=(f"Uma fatura da assinatura está em atraso. Depois de {s.billing_grace_days} dias, o acesso às "
                      "escalas fica bloqueado até o pagamento. Veja a fatura e a segunda via na tela Assinatura."),
                cta="Ver faturas", path="/assinatura")
    finally:
        await conn.close()
    log.info("avisos de cobrança: %s", sent)
    return sent


async def daily_verification(ctx: dict) -> dict:
    """Todo dia: vence documentos com validade passada (o caso volta para "documento vencido" e a empresa ou o
    profissional é avisado) e apaga do Storage as imagens fora do prazo de retenção. O resultado da análise fica."""
    from . import kyc
    from .notify import notify_admins, notify_user
    s = get_settings()
    conn = await asyncpg.connect(s.database_url, statement_cache_size=0)
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")
    out = {"expired_docs": 0, "expired_cases": 0, "purged": 0}
    try:
        async with conn.transaction():
            out["expired_docs"] = len(await conn.fetch(
                """update verification.documents set status = 'expired'
                   where status = 'approved' and expires_at < current_date returning id"""))
            cases = await conn.fetch(
                """update verification.cases c set status = 'expired', updated_at = now(),
                     decision_note = 'Documento obrigatório venceu'
                   where c.status = 'verified' and exists (
                     select 1 from verification.documents d join verification.document_types t on t.id = d.type_id
                     where d.case_id = c.id and d.status = 'expired' and t.required)
                   returning c.subject, c.tenant_id, c.user_id""")
            out["expired_cases"] = len(cases)
            for c in cases:
                kw = dict(template="verification_expired", subject="Documento vencido na verificação",
                          body="Um documento da sua verificação na Tavat venceu. Envie a versão atual para continuar "
                               "usando o marketplace.", cta="Atualizar documento", path="/verificacao")
                if c["subject"] == "company":
                    await notify_admins(conn, c["tenant_id"], **kw)
                else:
                    await notify_user(conn, c["user_id"], **kw)
        # Retenção: casos decididos há mais de N dias e versões trocadas há mais de 30 dias.
        rows = await conn.fetch(
            """select d.id, d.storage_path from verification.documents d join verification.cases c on c.id = d.case_id
               where d.storage_path is not null and (
                 (c.status in ('verified', 'rejected', 'suspended', 'expired')
                  and c.decided_at < now() - make_interval(days => $1) and d.decided_at is not null)
                 or (d.status = 'replaced' and d.uploaded_at < now() - interval '30 days'))
               limit 500""", s.verification_retention_days)
        if rows:
            await kyc.delete_files([r["storage_path"] for r in rows])
            await conn.execute(
                "update verification.documents set storage_path = null, purged_at = now() where id = any($1::uuid[])",
                [r["id"] for r in rows])
            out["purged"] = len(rows)
    finally:
        await conn.close()
    log.info("verificação diária: %s", out)
    return out


class WorkerSettings:
    functions = [ping, clickup_create_task, send_notification, daily_billing_notices, daily_verification]
    cron_jobs = [cron(daily_billing_notices, hour={12}, minute={0}, run_at_startup=False),   # 12h UTC = 9h em Brasília
                 cron(daily_verification, hour={6}, minute={0}, run_at_startup=False)]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 10
    max_tries = 5
