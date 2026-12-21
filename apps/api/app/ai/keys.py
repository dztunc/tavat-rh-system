"""Chaves do Claude (Anthropic): de qual conta sai cada pergunta.

Ordem de escolha:
1. a chave da empresa, posta pelo admin dela em Configurações → IA (só o assistente da empresa usa);
2. a chave da plataforma, posta pela equipe Tavat no backoffice (Uso da IA);
3. ANTHROPIC_API_KEY do .env da API, a última alternativa.

As chaves ficam cifradas no banco (Fernet, com o segredo AI_KEYS_SECRET da API). O banco guarda o texto cifrado e os
4 últimos caracteres; a chave inteira nunca volta para a tela nem vai para log. Antes de gravar, a chave é testada
na Anthropic (consulta ao modelo, sem custo).
"""

import base64
import hashlib
import logging
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

import anthropic
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status

from ..config import get_settings
from ..db import system_tx

log = logging.getLogger("tavat.ai")

Source = Literal["empresa", "plataforma", "env"]
# Só no ambiente local, sem AI_KEYS_SECRET: dá para usar a tela sem configurar nada. Nunca fora do desenvolvimento.
_DEV_SECRET = "tavat-local-chaves-da-ia"


@dataclass(frozen=True)
class Key:
    value: str
    source: Source

    @property
    def own(self) -> bool:
        """Chave da própria empresa: o custo é dela."""
        return self.source == "empresa"


def _fernet() -> Fernet:
    s = get_settings()
    secret = s.ai_keys_secret or (_DEV_SECRET if s.dev else "")
    if not secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "A API está sem o segredo para guardar chaves (AI_KEYS_SECRET).")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def _decrypt(ciphertext: str) -> str | None:
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except (InvalidToken, HTTPException):
        # O segredo mudou ou sumiu: a chave guardada não serve mais e precisa ser posta de novo.
        log.warning("Chave do Claude guardada não pôde ser lida (AI_KEYS_SECRET mudou?)")
        return None


async def _row(conn, tenant_id: UUID | None):
    return await conn.fetchrow(
        "select id, ciphertext, last4, updated_at from platform.ai_keys where tenant_id is not distinct from $1",
        tenant_id)


async def resolve(tenant_id: UUID | None = None) -> Key | None:
    """A chave a usar numa pergunta. Com `tenant_id`, a da empresa vem primeiro."""
    async with system_tx() as conn:
        if tenant_id is not None:
            row = await _row(conn, tenant_id)
            if row and (value := _decrypt(row["ciphertext"])):
                return Key(value, "empresa")
        row = await _row(conn, None)
    if row and (value := _decrypt(row["ciphertext"])):
        return Key(value, "plataforma")
    if env := get_settings().anthropic_api_key:
        return Key(env, "env")
    return None


async def enabled(tenant_id: UUID | None = None) -> bool:
    return await resolve(tenant_id) is not None


async def require(tenant_id: UUID | None = None) -> Key:
    key = await resolve(tenant_id)
    if key is None:
        hint = ("o admin da empresa pode colocar a chave do Claude em Configurações → IA"
                if tenant_id is not None else "coloque a chave do Claude no backoffice, em Uso da IA")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"Assistente indisponível: {hint}.")
    return key


async def describe(tenant_id: UUID | None) -> dict:
    """O que a tela mostra: se há chave neste nível, o final dela e qual chave está valendo agora."""
    async with system_tx() as conn:
        row = await _row(conn, tenant_id)
    in_use = await resolve(tenant_id)
    return {
        "configured": row is not None,
        "last4": row["last4"] if row else None,
        "updated_at": row["updated_at"] if row else None,
        "readable": bool(row and _decrypt(row["ciphertext"])),
        "in_use": in_use.source if in_use else None,
    }


def _normalize(value: str) -> str:
    value = value.strip()
    if not value.startswith("sk-ant-") or not 20 <= len(value) <= 300 or any(c.isspace() for c in value):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Isso não parece uma chave da Anthropic (começa com sk-ant-).")
    return value


async def check(value: str) -> None:
    """Testa a chave na Anthropic antes de gravar: consulta o modelo em uso, o que não gera custo."""
    model = get_settings().claude_model
    try:
        await anthropic.AsyncAnthropic(api_key=value, timeout=15.0, max_retries=0).models.retrieve(model)
    except anthropic.AuthenticationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A Anthropic recusou a chave. Confira se ela está ativa.") from exc
    except (anthropic.PermissionDeniedError, anthropic.NotFoundError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"A chave não tem acesso ao modelo {model}.") from exc
    except anthropic.APIError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY,
                            "Não deu para testar a chave na Anthropic agora. Tente de novo em instantes.") from exc


async def _audit(conn, tenant_id: UUID | None, user_id: str, action: str, key_id: UUID) -> None:
    """Quem pôs ou tirou a chave (nunca a chave). A auditoria é por empresa; a da plataforma vai para o log."""
    if tenant_id is None:
        log.info("Chave do Claude da plataforma: %s por %s", action, user_id)
        return
    await conn.execute(
        """insert into audit.events (tenant_id, actor_id, action, entity, entity_id)
           values ($1, $2::uuid, $3, 'platform.ai_keys', $4)""", tenant_id, user_id, action, key_id)


async def save(tenant_id: UUID | None, value: str, user_id: str) -> dict:
    value = _normalize(value)
    ciphertext = _fernet().encrypt(value.encode()).decode()
    await check(value)
    async with system_tx() as conn:
        await conn.execute("delete from platform.ai_keys where tenant_id is not distinct from $1", tenant_id)
        key_id = await conn.fetchval(
            """insert into platform.ai_keys (tenant_id, ciphertext, last4, updated_by)
               values ($1, $2, $3, $4::uuid) returning id""", tenant_id, ciphertext, value[-4:], user_id)
        await _audit(conn, tenant_id, user_id, "AI_KEY_SET", key_id)
    return await describe(tenant_id)


async def remove(tenant_id: UUID | None, user_id: str) -> dict:
    async with system_tx() as conn:
        key_id = await conn.fetchval(
            "delete from platform.ai_keys where tenant_id is not distinct from $1 returning id", tenant_id)
        if key_id:
            await _audit(conn, tenant_id, user_id, "AI_KEY_REMOVED", key_id)
    return await describe(tenant_id)
