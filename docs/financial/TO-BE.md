# Financeiro: para onde vamos (TO-BE)

Evolução incremental do que existe. A stack, o schema `billing`, os endpoints e o JSON do frontend continuam (ADR-001).

## Organização do código

```
apps/api/app/financial/
├── domain/        entidades, estados, Money (centavos), máquina de estados, políticas. Sem FastAPI, asyncpg, arq ou Asaas
├── ports/         contratos com typing.Protocol, separados por capacidade (pagamento, assinatura, recebedor, repasse, webhook)
├── adapters/
│   ├── gateways/  registry.py, router.py, asaas/ (client, adapter, mapper, webhook, errors), fake/
│   └── persistence/postgres/
├── application/   casos de uso (assinaturas, pagamentos, ledger, conciliação, marketplace)
├── presentation/  rotas e schemas (centavos → reais para o frontend)
└── jobs/          registrados no worker.py existente
```

Os diretórios nascem conforme o uso, não todos de uma vez. Testes em `apps/api/tests/financial/`.

### O que já existe (Fase 1)

| Arquivo | Papel |
|---|---|
| `financial/errors.py` | `GatewayRejected` (recusou, nada criado: 502), `GatewayUnavailable` (resultado desconhecido: 503, conciliar antes de repetir), `UnknownGateway`. Sem FastAPI: o `main.py` converte em HTTP |
| `financial/ports.py` | Contratos por capacidade: cliente, assinatura, consulta de cobrança, cobrança avulsa (`ChargePort`), nota fiscal, webhook. `PaymentGateway` junta todos. Valores em centavos |
| `adapters/gateways/asaas/` | `client.py` (HTTP, autenticação e classificação de erros; sem chave, nenhum pedido sai), `mapper.py` (único lugar com os status do Asaas), `adapter.py` |
| `adapters/gateways/fake/` | FakeGateway: ids `sim_`, guarda em memória o que criou (a conciliação funciona como no Asaas), nunca em produção |
| `adapters/gateways/registry.py` | Gateways conhecidos e regras de ambiente (`check_config`). Gateway novo = fábrica aqui + adaptador |
| `adapters/gateways/router.py` | `current()` para operações novas; `for_record(provider)` para o que já existe. Troca de gateway: a assinatura antiga é encerrada no gateway de origem e nasce outra no atual |

O `routers/billing.py` só fala com o roteador; rotas, tabelas e JSON não mudaram.

## Entidades e estados

| Entidade | O que é | Estados |
|---|---|---|
| Assinatura | Contrato comercial | `pending`, `trial`, `active`, `past_due`, `suspended`, `cancelled`, `expired` |
| Fatura | Obrigação financeira (o frontend já usa estes estados) | `pending`, `overdue`, `paid`, `refunded`, `cancelled` |
| Pagamento | Movimentação | `pending`, `processing`, `unknown`, `confirmed`, `settled`, `failed`, `refunded`, `disputed` |
| Operação no gateway | Uma execução num fornecedor (criar cliente, assinatura, cobrança, estorno) | `pending`, `succeeded`, `failed`, `unknown` |

A mudança de plano fica pendente até o pagamento confirmar, conforme DEC-FIN-B.

## Upgrade com cobrança avulsa (DEC-FIN-F)

Feito (migração `20261220222816_cobranca_avulsa_upgrade`, `tests/financial/test_dec_fin_f.py`):

1. Cliente `active` sobe de valor: a assinatura no gateway já passa ao valor novo (próximas mensalidades) e a mudança
   fica pendente (DEC-FIN-B).
2. A diferença proporcional aos dias até o próximo vencimento (`upgrade_difference_cents`, em centavos, meio para
   cima) vira uma cobrança avulsa (`ChargePort.create_charge`, operação `create_payment` com `tavat-chg-<id>`),
   gravada como fatura `kind = 'upgrade'` e ligada à assinatura (`pending_charge_invoice_id`).
3. Paga a avulsa: o plano novo vale na hora. Vencida: a assinatura não entra em atraso; o plano novo espera a
   mensalidade com o valor novo.
4. Nova mudança antes de pagar: a avulsa anterior é cancelada no gateway. Mensalidade nova paga antes da avulsa: a
   mudança vale e a avulsa é cancelada.
5. Sem avulsa: downgrade, demonstração, vencimento hoje ou diferença abaixo de `BILLING_MIN_CHARGE_CENTS`
   (padrão R$ 5,00). Vencimento da avulsa: `BILLING_CHARGE_DUE_DAYS` (padrão 2).

Mensalidade paga avança `next_due_date` um mês (antes ele ficava parado na primeira fatura). A tela mostra a
diferença e o link de pagamento no aviso de mudança pendente.

## Operação externa segura (ADR-007)

