"""Worker assíncrono (arq + Redis).

Aqui entram os processamentos pesados do plano: publicação de escalas, preparação
de cache, notificações e, depois, o motor de escalas (OR-Tools).
Rodar: arq app.worker.WorkerSettings
"""

import json
import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

import asyncpg
import httpx
from arq import Retry
from arq.connections import RedisSettings
from arq.cron import cron

from . import durable
from .config import get_settings

from .observability import init_sentry

log = logging.getLogger("tavat.worker")
BRT = ZoneInfo("America/Sao_Paulo")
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


# Fila de mensagens (ADR-009): o envio rápido vem do Redis; o que ficar para trás o cron recupera pelo banco.
OUTBOX = durable.Queue(
    name="notification.outbox", table="notification.outbox", pending="status = 'pending'",
    dead_set="status = 'failed', secret = null",          # dead-letter: o código não fica guardado
    max_attempts=5, base_backoff_s=30, min_age_s=20, max_age=timedelta(hours=24))


async def _dispatch(n: dict, params: dict) -> str:
    """Manda pelo canal da mensagem. Devolve o id do provedor."""
    if n["channel"] == "whatsapp":
        return await _send_http(_send_whatsapp, n["to_address"], n["secret"] or "")
    if n["channel"] == "email":
        return await _send_http(_send_email, n["to_address"], n["template"], params, n["secret"])
    log.info("[envio simulado] %s para %s", n["template"], n["to_address"])
    return "simulated"


async def _deliver(conn, n: dict) -> str:
    """Envia uma mensagem já reservada (lease) e grava o resultado."""
    if durable.expired(OUTBOX, n, await conn.fetchval("select now()")):
        await durable.dead(conn, OUTBOX, n["id"], "expirada: não foi enviada em 24 h")
        return "expirada"
    params = n["params"] if isinstance(n["params"], dict) else json.loads(n["params"] or "{}")
    try:
        pid = await _dispatch(n, params)
    except Exception as exc:   # noqa: BLE001
        msg = f"{exc.__class__.__name__}: {str(exc)[:300]}"
        result = await durable.fail(conn, OUTBOX, n, msg)
        log.warning("envio %s falhou (%s): %s", n["id"], result, msg)
        return "falhou" if result == "dead" else "nova tentativa"
    await durable.done(conn, OUTBOX, n["id"], "status = 'sent', provider_message_id = $2, sent_at = now(), secret = null",
                       pid)
    return "enviada"


async def send_notification(ctx: dict, notification_id: str) -> str:
    """Caminho rápido: envia a mensagem que acabou de entrar na fila. Falha = próxima tentativa agendada no banco."""
    s = get_settings()
    conn = await asyncpg.connect(s.database_url, statement_cache_size=0)
    try:
        n = await durable.claim_one(conn, OUTBOX, notification_id)
        if n is None:
            st = await conn.fetchval("select status from notification.outbox where id = $1::uuid", notification_id)
            if st is None and ctx.get("job_try", 1) < 3:
                raise Retry(defer=3)              # a transação que gravou pode ainda não ter terminado
            return st or "não encontrada"         # já enviada, com outro worker ou agendada: a recuperação cuida
        return await _deliver(conn, n)
    finally:
        await conn.close()


