-- Financeiro, Fase 2, etapa 2 (ADR-008 e ADR-009): o webhook grava e responde; o worker processa pela fila
-- recuperável (app/durable.py). Mesmas colunas da notification.outbox, mais dead_at (o evento que desistimos de
-- aplicar fica guardado, com o erro, para conciliação manual).

alter table billing.webhook_events
  add column next_attempt_at timestamptz not null default now(),
  add column locked_until    timestamptz,
  add column dead_at         timestamptz;

comment on column billing.webhook_events.next_attempt_at is 'Quando o evento pode ser processado de novo (backoff).';
comment on column billing.webhook_events.locked_until is 'Lease: um worker está processando até este instante.';
comment on column billing.webhook_events.dead_at is 'Dead-letter: desistimos de aplicar (limite de tentativas ou 14 dias). Ver error.';

create index webhook_events_due on billing.webhook_events (next_attempt_at)
  where processed_at is null and dead_at is null;