1. **Transação A:** grava a operação (`pending`) com uma chave única e o `externalReference` que vai ao Asaas.
2. **Commit.**
3. **Chamada ao Asaas**, fora de qualquer transação.
4. **Transação B:** grava o resultado (`succeeded` com o id externo, ou `failed`).
5. **Timeout ou erro de rede:** `unknown`. Antes de repetir, consulta o Asaas pelo `externalReference`
   (o Asaas não tem header de idempotência; ver DEC-FIN-D). Se achou, adota; se não achou, pode repetir.

## Webhook (ADR-008 e ADR-010)

- Grava o evento (o `id` do Asaas é único) e responde 200.
- Processa com a máquina de estados: transições permitidas aplicam; regressões (ex.: `pending` depois de `paid`) só
  registram; casos duvidosos consultam `GET /payments/{id}`.
- Evento sem assinatura ou fatura correspondente fica `pending` e é reprocessado depois, não "ignorado".
- Na Fase 2, o processamento vai para o worker, com recuperação pelo banco.

Feito (Fase 2, etapa 2): o endpoint grava, enfileira `process_billing_webhook` e responde `recebido` (ou `repetido`).
Quem aplica é o worker, pela fila de `app/durable.py` (migração `20261220192626_webhook_inbox_assincrono`:
`next_attempt_at`, `locked_until`, `dead_at`).

| Situação | O que acontece |
|---|---|
| Caminho normal | O worker reserva o evento pelo id e aplica a máquina de estados |
| Redis fora ou job perdido | O cron `reprocess_billing_webhooks` (a cada minuto) pega eventos com mais de 30 s |
| Evento antes da assinatura local | Nova tentativa com backoff (30 s, 1 min, 2 min... até 1 h); a contratação puxa os que esperam |
| Reentrega do Asaas de evento pendente | Volta para a frente da fila |
| Reentrega de evento processado ou desistido | `repetido`, sem efeito |
| 30 tentativas ou 14 dias | Dead-letter (`dead_at`, com o motivo em `error`) e `log.error`: conciliação manual |
| Job duplicado | Um worker aplica; o outro sai sem efeito |

## Dinheiro em centavos (ADR-005, DEC-FIN-A)

Feito (Fase 2, etapa 3): a cobrança guarda dinheiro só em centavos (`*_cents`, bigint) em `billing.plans`,
`billing.subscriptions` e `billing.invoices` (migrações `20261220211923_dinheiro_em_centavos` e, na limpeza,
`20261221013834_limpeza_fase2_contract`). Regras:

- Python faz conta só com `int` em centavos (`app/financial/money.py`). Reais → centavos uma vez, na entrada
  (formulário, webhook), com meio para cima; centavos → reais só na saída (JSON da tela, chamada ao gateway).
- Os contratos dos gateways recebem `value_cents`; o adaptador do Asaas converte para reais.
- Percentuais em basis points (`apply_bps`).
- O JSON do frontend não mudou: mesmos nomes, em reais.
- Mudança pendente (DEC-FIN-B) compara centavos exatos (antes: float com tolerância de R$ 0,01).
- As funções do backoffice (`platform.admin_overview`, `admin_tenants`), a página de preços e o assistente leem
  centavos e devolvem reais. As colunas em reais e os gatilhos de sincronia da entrega 1 saíram na limpeza.

O dinheiro do marketplace (`agreed_rate`, `company_owes`, `daily_rate`, `reserves.fee`) vai para centavos na Fase 5.
Quem lê esses valores e precisa acompanhar: `r_custo` e `/me/earnings` em `apps/api/app/routers/reports.py`
(totais conferidos em `tests/test_reports.py`).

## Fatura, tentativa, pagamento e referências externas (ADR-006)

Feito (Fase 2, etapa 4; migração `20261220220848_fatura_pagamento_tentativa`):

| Tabela | O que é | Regras |
|---|---|---|
| `billing.invoices` | Fatura: a obrigação da empresa | Mesmos estados e mesmo JSON da tela |
| `billing.payment_attempts` | Tentativa: a cobrança aberta num gateway para a fatura | Única por `(provider, external_id)`; uma fatura pode ter várias |
| `billing.payments` | Pagamento: o dinheiro que entrou (`payment`) ou voltou (`refund`) | Imutável (gatilho); um `payment` por tentativa e um `refund` por estorno confirmado (`refund_id`); guarda o webhook de origem |
| `billing.external_references` | Id de cliente, assinatura e cobrança em cada gateway e ambiente | Só o backend lê; única fonte do id de cliente e assinatura no gateway (o mais recente vale) |

O webhook grava fatura, tentativa e pagamento na mesma transação.

### Estornos (Fase 3, migração `20261221125404_estornos`)

| Tabela | O que é | Regras |
|---|---|---|
| `billing.refunds` | Pedido de estorno de uma fatura paga, total ou parcial | Estados `pending`, `done`, `denied`, `failed`; um `pending` por fatura; origem `tavat` (pedido pelo backoffice) ou `gateway` (feito no painel do gateway); só a cobrança grava |

- Só a equipe Tavat pede (`billing.refund`: owner e finance), em `POST /admin/billing/invoices/{id}/refunds`, com
  valor (vazio = o que falta) e motivo obrigatório. O pedido é gravado antes da chamada e a chamada é uma operação
  registrada (`refund_payment`, ADR-007).