async def recover_notifications(ctx: dict) -> dict:
    """Cron: envia o que ficou para trás (Redis fora, worker que caiu no meio, tentativas agendadas)."""
    s = get_settings()
    conn = await asyncpg.connect(s.database_url, statement_cache_size=0)
    out: dict[str, int] = {}
    try:
        for n in await durable.claim_due(conn, OUTBOX, limit=50):
            r = await _deliver(conn, n)
            out[r] = out.get(r, 0) + 1
    finally:
        await conn.close()
    return out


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
            """select s.tenant_id, s.grace_until from billing.subscriptions s
               join platform.tenants t on t.id = s.tenant_id and t.status = 'active'
               where s.status = 'past_due'""")
        for o in overdue:
            if not await once(o["tenant_id"], "invoice_overdue"):
                continue
            # A data vem da assinatura (grace_until), a mesma que o banco usa para bloquear.
            limit = (f"Se não for paga até {o['grace_until'].astimezone(BRT):%d/%m}, o acesso"
                     if o["grace_until"] else "Se não for paga, o acesso")
            sent["overdue"] += await notify_admins(
                conn, o["tenant_id"], template="invoice_overdue", roles=("tenant_admin", "finance"),
                subject="Há uma fatura da Tavat em atraso",
                body=(f"Uma fatura da assinatura está em atraso. {limit} às escalas fica bloqueado até o pagamento. "
                      "Veja a fatura e a segunda via na tela Assinatura."),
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


async def _db():
    conn = await asyncpg.connect(get_settings().database_url, statement_cache_size=0)
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")
    return conn


def _webpush(sub: dict, payload: str) -> int:
    """Envia um push (biblioteca síncrona: roda numa thread). Devolve o status HTTP do serviço de push."""
    from pywebpush import WebPushException, webpush
    s = get_settings()
    try:
        r = webpush(subscription_info=sub, data=payload, vapid_private_key=s.vapid_private_key,
                    vapid_claims={"sub": s.vapid_subject}, ttl=6 * 3600, timeout=15)
        return getattr(r, "status_code", 201)
    except WebPushException as exc:
        return exc.response.status_code if exc.response is not None else 0


async def send_push(ctx: dict, inbox_id: str) -> str:
    """Leva um aviso do sino para os aparelhos da pessoa, respeitando preferências e horário de silêncio.
    Inscrição que o serviço de push diz não existir mais (404/410) é apagada; outras falhas contam até 5."""
    import asyncio
    s = get_settings()
    conn = await _db()
    try:
        n = await conn.fetchrow(
            """select i.*, coalesce(p.push, true) as push_on, p.quiet_start, p.quiet_end,
                      (now() at time zone 'America/Sao_Paulo')::time as local_now
               from notification.inbox i left join notification.preferences p on p.user_id = i.user_id
               where i.id = $1::uuid""", inbox_id)
        if n is None:
            if ctx.get("job_try", 1) < 3:
                raise Retry(defer=3)
            return "não encontrado"
        if n["pushed_at"] or n["read_at"]:
            return "já enviado ou lido"
        if not n["push_on"]:
            return "push desligado"
        qs, qe, now = n["quiet_start"], n["quiet_end"], n["local_now"]
        if qs and qe and ((qs <= now < qe) if qs < qe else (now >= qs or now < qe)):
            return "horário de silêncio"
        subs = await conn.fetch("select * from notification.push_subscriptions where user_id = $1", n["user_id"])
        if not subs:
            return "sem aparelhos"
        payload = json.dumps({"id": str(n["id"]), "title": n["title"], "body": n["body"], "path": n["path"] or "/",
                              "tag": n["kind"]})
        sent = 0
        for sub in subs:
            if not (s.vapid_public_key and s.vapid_private_key):
                log.info("[push simulado] %s para %s: %s", n["kind"], n["user_id"], n["title"])
                sent += 1
                continue
            code = await asyncio.to_thread(_webpush, {"endpoint": sub["endpoint"],
                                                      "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}}, payload)
            if code in (200, 201, 202):
                sent += 1
                await conn.execute("update notification.push_subscriptions set failures = 0, last_used_at = now() "
                                   "where id = $1", sub["id"])
            elif code in (404, 410):
                await conn.execute("delete from notification.push_subscriptions where id = $1", sub["id"])
            else:
                await conn.execute(
                    """with u as (update notification.push_subscriptions set failures = failures + 1 where id = $1
                                  returning id, failures)
                       delete from notification.push_subscriptions where id in (select id from u where failures >= 5)""",
                    sub["id"])
        if sent:
            await conn.execute("update notification.inbox set pushed_at = now() where id = $1", n["id"])
        return f"{sent} aparelho(s)"
    finally:
        await conn.close()


async def engagement_reminders(ctx: dict) -> dict:
    """A cada 10 minutos: lembra o profissional 24 h e 2 h antes do trabalho confirmado (uma vez cada)."""
    from . import inbox
    conn = await _db()
    out = {"24h": 0, "2h": 0}
    try:
        rows = await conn.fetch(
            """select g.id, g.professional_id, g.tenant_id, o.title, o.city, o.start_time,
                      coalesce(c.trade_name, t.name) as company,
                      extract(epoch from ((o.work_date + o.start_time) at time zone 'America/Sao_Paulo') - now()) / 60
                        as minutes
               from engagements.engagements g
               join marketplace.opportunities o on o.id = g.opportunity_id
               join platform.tenants t on t.id = g.tenant_id
               left join lateral (select trade_name from organization.companies c where c.tenant_id = g.tenant_id
                                  order by created_at limit 1) c on true
               where g.status = 'confirmed'
                 and o.work_date between current_date - 1 and current_date + 2""")
        for r in rows:
            m = float(r["minutes"])
            for key, lo, hi, when in (("24h", 23 * 60, 24 * 60 + 15, "amanhã"), ("2h", 100, 135, "daqui a 2 horas")):
                if lo <= m <= hi and await inbox.once(f"rem{key}:{r['id']}", conn):
                    await inbox.add([r["professional_id"]], kind=f"engagement_reminder_{key}", conn=conn,
                                    tenant_id=r["tenant_id"], path="/",
                                    title=f"Trabalho {when}: {r['title']}",
                                    body=f"{r['company']} · começa às {r['start_time'].strftime('%H:%M')} em {r['city']}. "
                                         "Chegue com 10 minutos de folga para o check-in.",
                                    data={"engagement_id": str(r["id"])})
                    out[key] += 1
    finally:
        await conn.close()
    return out


async def marketplace_sweep(ctx: dict) -> dict:
    """A cada 5 minutos: falta automática (60 min sem chegada), fim das reservas na hora limite e acionamentos sem
    resposta. Cada mudança avisa quem precisa saber; acionamento sem resposta passa o posto para a próxima reserva."""
    from . import inbox
    from .db import system_tx
    from .routers.marketplace import _fill_after_cancel, _reoffer, _tell_company
    out: dict[str, int] = {}
    reopened = []
    async with system_tx() as conn:
        for r in await conn.fetch("select * from marketplace.sweep()"):
            out[r["kind"]] = out.get(r["kind"], 0) + 1
            title = await conn.fetchval("select title from marketplace.opportunities where id = $1", r["opportunity_id"])
            if r["kind"] == "no_show":
                await inbox.add([r["professional_id"]], kind="engagement_no_show", tenant_id=r["tenant_id"], path="/",
                                conn=conn, title=f"Falta registrada: {title}",
                                body="Não houve chegada até 60 minutos depois do início. Por 30 dias, você não recebe "
                                     "as ofertas exclusivas da primeira onda; as outras vagas continuam abertas para "
                                     "você. Se houve engano, fale com o suporte.",
                                data={"engagement_id": str(r["id"])})
                await _tell_company(conn, r["id"], "engagement_no_show", "{who} não chegou: {title}",
                                    "Sem chegada 60 minutos depois do início: registramos a falta.")
            elif r["kind"] == "reserve_expired":
                await inbox.add([r["professional_id"]], kind="reserve_expired", tenant_id=r["tenant_id"], path="/",
                                conn=conn, title=f"Reserva encerrada: {title}",
                                body="Ninguém precisou acionar a reserva. O valor da reserva é seu do mesmo jeito.",
                                data={"reserve_id": str(r["id"])})
            elif r["kind"] == "reserve_unanswered":
                if await _fill_after_cancel(conn, r["opportunity_id"]) == "reopened":
                    reopened.append(r["opportunity_id"])
    for opp in reopened:
        await _reoffer(opp)
    return out


async def opportunity_wave2(ctx: dict, opportunity_id: str) -> int:
    """Segunda onda do aceite imediato (2 minutos depois da publicação)."""
    from . import waves
    conn = await _db()
    try:
        return await waves.second(opportunity_id, conn)
    finally:
        await conn.close()


async def daily_cleanup(ctx: dict) -> dict:
    from .ai.conversations import purge
    conn = await _db()
    try:
        return {"inbox_pruned": await conn.fetchval("select notification.prune()"),
                "ai_conversations_purged": await purge(conn),   # 90 dias sem atividade
                "sent_once_pruned": int((await conn.execute(
                    "delete from notification.sent_once where created_at < now() - interval '30 days'")).split()[-1])}
    finally:
        await conn.close()


async def process_billing_webhook(ctx: dict, event_id: str) -> str:
    """Caminho rápido do webhook de cobrança (ADR-008): o endpoint gravou o evento e enfileirou."""
    from .routers.billing import run_event
    return await run_event(event_id)


async def reprocess_billing_webhooks(ctx: dict) -> dict:
    """Recuperação: eventos que o Redis não entregou, worker que caiu no meio e tentativas agendadas (ex.: evento que
    chegou antes da assinatura ser gravada)."""
    from .routers.billing import recover_events
    return await recover_events()


async def startup(ctx: dict) -> None:
    from . import db
    from .financial.adapters.gateways.registry import check_config
    check_config()                  # mesma regra da API: produção não roda com cobrança simulada
    await db.open_pool()             # o processamento de cobrança usa o mesmo acesso ao banco da API


async def shutdown(ctx: dict) -> None:
    from . import db
    await db.close_pool()


class WorkerSettings:
    on_startup = startup
    on_shutdown = shutdown
    functions = [ping, clickup_create_task, send_notification, recover_notifications, daily_billing_notices, daily_verification,
                 send_push, engagement_reminders, daily_cleanup, opportunity_wave2, process_billing_webhook,
                 reprocess_billing_webhooks, marketplace_sweep]
    cron_jobs = [cron(daily_billing_notices, hour={12}, minute={0}, run_at_startup=False),   # 12h UTC = 9h em Brasília
                 cron(reprocess_billing_webhooks, minute=set(range(60)), run_at_startup=True),
                 cron(recover_notifications, minute=set(range(60)), run_at_startup=True),
                 cron(daily_verification, hour={6}, minute={0}, run_at_startup=False),
                 cron(daily_cleanup, hour={6}, minute={30}, run_at_startup=False),
                 cron(engagement_reminders, minute=set(range(0, 60, 10)), run_at_startup=False),
                 cron(marketplace_sweep, minute=set(range(0, 60, 5)), run_at_startup=True)]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 10
    max_tries = 5
