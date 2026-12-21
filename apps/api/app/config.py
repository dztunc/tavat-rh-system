from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
    supabase_url: str = "http://127.0.0.1:54321"
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    # Só para projetos que ainda assinam o JWT com segredo compartilhado (HS256).
    # Projetos com chaves assimétricas são validados pelo JWKS do Supabase.
    supabase_jwt_secret: str = ""
    redis_url: str = "redis://127.0.0.1:6379/0"

    # Domínio do e-mail técnico usado no Supabase Auth para login por CPF.
    login_email_domain: str = "login.tavat.com.br"
    cors_origins: str = "http://app.localhost:8090,http://localhost:3000"
    activation_code_ttl_hours: int = 72
    activation_max_attempts: int = 5

    # development | staging | production. O padrão é o mais restritivo: recursos de teste (código de ativação na
    # resposta, simulação de cobrança) só ligam com APP_ENV=development declarado.
    app_env: str = "production"
    rate_limit: bool = True
    # Cabeçalho com o IP real do usuário, posto pelo proxy da frente (ex.: cf-connecting-ip atrás da Cloudflare).
    # Só ligue quando a origem aceitar tráfego apenas desse proxy; senão o cabeçalho pode ser forjado.
    client_ip_header: str = ""

    # Claude (atendimento da landing e assistente de escalas). Sem chave, a landing usa o roteiro local.
    # A chave também pode ser posta pela tela (backoffice e cada empresa), cifrada com AI_KEYS_SECRET; o .env é a
    # última alternativa (app/ai/keys.py). Fora do desenvolvimento, AI_KEYS_SECRET é obrigatório para guardar chaves.
    anthropic_api_key: str = ""
    ai_keys_secret: str = ""
    claude_model: str = "claude-opus-5-5"
    onboarding_effort: str = "low"
    assistant_effort: str = "medium"
    # Limites do assistente da empresa (fase 6). O plano pode trocar pelas chaves ia_perguntas_dia e
    # ia_perguntas_mes em billing.plans.features; 0 = sem limite. Respostas com erro não contam.
    assistant_daily_limit: int = 60        # perguntas por pessoa por dia
    assistant_monthly_limit: int = 3000    # perguntas por empresa por mês
    # Preço de referência do modelo, em dólares por milhão de tokens, para o custo estimado no backoffice.
    # Confira a tabela da Anthropic ao trocar de modelo: https://www.anthropic.com/pricing
    ai_price_input_usd: float = 4.0
    ai_price_output_usd: float = 20.0
    ai_price_cache_read_usd: float = 0.20
    ai_price_cache_write_usd: float = 5.0

    # Central de documentação: o agente lê a documentação inteira, publicada pelo web em texto puro.
    docs_source_url: str = "http://web:3000/docs/llms-full.txt"
    docs_effort: str = "low"
    docs_ai_daily_limit: int = 40          # perguntas por pessoa por dia

    # Pedidos registrados pela IA viram tarefa no ClickUp (vazio = só no backoffice).
    clickup_api_token: str = ""
    clickup_list_id: str = ""

    # Endereço do app (links nas mensagens).
    app_url: str = "http://app.localhost:8090"

    # WhatsApp pela API oficial da Meta (Cloud API). Vazio = envio simulado (só registra).
    # O modelo precisa estar aprovado na Meta, categoria "Autenticação", com o código como parâmetro.
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_api_version: str = "v21.0"
    whatsapp_template_code: str = "tavat_codigo"
    whatsapp_template_lang: str = "pt_BR"
    whatsapp_code_button: bool = True          # modelos de autenticação têm o botão "copiar código"

    # E-mail transacional pelo Resend. Vazio = envio simulado.
    resend_api_key: str = ""
    email_from: str = "Tavat <nao-responda@tavat.com.br>"

    # Gateway de cobrança: asaas | simulated. Obrigatório fora do desenvolvimento; em produção só asaas com
    # ASAAS_ENV=production, chave e token do webhook (app/financial/adapters/gateways/registry.py, check_config).
    billing_provider: str = ""
    # Cobrança pelo Asaas. sandbox | production.
    asaas_api_key: str = ""
    asaas_env: str = "sandbox"
    asaas_webhook_token: str = ""              # o mesmo texto configurado no webhook do painel do Asaas
    # Nota fiscal de serviço automática (deixe vazio até configurar a parte fiscal no Asaas).
    asaas_nfse_service_code: str = ""
    asaas_nfse_service_name: str = "Licenciamento de software (SaaS)"
    asaas_nfse_iss: float = 0
    # Dias de carência em atraso. Usado só no momento em que a assinatura entra em atraso, para gravar grace_until;
    # depois disso, banco e API leem apenas essa data (ADR-011).
    billing_grace_days: int = 7
    # Cobrança avulsa (DEC-FIN-F): abaixo deste valor não se cobra a diferença do upgrade (o Asaas não aceita cobranças
    # muito pequenas); o plano novo espera a próxima mensalidade. Vencimento em N dias.
    billing_min_charge_cents: int = 500
    billing_charge_due_days: int = 2

    # Verificação em duas etapas obrigatória para a equipe Tavat no backoffice (desligue só no ambiente local).
    staff_require_2fa: bool = True
    # Verificação (fase 2). CNPJ: brasilapi | simulated. KYC: manual (fila do backoffice) ou o fornecedor contratado.
    cnpj_lookup: str = "brasilapi"
    cep_lookup: str = "brasilapi"     # brasilapi | simulated (endereço pelo CEP nos dados para receber)
    kyc_provider: str = "manual"
    verification_retention_days: int = 180     # depois da decisão, as imagens são apagadas (fica o resultado)
    # Push (Web Push com VAPID, sem fornecedor). Gere o par com `python -m app.vapid`. Vazio = push simulado (só log).
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:suporte@tavat.com.br"
    # Alertas de erro (opcional). Vazio = desligado.
    sentry_dsn: str = ""

    @property
    def dev(self) -> bool:
        return self.app_env == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
