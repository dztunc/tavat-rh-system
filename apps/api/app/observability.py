"""Alertas de erro no Sentry. Sem SENTRY_DSN, não faz nada.

Nada de dados pessoais: send_default_pii fica desligado e o corpo das requisições não vai.
"""

from .config import get_settings


def init_sentry(component: str) -> bool:
    s = get_settings()
    if not s.sentry_dsn:
        return False
    import sentry_sdk
    sentry_sdk.init(dsn=s.sentry_dsn, environment=s.app_env, send_default_pii=False, max_request_body_size="never",
                    traces_sample_rate=0.05, server_name=component)
    return True
