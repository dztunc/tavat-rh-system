-- Financeiro, Fase 2, etapa 4 (ADR-006): assinatura = contrato; fatura = obrigação; tentativa = a cobrança aberta num
-- gateway; pagamento = o dinheiro que entrou ou saiu. E as referências externas num lugar só.
--
-- Expand: billing.invoices continua sendo a fatura (mesmos estados, mesmo JSON da tela). As colunas provider_* de
-- invoices, subscriptions e customers continuam e são gravadas como antes; saem numa entrega futura, quando
-- ninguém mais as ler (MATRIZ, "O que sai depois"). Nada é apagado aqui.

-- ------------------------------------------------------------------ tentativa: a cobrança num gateway
create table billing.payment_attempts (
  id               uuid primary key default gen_random_uuid(),
  invoice_id       uuid not null references billing.invoices(id) on delete cascade,
  tenant_id        uuid not null references platform.tenants(id) on delete cascade,
  provider         text not null check (provider in ('asaas', 'simulated')),
  environment      text not null check (environment in ('sandbox', 'production', 'simulated')),
  external_id      text not null,                   -- id da cobrança no gateway (no Asaas, pay_...)
  status           text not null check (status in ('pending', 'paid', 'overdue', 'refunded', 'cancelled')),
  amount_cents     bigint not null check (amount_cents >= 0),
  billing_type     text,
  invoice_url      text,
  bank_slip_url    text,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (provider, external_id)
);
comment on table billing.payment_attempts is
  'Cobrança aberta num gateway para uma fatura (ADR-006). Uma fatura pode ter várias (troca de gateway, cobrança refeita).';
create index payment_attempts_invoice on billing.payment_attempts (invoice_id);
create index payment_attempts_tenant on billing.payment_attempts (tenant_id, created_at desc);

-- ------------------------------------------------------------------ pagamento: movimentação de dinheiro
create table billing.payments (
  id                uuid primary key default gen_random_uuid(),
  invoice_id        uuid not null references billing.invoices(id) on delete cascade,
  attempt_id        uuid not null references billing.payment_attempts(id) on delete cascade,
  tenant_id         uuid not null references platform.tenants(id) on delete cascade,
  kind              text not null check (kind in ('payment', 'refund')),
  amount_cents      bigint not null check (amount_cents >= 0),     -- sempre positivo; o sentido vem de kind
  net_amount_cents  bigint,                                         -- o que sobra depois das taxas do gateway
  occurred_at       timestamptz not null,
  source_event_id   text,                                           -- webhook que registrou (billing.webhook_events)
  created_at        timestamptz not null default now(),
  unique (attempt_id, kind)                                         -- um pagamento e no máximo um estorno por cobrança
);
comment on table billing.payments is
  'Dinheiro que entrou (payment) ou voltou (refund) numa cobrança (ADR-006). Registro imutável: correção = novo registro.';
create index payments_invoice on billing.payments (invoice_id);
create index payments_tenant on billing.payments (tenant_id, occurred_at desc);

create function billing.payments_immutable() returns trigger language plpgsql set search_path = '' as $$
begin
  raise exception 'billing.payments é imutável: registre um estorno em vez de alterar' using errcode = 'P0001';
end $$;
create trigger payments_immutable before update on billing.payments
  for each row execute function billing.payments_immutable();

-- ------------------------------------------------------------------ referências externas
create table billing.external_references (
  id           uuid primary key default gen_random_uuid(),
  entity_type  text not null check (entity_type in ('customer', 'subscription', 'payment_attempt')),
  entity_id    uuid not null,                       -- customer = tenant_id; subscription = subscriptions.id
  tenant_id    uuid not null references platform.tenants(id) on delete cascade,
  provider     text not null check (provider in ('asaas', 'simulated')),
  environment  text not null check (environment in ('sandbox', 'production', 'simulated')),
  external_id  text not null,
  created_at   timestamptz not null default now(),
  unique (provider, environment, entity_type, external_id)
);
comment on table billing.external_references is
  'Id de cada registro em cada gateway e ambiente (ADR-006). Substitui as colunas provider_* aos poucos.';
create index external_references_entity on billing.external_references (entity_type, entity_id);

-- ------------------------------------------------------------------ segurança: leitura como a das faturas
alter table billing.payment_attempts enable row level security;
alter table billing.payments enable row level security;
alter table billing.external_references enable row level security;   -- só o backend (sem política)

create policy tenant_read on billing.payment_attempts for select to authenticated
  using ((select identity.has_role(payment_attempts.tenant_id, array['tenant_admin', 'finance'])));
create policy admin_read on billing.payment_attempts for select to authenticated
  using ((select identity.is_platform_admin(array['owner', 'finance'])));
create policy tenant_read on billing.payments for select to authenticated
  using ((select identity.has_role(payments.tenant_id, array['tenant_admin', 'finance'])));
create policy admin_read on billing.payments for select to authenticated
  using ((select identity.is_platform_admin(array['owner', 'finance'])));

grant select on billing.payment_attempts, billing.payments to authenticated;

create trigger audit_payment_attempts after insert or update or delete on billing.payment_attempts
  for each row execute function audit.capture();
create trigger audit_payments after insert or update or delete on billing.payments
  for each row execute function audit.capture();

-- ------------------------------------------------------------------ carga a partir do que existe
-- Ambiente do que já está gravado: sem produção até hoje (DEC-FIN-A), então asaas = sandbox.
insert into billing.payment_attempts (invoice_id, tenant_id, provider, environment, external_id, status, amount_cents,
                                      billing_type, invoice_url, bank_slip_url, created_at, updated_at)
select id, tenant_id, provider, case provider when 'simulated' then 'simulated' else 'sandbox' end, provider_payment_id,
       status, amount_cents, billing_type, invoice_url, bank_slip_url, created_at, updated_at
from billing.invoices;

insert into billing.payments (invoice_id, attempt_id, tenant_id, kind, amount_cents, net_amount_cents, occurred_at)
select i.id, a.id, i.tenant_id, 'payment', i.amount_cents, i.net_amount_cents, coalesce(i.paid_at, i.updated_at)
from billing.invoices i join billing.payment_attempts a on a.invoice_id = i.id
where i.status in ('paid', 'refunded');

insert into billing.payments (invoice_id, attempt_id, tenant_id, kind, amount_cents, occurred_at)
select i.id, a.id, i.tenant_id, 'refund', i.amount_cents, i.updated_at
from billing.invoices i join billing.payment_attempts a on a.invoice_id = i.id
where i.status = 'refunded';

insert into billing.external_references (entity_type, entity_id, tenant_id, provider, environment, external_id)
select 'customer', tenant_id, tenant_id, provider, case provider when 'simulated' then 'simulated' else 'sandbox' end,
       provider_customer_id
from billing.customers
on conflict do nothing;

insert into billing.external_references (entity_type, entity_id, tenant_id, provider, environment, external_id)
select 'subscription', id, tenant_id, provider, case provider when 'simulated' then 'simulated' else 'sandbox' end,
       provider_subscription_id
from billing.subscriptions where provider_subscription_id is not null and provider is not null
on conflict do nothing;

insert into billing.external_references (entity_type, entity_id, tenant_id, provider, environment, external_id)
select 'payment_attempt', id, tenant_id, provider, environment, external_id from billing.payment_attempts
on conflict do nothing;
