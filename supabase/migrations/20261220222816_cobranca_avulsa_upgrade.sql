-- DEC-FIN-F: upgrade de quem já paga gera uma cobrança avulsa da diferença proporcional; o plano novo vale quando ela
-- for paga. Base para outras cobranças avulsas (ex.: ponto por pessoa, DEC-PONTO-A).

-- Tipo da fatura: mensalidade, diferença de upgrade ou add-on.
alter table billing.invoices
  add column kind text not null default 'subscription' check (kind in ('subscription', 'upgrade', 'addon'));

-- A cobrança avulsa que libera a mudança pendente (só uma por vez).
alter table billing.subscriptions
  add column pending_charge_invoice_id uuid references billing.invoices(id) on delete set null;

-- Operações novas no gateway: criar e cancelar cobrança avulsa.
alter table billing.provider_operations drop constraint provider_operations_operation_check;
alter table billing.provider_operations add constraint provider_operations_operation_check check (operation in (
  'create_customer', 'update_customer', 'create_subscription', 'update_subscription', 'cancel_subscription',
  'configure_invoice', 'create_payment', 'cancel_payment'));

comment on column billing.invoices.kind is 'subscription = mensalidade; upgrade = diferença proporcional (DEC-FIN-F); addon = cobrança à parte.';
comment on column billing.subscriptions.pending_charge_invoice_id is
  'Cobrança avulsa que, paga, aplica a mudança pendente na hora (DEC-FIN-F).';
