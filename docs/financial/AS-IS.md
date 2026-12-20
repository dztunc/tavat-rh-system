# Financeiro: como funciona hoje (AS-IS)

Retrato do código em dezembro de 2026, antes da Fase 0.5. Os riscos estão na Central do projeto (`RISK-FIN-*`).

## Componentes

| Peça | Arquivo | Papel |
|---|---|---|
| Adapter do Asaas | `apps/api/app/payments.py` | Cria e atualiza cliente e assinatura, cancela, configura a NFS-e. Sem `ASAAS_API_KEY`, devolve ids `sim_*` (modo simulado) |
| Entitlements | `apps/api/app/billing.py` | `require_plan` bloqueia com 402 quando o plano expirou ou não inclui o recurso |
| Rotas de cobrança | `apps/api/app/routers/billing.py` | Visão da assinatura, contratar, dados de cobrança, webhook do Asaas, simulação (dev) e telas do backoffice |
| Avisos | `apps/api/app/worker.py` (`daily_billing_notices`) | Demonstração acabando e fatura vencida, uma vez por dia |
| Fila | `apps/api/app/queue.py` | `enqueue` no arq. Sem Redis, só registra um aviso no log |

## Banco (schema `billing`)

| Tabela ou função | Conteúdo |
|---|---|
| `plans` | Planos (PK em texto, ex.: `starter`), preço por colaborador e mínimo mensal em `numeric(10,2)`, `features` em JSON |
| `subscriptions` | Uma assinatura vigente por empresa (`one_current_subscription`). Estados `trial`, `active`, `past_due`, `cancelled`. Colunas `provider`, `provider_subscription_id`, `monthly_value`, `past_due_since` |
| `customers` | PK = `tenant_id`. `provider_customer_id`, dados de cobrança |
| `invoices` | Uma linha por cobrança do Asaas (`provider_payment_id unique`). Estados `pending`, `paid`, `overdue`, `refunded`, `cancelled` |
| `webhook_events` | PK = id do evento do Asaas (deduplicação), `processed_at`, `error` |
| `entitlements(tenant)` | Plano, limite, uso e `expired` (cancelada, fim da demonstração ou **7 dias** em atraso, fixo no SQL) |
| `enforce_employee_limit` | Trigger que barra colaborador acima do limite do plano |

Grants: `anon` lê `plans` públicos; `authenticated` lê `plans`, `subscriptions`, `customers` e `invoices` (RLS por papel
`tenant_admin`/`finance` e equipe Tavat) e pode inserir/alterar `subscriptions` e `plans` (políticas de admin).

## Fluxo de contratação (`activate_paid`)

1. Abre a transação (`system_tx`, conectado como `postgres`).
2. Cria ou atualiza o cliente **no Asaas** e grava em `customers`.
3. Cria a assinatura **no Asaas** e, em seguida, a configuração fiscal (`invoiceSettings`).
4. Grava a assinatura como `active` e confirma a transação.

Consequências: chamada externa dentro da transação (RISK-FIN-R3), ativação antes do pagamento (RISK-FIN-R2),
falha parcial da configuração fiscal (RISK-FIN-R7) e webhook que pode chegar antes do commit (RISK-FIN-R5).

## Fluxo do webhook (`apply_payment_event`)

1. Confere o header `asaas-access-token` com `hmac.compare_digest`.
2. Grava o evento em `webhook_events`; se já existe, responde "repetido".
3. Acha a assinatura pelo `provider_subscription_id` (ou o tenant pelo `externalReference`).
4. Faz upsert da fatura com o status do payload, sem regra de transição (RISK-FIN-R4).
5. Pago sem outra fatura vencida → assinatura `active`. Vencido → `past_due`.

Tudo acontece dentro da requisição. Eventos `SUBSCRIPTION_*` são ignorados.

## Carência

- SQL: `past_due_since < now() - interval '7 days'` em `entitlements()`.
- Python: `billing_grace_days` (config) na tela e no texto do aviso. Duas fontes (RISK-FIN-R6).

## Marketplace

`engagements.agreed_rate` (numeric) e `commission_rate` (padrão 0,15) gravados em cada trabalho. Não há cobrança, split
nem repasse. KYC manual em `verification`.

## Testes existentes

`test_phase1.py::test_assinatura_e_webhook` (contratar no modo simulado, webhook com token, atraso, pagamento,
simulação) e `test_avisos_de_cobranca`. Baseline antes da Fase 0.5: **71 testes passando**.
