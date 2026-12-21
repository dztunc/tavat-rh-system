# Matriz de aproveitamento

KEEP = preservar · EXTEND = acrescentar · REFACTOR = tirar acoplamento · MIGRATE = migrar com dados ·
CREATE = criar (sem equivalente) · DEPRECATE = descontinuar depois da migração.

## O que existe

| Componente | Ação | Fase | Observação |
|---|---|---|---|
| `billing.plans` | EXTEND | 4 | Preços versionados (`prices`). PK em texto continua |
| `billing.subscriptions` | REFACTOR + MIGRATE | 0.5 / 2 | 0.5: `pending`, `grace_until`, mudança pendente. 2: centavos e `provider_*` para referências externas |
| `billing.customers` | MIGRATE | 2 | `provider_customer_id` para referências externas. PK por `tenant_id` continua |
| `billing.invoices` | REFACTOR + MIGRATE | 2 | Separar fatura, pagamento e tentativa. Estados atuais continuam |
| `billing.webhook_events` | EXTEND → Inbox | 0.5 / 2 | 0.5: evento sem correspondência fica pendente. 2: status, tentativas, lease |
| `billing.entitlements()` | KEEP + correção | 0.5 | Passa a ler `grace_until` |
| `enforce_employee_limit` | KEEP | — | — |
| `app/payments.py` | REFACTOR | 0.5 / 1 | 0.5: escolha explícita do gateway. 1: vira `adapters/gateways/asaas` e `fake` |
| `app/billing.py` | KEEP | 1 | Depois vai para `application/` |
| `app/routers/billing.py` | REFACTOR | 0.5 / 1 | Rotas finas, sem mudar URLs nem JSON |
| `/billing/simulate` | KEEP só em dev | 0.5 | Não registrada em produção |
| `daily_billing_notices` | EXTEND | 0.5 | Lê `grace_until` |
| `queue.enqueue`, `WorkerSettings` | KEEP | 2 | Jobs financeiros registrados aqui |
| `notification.outbox` | Aproveitar e corrigir | 2 | Recuperação compartilhada |
| Triggers de auditoria | KEEP + estender | 2 / 3 | Nas tabelas novas |
| `engagements.commission_rate` | KEEP | 5 | Já guarda a taxa de cada trabalho; basis points depois |
| KYC e verificação | KEEP | 5 | Base dos recebedores |
| `test_assinatura_e_webhook` | KEEP | — | Regressão do contrato com o frontend |

## O que nasce

| Tabela | Prioridade | Fase |
|---|---|---|
| `billing.provider_operations` (operação no gateway, qualquer tipo) | P0 | 0.5 |
| `billing.payments`, `external_references`, `idempotency_keys`, `outbox_events` | P0 | 2 |
| `billing.providers`, `provider_accounts` | P0 | 2 |
| `billing.ledger_accounts`, `ledger_transactions`, `ledger_entries` | P0 | 3 |
| `billing.reconciliation_runs`, `reconciliation_items` | P0 | 3 |
| `billing.refunds`, `disputes` (mínimo) | P0 | 3 |
| `billing.prices`, `policies` | P1 | 4 |
| `billing.routing_rules` | P2 | 6 |

## O que sai depois

| Coluna | Quando |
|---|---|
| `provider_*` em `subscriptions`, `customers`, `invoices` | Saíram na limpeza da Fase 2 (`20261221013834_limpeza_fase2_contract`) |
| Colunas em reais (`numeric`) da cobrança | Saíram na limpeza da Fase 2. As do marketplace saem na Fase 5 |
