"""Central de notificações: escolhe o canal, grava na fila (notification.outbox) e o worker envia.

Canais: WhatsApp (Meta Cloud API) e e-mail (Resend). Sem as chaves configuradas, o envio é
"simulado": fica registrado e aparece no log do worker, e nada sai de verdade.
O código vai em `secret` e é apagado do banco logo depois do envio.
"""

import html as html_lib
import re
from uuid import UUID

from .config import get_settings
from .queue import enqueue

PURPOSE_TEXT = {
    "activation": ("Seu código de primeiro acesso à Tavat", "Use este código para criar sua senha"),
    "invite": ("Você foi convidado para a Tavat", "Use este código para criar sua senha e entrar"),
    "reset": ("Código para redefinir sua senha na Tavat", "Use este código para criar uma senha nova. Vale por 1 hora"),
}


def phone_e164(raw: str | None) -> str | None:
    """Celular brasileiro em dígitos, com 55 na frente (o formato que a Meta espera, sem +)."""
    d = re.sub(r"\D", "", raw or "")
    if len(d) in (10, 11):
        d = "55" + d
    return d if len(d) in (12, 13) and d.startswith("55") else None


def mask(address: str) -> str:
    if "@" in address:
        user, dom = address.split("@", 1)
        return f"{user[:2]}***@{dom}"
    return f"(**) *****-{address[-4:]}" if len(address) >= 4 else "***"


def channels_for(phone: str | None, email: str | None) -> list[tuple[str, str]]:
    """Canal preferido para códigos: WhatsApp; se não houver celular, e-mail. Sem provedor configurado, simulado."""
    s = get_settings()
    out: list[tuple[str, str]] = []
    if (p := phone_e164(phone)):
        out.append(("whatsapp" if s.whatsapp_token and s.whatsapp_phone_number_id else "simulated", p))
    elif email:
        out.append(("email" if s.resend_api_key else "simulated", email.strip()))
    return out


async def queue_message(conn, *, channel: str, to: str, template: str, params: dict, secret: str | None = None,
                        user_id: UUID | str | None = None, tenant_id: UUID | str | None = None) -> UUID:
    nid = await conn.fetchval(
        """insert into notification.outbox (tenant_id, user_id, channel, to_address, template, params, secret)
           values ($1::uuid, $2::uuid, $3, $4, $5, $6, $7) returning id""",
        str(tenant_id) if tenant_id else None, str(user_id) if user_id else None, channel, to, template, params, secret)
    # A transação ainda não terminou: o worker espera 2 s e, se não achar a linha, tenta de novo.
    await enqueue("send_notification", str(nid), defer_s=2)
    return nid


async def send_code_to(conn, *, code: str, purpose: str, phone: str | None, email: str | None, name: str | None,
                       user_id=None, tenant_id=None) -> str | None:
    """Manda o código pelo melhor canal. Devolve o destino mascarado (ou None se não há contato)."""
    chans = channels_for(phone, email)
    for channel, to in chans:
        await queue_message(conn, channel=channel, to=to, template=f"code_{purpose}",
                            params={"name": (name or "").split(" ")[0], "purpose": purpose}, secret=code,
                            user_id=user_id, tenant_id=tenant_id)
    return mask(chans[0][1]) if chans else None


async def send_code(conn, user_id: UUID | str, code: str, purpose: str) -> str | None:
    """Código para uma conta que já existe (convite da equipe, esqueci a senha)."""
    p = await conn.fetchrow("select full_name, phone, email from identity.user_profiles where user_id = $1::uuid",
                            str(user_id))
    if p is None:
        return None
    return await send_code_to(conn, code=code, purpose=purpose, phone=p["phone"], email=p["email"],
                              name=p["full_name"], user_id=user_id)


async def _wants_email(conn, user_id, mandatory: bool) -> bool:
    if mandatory:
        return True
    return await conn.fetchval(
        "select coalesce((select email from notification.preferences where user_id = $1::uuid), true)", str(user_id))


