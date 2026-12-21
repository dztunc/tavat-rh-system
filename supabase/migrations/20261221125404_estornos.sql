-- Financeiro, Fase 3: estornos, inclusive parciais.
--
-- Um estorno é um pedido de devolução de parte ou de todo o valor pago numa fatura. Só a equipe Tavat pede, com
-- valor e motivo. O pedido vai ao gateway e só conta como devolvido quando o gateway confirma (webhook ou consulta).
-- Estorno feito direto no painel do gateway também aparece aqui, com origem "gateway".
--
-- O dinheiro que voltou continua em billing.payments (kind = 'refund'), agora um registro por estorno confirmado:
-- uma fatura pode ter vários estornos parciais. A fatura só vira "refunded" quando o valor todo voltou.

create table billing.refunds (
  id             uuid primary key default gen_random_uuid(),
  invoice_id     uuid not null references billing.invoices(id) on delete cascade,
  attempt_id     uuid not null references billing.payment_attempts(id) on delete cascade,
  tenant_id      uuid not null references platform.tenants(id) on delete cascade,
  amount_cents   bigint not null check (amount_cents > 0),
  reason         text not null check (length(btrim(reason)) >= 5),
  origin         text not null default 'tavat' check (origin in ('tavat', 'gateway')),
  status         text not null default 'pending' check (status in ('pending', 'done', 'denied', 'failed')),
  requested_by   uuid,                               -- pessoa da equipe Tavat (null quando veio do gateway)
  operation_id   uuid references billing.provider_operations(id) on delete set null,
  error          text,                               -- recusa do gateway no pedido ou motivo da negativa depois
  requested_at   timestamptz not null default now(),
  completed_at   timestamptz,
  source_event_id text                               -- webhook que confirmou ou negou
);
comment on table billing.refunds is
  'Pedidos de estorno de uma fatura paga (Fase 3). Só conta como devolvido com status done, confirmado pelo gateway.';
create index refunds_invoice on billing.refunds (invoice_id, requested_at);
create index refunds_tenant on billing.refunds (tenant_id, requested_at desc);
-- Um pedido em andamento por fatura: a confirmação do gateway não diz qual pedido atendeu.
create unique index refunds_one_pending on billing.refunds (invoice_id) where status = 'pending';

-- O pedido ao gateway é uma operação registrada como as outras (ADR-007).
alter table billing.provider_operations drop constraint provider_operations_operation_check;
alter table billing.provider_operations add constraint provider_operations_operation_check check (operation in (
  'create_customer', 'update_customer', 'create_subscription', 'update_subscription', 'cancel_subscription',
  'configure_invoice', 'create_payment', 'cancel_payment', 'refund_payment'));

-- ------------------------------------------------------------------ pagamentos: vários estornos por cobrança
alter table billing.payments add column refund_id uuid references billing.refunds(id) on delete cascade;

-- Estornos já registrados (um por cobrança, sempre do valor todo) ganham o pedido correspondente.
insert into billing.refunds (id, invoice_id, attempt_id, tenant_id, amount_cents, reason, origin, status,
                             requested_at, completed_at, source_event_id)
select p.id, p.invoice_id, p.attempt_id, p.tenant_id, p.amount_cents, 'Estorno registrado antes do controle de estornos',
       'gateway', 'done', p.occurred_at, p.occurred_at, p.source_event_id
from billing.payments p where p.kind = 'refund' and p.amount_cents > 0
on conflict (id) do nothing;

alter table billing.payments disable trigger payments_immutable;
update billing.payments set refund_id = id where kind = 'refund' and amount_cents > 0 and refund_id is null;
delete from billing.payments where kind = 'refund' and amount_cents = 0;    -- estorno de zero não é dinheiro
alter table billing.payments enable trigger payments_immutable;

alter table billing.payments drop constraint if exists payments_attempt_id_kind_key;
create unique index payments_one_payment on billing.payments (attempt_id) where kind = 'payment';
create unique index payments_one_per_refund on billing.payments (refund_id) where refund_id is not null;
alter table billing.payments add constraint payments_refund_link
  check ((kind = 'refund') = (refund_id is not null));
comment on column billing.payments.refund_id is 'Estorno confirmado que este registro devolve (kind = refund).';

-- ------------------------------------------------------------------ segurança
alter table billing.refunds enable row level security;
create policy tenant_read on billing.refunds for select to authenticated
  using ((select identity.has_role(refunds.tenant_id, array['tenant_admin', 'finance'])));
create policy admin_read on billing.refunds for select to authenticated
  using ((select identity.is_platform_admin(array['owner', 'finance'])));
grant select on billing.refunds to authenticated;

-- Dinheiro: só a cobrança grava (como as outras tabelas de dinheiro); nada é apagado pela aplicação.
revoke insert, update, delete on billing.refunds from tavat_system;
grant select on billing.refunds to tavat_system;
grant insert, update on billing.refunds to tavat_billing;

create trigger audit_refunds after insert or update or delete on billing.refunds
  for each row execute function audit.capture();
