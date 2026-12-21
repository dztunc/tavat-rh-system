# Operação da Tavat: ambientes, deploy, backup e alertas

Para a equipe de TI da Tavat. Resume como a plataforma roda em produção e o que fazer quando algo dá errado.

## Ambientes

| Ambiente | Branch | Endereço | Banco | Cobrança | Mensagens |
|---|---|---|---|---|---|
| Local | qualquer | app.localhost:8090 | Supabase local (`npx supabase start`) | simulada | simuladas (log do worker) |
| Homologação | `develop` | hml.tavat.com.br | projeto Supabase **separado** (tavat-hml) | Asaas **sandbox** | número de teste da Meta, Resend com domínio de teste |
| Produção | `main` | tavat.com.br e app.tavat.com.br | projeto Supabase de produção | Asaas produção | WhatsApp e e-mail reais |

Regras:

- Homologação nunca usa dados reais. Para testar com volume, restaure uma cópia de produção **anonimizada**, nunca a cópia crua.
- Toda migração passa por homologação antes de produção.
- Chaves de cada ambiente ficam só no `.env` da máquina daquele ambiente. Nada de chave no git.

### Subir a homologação

Use uma VPS pequena separada, com os mesmos arquivos da produção:

```bash
git clone … /opt/tavat && cd /opt/tavat && git checkout develop
cp .env.example .env      # preencha com as chaves do projeto tavat-hml e o Asaas sandbox
#   LANDING_DOMAIN=hml.tavat.com.br  APP_DOMAIN=hml.tavat.com.br
#   ASAAS_ENV=sandbox  STAFF_REQUIRE_2FA=true
npx supabase link --project-ref <ref do tavat-hml> && npx supabase db push
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Na Cloudflare, aponte `hml.tavat.com.br` para a VPS de homologação. Se ela ficar aberta, proteja com o Cloudflare Access (só e-mails da Tavat).

## Deploy

1. O PR passa no CI: testes da API contra um Supabase local e build do site.
2. Merge em `develop`. Na homologação: `git pull && npx supabase db push && docker compose … up -d --build`.
3. Teste o que mudou na homologação: login, escala, marketplace e assinatura com o cartão de teste do Asaas.
4. PR de `develop` para `main`, merge, e o mesmo comando na VPS de produção.

Migrações são só para frente. Se uma migração der problema em produção, corrija com uma migração nova. Nunca rode `supabase db reset` fora da máquina local.

## Acesso ao banco (privilégio mínimo)

A api e o worker não entram no banco como `postgres`. Entram como `tavat_app`, que sozinho não lê nada. Cada transação assume um papel:

| Papel | Quem usa | Pode | Não pode |
|---|---|---|---|
| `authenticated` | Requisição de usuário (`user_tx`) | O que o RLS deixa | Ver dados de outra empresa |
| `tavat_system` | Login, cadastro, jobs (`system_tx`) | Ler e gravar dados, passando por cima do RLS | Criar, alterar ou apagar tabelas; gravar fatura, tentativa, pagamento ou ids do gateway; alterar ou apagar a auditoria |
| `tavat_billing` | Só a cobrança (`billing_tx`) | Tudo do `tavat_system`, mais gravar fatura, tentativa e ids do gateway, e inserir pagamento | Alterar ou apagar pagamento; apagar fatura |

As migrações continuam rodando como `postgres`. O teste `tests/test_db_roles.py` confere tudo isso. Tabela nova em `billing` faz o teste falhar até alguém decidir se ela guarda dinheiro.

**Ao subir um ambiente na nuvem (uma vez por projeto):**

1. Rode as migrações (`npx supabase db push`). A migração `papeis_privilegio_minimo` cria os papéis.
2. No SQL Editor do Supabase, defina a senha: `alter role tavat_app password '<senha forte>';`. Guarde a senha no gerenciador de senhas, nunca no código.
3. No `.env` da VPS: `DATABASE_URL=postgresql://tavat_app.<projeto>:<senha>@…pooler.supabase.com:6543/postgres`. O backup continua com o `postgres` em `BACKUP_DATABASE_URL`.

Localmente a senha é `tavat_app_local`, posta pelo `supabase/seed.sql`, que só roda na máquina local.

**Rollback:** `DATABASE_URL` com o `postgres` e `DB_LEAST_PRIVILEGE=false` no `.env`, e reinicie a api e o worker. Não precisa de deploy.

## Backup

Há duas camadas:

1. **Supabase Cloud**: backup diário automático (plano Pro). Com PITR ligado, volta a qualquer minuto dos últimos dias. Restaura pelo painel do Supabase.
2. **Cópia própria**: o serviço `backup` do `docker-compose.prod.yml` roda `pg_dump` todo dia às 3h (Brasília). Guarda os arquivos em `./backups` na VPS por 14 dias (`BACKUP_KEEP_DAYS`).
   - Use a conexão direta do Supabase (porta 5432) em `BACKUP_DATABASE_URL`, não o pooler.
   - Copie a pasta `backups/` para fora da VPS. Um `rclone sync` diário para um bucket S3 ou R2 resolve. Uma cópia que só existe na VPS não protege contra a perda da VPS.
   - Com `BACKUP_HEALTHCHECK_URL` (Healthchecks.io, por exemplo), cada backup bem-sucedido avisa. Se o aviso não chegar em 26 horas, o serviço de monitoramento alerta.

