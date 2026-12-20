-- Financeiro, Fase 2, etapa 1 (ADR-009, RISK-FIN-R9): o banco é a fonte da verdade da fila; o Redis só distribui.
-- Colunas do mecanismo comum de recuperação (app/durable.py): próxima tentativa (backoff), lease (quem está
-- processando e até quando) e a última tentativa. O status 'failed' é o dead-letter.

alter table notification.outbox
  add column next_attempt_at timestamptz not null default now(),
  add column locked_until    timestamptz,
  add column last_attempt_at timestamptz;

comment on column notification.outbox.next_attempt_at is 'Quando a mensagem pode ser tentada de novo (backoff exponencial).';
comment on column notification.outbox.locked_until is 'Lease: um worker está enviando até este instante. Vencido, outro pode retomar.';

-- Recuperação: pendentes vencidas, na ordem da próxima tentativa.
create index outbox_due on notification.outbox (next_attempt_at) where status = 'pending';