async def notify_admins(conn, tenant_id, *, template: str, subject: str, body: str, cta: str, path: str,
                        roles=("tenant_admin",), mandatory: bool = True) -> int:
    """Aviso aos administradores da empresa: no sino e no push de todos, e por e-mail para quem tem e-mail
    (sem Resend configurado, o e-mail fica simulado). Devolve quantos e-mails saíram."""
    from . import inbox
    s = get_settings()
    rows = await conn.fetch(
        """select p.user_id, p.full_name, p.email from identity.memberships m
           join identity.user_profiles p on p.user_id = m.user_id
           where m.tenant_id = $1 and m.active and m.role = any($2::text[])""",
        tenant_id, list(roles))
    await inbox.add([r["user_id"] for r in rows], kind=template, title=subject, body=body, path=path,
                    tenant_id=tenant_id, conn=conn)
    sent = 0
    for r in rows:
        if not r["email"] or not await _wants_email(conn, r["user_id"], mandatory):
            continue
        await queue_message(conn, channel="email" if s.resend_api_key else "simulated", to=r["email"], template=template,
                            params={"name": (r["full_name"] or "").split(" ")[0], "subject": subject, "body": body,
                                    "cta": cta, "link": f"{s.app_url}{path}"},
                            user_id=r["user_id"], tenant_id=tenant_id)
        sent += 1
    return sent


async def notify_user(conn, user_id, *, template: str, subject: str, body: str, cta: str, path: str,
                      tenant_id=None, mandatory: bool = True) -> bool:
    """Aviso para uma pessoa: no sino e no push, e por e-mail se houver e-mail cadastrado."""
    from . import inbox
    s = get_settings()
    await inbox.add([user_id], kind=template, title=subject, body=body, path=path, tenant_id=tenant_id, conn=conn)
    p = await conn.fetchrow("select full_name, email from identity.user_profiles where user_id = $1::uuid", str(user_id))
    if not p or not p["email"] or not await _wants_email(conn, user_id, mandatory):
        return False
    await queue_message(conn, channel="email" if s.resend_api_key else "simulated", to=p["email"], template=template,
                        params={"name": (p["full_name"] or "").split(" ")[0], "subject": subject, "body": body,
                                "cta": cta, "link": f"{s.app_url}{path}"},
                        user_id=user_id, tenant_id=tenant_id)
    return True


def render_email(template: str, params: dict, secret: str | None) -> tuple[str, str, str]:
    """(assunto, texto, html) de um e-mail: códigos (code_*) ou avisos (assunto, texto e um botão)."""
    s = get_settings()
    if not template.startswith("code_"):
        hello = f"Olá, {params['name']}!" if params.get("name") else "Olá!"
        esc = html_lib.escape
        text = f"{hello}\n\n{params.get('body', '')}\n\n{params.get('cta', 'Abrir')}: {params.get('link', s.app_url)}\n\nTavat"
        html = (f"<p>{esc(hello)}</p><p>{esc(params.get('body', ''))}</p>"
                f"<p><a href=\"{esc(params.get('link', s.app_url))}\" style=\"background:#1f5f4a;color:#fff;padding:10px 16px;"
                f"border-radius:8px;text-decoration:none\">{esc(params.get('cta', 'Abrir'))}</a></p><p>Tavat</p>")
        return params.get("subject", "Aviso da Tavat"), text, html
    purpose = params.get("purpose", "activation")
    subject, line = PURPOSE_TEXT.get(purpose, PURPOSE_TEXT["activation"])
    hello = f"Olá, {params['name']}!" if params.get("name") else "Olá!"
    link = f"{s.app_url}/{'esqueci-senha' if purpose == 'reset' else 'primeiro-acesso'}"
    text = (f"{hello}\n\n{line}: {secret}\n\nAbra {link} e informe seu CPF e o código.\n\n"
            "Se você não pediu, ignore esta mensagem.\n\nTavat")
    html = (f"<p>{hello}</p><p>{line}:</p>"
            f"<p style=\"font-size:28px;font-weight:700;letter-spacing:4px\">{secret}</p>"
            f"<p>Abra <a href=\"{link}\">{link}</a> e informe seu CPF e o código.</p>"
            "<p style=\"color:#666\">Se você não pediu, ignore esta mensagem.</p><p>Tavat</p>")
    return subject, text, html