Backup manual na hora:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backup once
```

### Restaurar

Restaure sempre num banco **vazio** (projeto novo do Supabase ou homologação). Confira os dados e só depois aponte a aplicação para ele.

```bash
TARGET_URL=postgresql://postgres:…@db.<ref-novo>.supabase.co:5432/postgres \
PROD_DB_HOST=db.<ref-producao>.supabase.co \
  ./ops/restore.sh backups/tavat-20261220-060000.dump
```

O script recusa o destino quando ele parece ser a produção (`PROD_DB_HOST`). Teste uma restauração completa na homologação uma vez por mês e anote a data aqui:

| Data | Quem | Arquivo | Resultado |
|---|---|---|---|
| | | | |

## Alertas

| O quê | Como | Para onde |
|---|---|---|
| API fora do ar | `ops/healthcheck.sh` no cron da VPS a cada 5 min, ou um monitor externo (UptimeRobot) em `/api/health` | `ALERT_WEBHOOK_URL` (Slack, Discord ou Google Chat) |
| Erros da API e do worker | Sentry, ligado com `SENTRY_DSN`. Não envia corpo de requisição nem dados pessoais. | e-mail ou Slack do Sentry |
| Backup falhou ou não rodou | o próprio script chama `ALERT_WEBHOOK_URL`; o Healthchecks.io avisa quando falta o ping | idem |
| Mensagens não enviadas | `notification.outbox` com `status = 'failed'` (WhatsApp ou e-mail recusados) | consulta abaixo; vai para o painel de operação na fase 2 |
| Webhook do Asaas com erro | `billing.webhook_events` com `error` preenchido | idem |

```sql
-- Mensagens que falharam nas últimas 24 h
select template, channel, error, created_at from notification.outbox
where status = 'failed' and created_at > now() - interval '1 day' order by created_at desc;

-- Eventos do Asaas que não acharam assinatura
select id, event, error, received_at from billing.webhook_events where error is not null order by received_at desc limit 20;
```

## Provedores externos

| Serviço | Para quê | Onde configurar | Sem a chave |
|---|---|---|---|
| Asaas | assinatura, boleto, Pix, cartão e nota fiscal | `ASAAS_*`. No painel do Asaas: webhook `https://app.tavat.com.br/api/billing/webhook/asaas` com o token de `ASAAS_WEBHOOK_TOKEN`, eventos de cobrança. | cobrança simulada, nada é cobrado |
| Meta Cloud API | códigos por WhatsApp | `WHATSAPP_*`. Modelo de autenticação `tavat_codigo` aprovado, com botão "copiar código". | envio simulado |
| Resend | e-mails (códigos e avisos) | `RESEND_API_KEY`, domínio tavat.com.br verificado (SPF e DKIM na Cloudflare) | envio simulado |
| Sentry | alertas de erro | `SENTRY_DSN` | desligado |
| Web Push (VAPID) | notificações no celular e no navegador, sem fornecedor | `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`. Gere o par uma vez por ambiente com `docker compose run --rm api python -m app.vapid`. Não troque depois: todos teriam de ativar de novo. | push simulado (log do worker); o sino funciona |
| BrasilAPI | consulta de CNPJ e quadro de sócios na verificação da empresa | `CNPJ_LOOKUP=brasilapi` (gratuita, sem chave) | `simulated` só em testes |
| KYC (idwall, unico, CAF) | análise automática de documento e selfie | `KYC_PROVIDER` (hoje `manual`: fila do backoffice) | análise manual |

### Verificação (fase 2)

- Arquivos no bucket privado `verification` do Supabase Storage (criado pela migração 17). Sem políticas para usuários:
  só a API, com a chave de serviço, lê e grava. Limite de 10 MB; tipo conferido pelos primeiros bytes do arquivo.
- Cron do worker às 6h UTC: vence documentos com validade passada e apaga as imagens `VERIFICATION_RETENTION_DAYS` dias
  depois da decisão (padrão 180).
- Quem analisa: papéis `owner`, `verification` e `cs` da equipe Tavat (permissão `verification.review`). Tipos de
  documento: `owner` e `verification`.
- Em produção, a empresa e os profissionais que já existem começam **não verificados**. Os de exemplo do seed já vêm
  verificados.

## Verificação em duas etapas

- A equipe Tavat precisa de um aplicativo autenticador (Google Authenticator, Microsoft Authenticator, 1Password) para usar o backoffice (`STAFF_REQUIRE_2FA=true`).
- Para quem perdeu o celular: um owner usa **Equipe Tavat → Redefinir 2 etapas**. A pessoa ativa de novo no próximo login.
- Para administradores das empresas, a verificação é recomendada e fica em **Meu perfil**.
- No ambiente local, `STAFF_REQUIRE_2FA=false` mantém os logins de teste sem código.