- Recusa do gateway: `failed` com o motivo. Sem resposta: continua `pending` até o webhook ou a conciliação.
- Só conta como devolvido quando o gateway confirma. Depois de um evento de estorno, a Tavat consulta no gateway o
  total já devolvido (no Asaas, `GET /payments/{id}/refunds`, só `DONE`) e acerta: o pedido em andamento vira `done`;
  o que sobrar foi feito fora da Tavat e entra com origem `gateway`. Repetir o evento não duplica.
- Negativa (`PAYMENT_REFUND_DENIED`): o pedido vira `denied` com o motivo do gateway.
- A fatura continua `paid` com estorno parcial e só vira `refunded` quando o valor todo voltou, mesmo que o gateway
  diga `REFUNDED` antes.
- Boleto: o Asaas pede os dados bancários de quem pagou, então o estorno é feito no painel do Asaas e aparece aqui
  sozinho pelo webhook. Pix e cartão estornam pela Tavat.
- A empresa vê na fatura quanto foi devolvido; o backoffice vê os pedidos, quem pediu, o motivo e a situação.

Limpeza (contract): as colunas `provider_customer_id`, `provider_subscription_id` e `provider_payment_id` saíram. A
fatura de uma cobrança é achada pela tentativa (`_invoice_by_charge`). Como já não há coluna única na fatura, uma
trava por cobrança (`pg_advisory_xact_lock`) impede que dois eventos simultâneos da mesma cobrança criem duas faturas.
A coluna `provider` (gateway de origem) continua em cliente, assinatura e fatura.

## Carência (ADR-011)

Ao entrar em `past_due`, a assinatura recebe `grace_until`. O SQL (`entitlements`) e o Python (tela e avisos) só leem
essa data. A política versionada (Fase 4) só muda de onde vem o número de dias.

## Gateway e ambiente (ADR-013)

| Ambiente | Gateway | Chave | Resultado |
|---|---|---|---|
| development | simulated | — | Sobe |
| development / staging | asaas (sandbox) | Válida | Sobe |
| production | asaas (production) | Válida | Sobe |
| production | asaas | Ausente | **Não sobe** |
| production | simulated ou sandbox | — | **Não sobe** |
| qualquer | desconhecido | — | **Não sobe** |

`/billing/simulate` não é registrada em produção.

## Fila e recuperação (ADR-009)

PostgreSQL é a fonte da verdade; Redis só distribui. Mecanismo compartilhado (financeiro e `notification.outbox`):
`FOR UPDATE SKIP LOCKED`, lease com expiração, backoff, limite de tentativas, dead-letter com alerta e consumidores
idempotentes. Sem lock aberto durante chamada externa.

Feito (Fase 2, etapa 1): `apps/api/app/durable.py`, aplicado primeiro à `notification.outbox`
(migração `20261220182945_fila_recuperavel`: `next_attempt_at`, `locked_until`, `last_attempt_at`).

| Situação | O que acontece |
|---|---|
| Caminho normal | `queue_message` grava e enfileira no Redis; `send_notification` reserva a linha pelo id (lease de 2 min) e envia |
| Redis fora ou job perdido | O cron `recover_notifications` (a cada minuto) pega pendentes com mais de 20 s, até 50 por vez |
| Worker caiu no meio | O lease vence e a linha volta para a fila |
| Falha no envio | Nova tentativa em 30 s, 60 s, 120 s, 240 s (teto de 1 h) |
| 5 falhas | Dead-letter (`failed`), código apagado, `log.error` (Sentry quando configurado) |
| Mensagem com mais de 24 h | Expira sem enviar (o código já não vale) |
| Job duplicado no Redis | A reserva falha e o job sai sem enviar de novo |

## Segurança (ADR-003 e ADR-004)

- Leituras do usuário: `user_tx` com RLS.
- Escritas financeiras: `billing_tx` (papel `tavat_billing`), usado só em `routers/billing.py`.
- Papéis com privilégio mínimo (feito na Fase 3, migração `20261221105716_papeis_privilegio_minimo`): a api e o
  worker entram como `tavat_app` (NOINHERIT) e cada transação assume `authenticated`, `tavat_system` ou
  `tavat_billing`. Fatura, tentativa, referências, operações, cliente e eventos do webhook: só o `tavat_billing`
  grava, e pagamento só se insere. Auditoria só recebe inserções. O schema `auth` só por funções
  (`identity.mfa_factor`, `identity.revoke_sessions`). Detalhes, passo na nuvem e rollback em `docs/operacao.md`.

## Critérios de aceite (resumo)

Webhook repetido 100 vezes = um efeito. Webhook fora de ordem = estado consistente. Timeout = `unknown` até conciliar.
Fake em produção = boot bloqueado. Redis apagado = jobs recuperados pelo banco. Empresa não vê fatura de outra.
Lançamento contábil não se altera. Troca para o FakeGateway não muda o domínio.
