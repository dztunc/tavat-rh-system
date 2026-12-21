from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from redis.asyncio import Redis

from . import db
from .financial.adapters.gateways import registry as gateways
from .financial.errors import GatewayError
from .observability import init_sentry
from .config import get_settings
from .routers import (admin, admin_assistant, assistant, attendance, auth, billing, gap_menu, help, legal, marketplace, members,
                      notifications, onboarding, planner, project, reports, scheduling, tenants, verification)


@asynccontextmanager
async def lifespan(_: FastAPI):
    gateways.check_config()          # em produção, não sobe com cobrança simulada ou mal configurada
    await db.open_pool()
    yield
    await db.close_pool()


API_DESCRIPTION = """
API da Tavat: escalas de trabalho, colaboradores, planejamento 5x2 e o marketplace Tavat Profissionais.

**Autenticação.** Faça login em `POST /auth/login` com CPF e senha e envie o `access_token`
no cabeçalho `Authorization: Bearer <token>`. Tudo o que a API devolve já vem filtrado pela
empresa e pelo papel de quem está logado (RLS no banco).

**Referências.** Esta página usa o Scalar; o Swagger continua em `/api/docs` e o esquema em
`/api/openapi.json`.
"""

TAGS = [
    {"name": "auth", "description": "Login por CPF e senha, sessão e troca de espaço."},
    {"name": "tenants", "description": "Empresas, unidades, áreas, equipes e colaboradores."},
    {"name": "escalas", "description": "Regras, geração de escalas pelo motor (OR-Tools), versões e publicação."},
    {"name": "planner", "description": "Simulações de planejamento 5x2: quanto a equipe precisa, com o marketplace só para imprevistos e picos."},
    {"name": "marketplace", "description": "Vagas, ofertas, aceite e perfil dos profissionais Tavat."},
    {"name": "onboarding", "description": "Cadastro público de empresas e de profissionais."},
    {"name": "assistant", "description": "Assistentes com IA (Claude): o da empresa (escalas, ponto, marketplace, faturas e conta) e as conversas guardadas por 90 dias."},
    {"name": "docs", "description": "Central de documentação: IA que responde sobre a documentação, pedidos e avaliação das páginas."},
    {"name": "admin", "description": "Backoffice da equipe Tavat: empresas, planos, assinaturas e assistente."},
    {"name": "legal", "description": "Termos de uso e política de privacidade com versão, e registro do aceite."},
    {"name": "members", "description": "Usuários e papéis de cada empresa: convidar, mudar papel e alcance, desativar."},
    {"name": "billing", "description": "Assinatura da empresa: faturas, meio de pagamento (Asaas) e webhook."},
    {"name": "infra", "description": "Saúde dos serviços."},
]

init_sentry("api")

app = FastAPI(
    title="Tavat API",
    version="0.1.0",
    description=API_DESCRIPTION,
    openapi_tags=TAGS,
    lifespan=lifespan,
    root_path="/api",
)


@app.exception_handler(GatewayError)
async def gateway_error(_: Request, exc: GatewayError) -> JSONResponse:
    """Erro de gateway que chegou à rota: recusa = 502, sem resposta conclusiva = 503 (o cliente tenta depois)."""
    return JSONResponse({"detail": exc.detail}, status_code=exc.http_status)

SCALAR_HTML = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tavat API · Referência</title>
</head>
<body>
<script id="api-reference" data-url="/api/openapi.json"></script>
<script>
document.getElementById('api-reference').dataset.configuration = JSON.stringify({
  theme: 'default',
  layout: 'modern',
  hideDownloadButton: false,
  showDeveloperTools: 'never',
  defaultHttpClient: { targetKey: 'js', clientKey: 'fetch' },
  authentication: { preferredSecurityScheme: 'HTTPBearer' },
  metaData: { title: 'Tavat API' }
});
</script>
<script src="https://cdn.jsdelivr.net/npm/@scalar/api-reference@1"></script>
</body>
</html>"""


@app.get("/reference", include_in_schema=False, response_class=HTMLResponse)
async def scalar_reference() -> str:
    """Referência da API no Scalar (o Swagger segue em /docs)."""
    return SCALAR_HTML

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(tenants.router)
app.include_router(scheduling.router)
app.include_router(gap_menu.router)
app.include_router(marketplace.router)
app.include_router(onboarding.router)
app.include_router(assistant.router)
app.include_router(admin.router)
app.include_router(admin_assistant.router)
app.include_router(planner.router)
app.include_router(legal.router)
app.include_router(members.router)
app.include_router(billing.router)
if get_settings().dev:
    app.include_router(billing.dev_router)       # simulação de pagamento: nem existe fora do desenvolvimento
app.include_router(help.router)
app.include_router(help.admin_router)
app.include_router(verification.router)
app.include_router(notifications.router)
app.include_router(project.router)
app.include_router(attendance.router)
app.include_router(reports.router)


@app.get("/health", tags=["infra"])
async def health() -> dict:
    checks = {}
    try:
        await db.pool().fetchval("select 1")
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"erro: {exc.__class__.__name__}"
    try:
        redis = Redis.from_url(get_settings().redis_url)
        await redis.ping()
        await redis.aclose()
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["redis"] = f"erro: {exc.__class__.__name__}"
    return {"status": "ok" if all(v == "ok" for v in checks.values()) else "degraded", **checks}
