-- Financeiro, Fase 0.5 (docs/financial, ADR-007, ADR-008, ADR-010, ADR-011).
-- 1) Carência numa única data: grace_until, gravada quando a assinatura entra em atraso. O banco não guarda mais
--    o número de dias (antes: 7 fixo aqui e billing_grace_days no Python).
-- 2) Operações no gateway: cada chamada que cria ou altera algo no Asaas é gravada antes (pending) e fechada
--    depois (succeeded / failed / unknown). Timeout vira unknown e é conciliado pelo externalReference.
-- 3) Webhooks reprocessáveis: evento que ainda não tem assinatura correspondente fica pendente (sem processed_at)
--    e o worker tenta de novo, em vez de ser ignorado para sempre.

-- ---------------------------------------------------------------- 1) carência
alter table billing.subscriptions add column grace_until timestamptz;
update billing.subscriptions set grace_until = past_due_since + interval '7 days'      -- mesma regra que valia até aqui
 where status = 'past_due' and past_due_since is not null;

create or replace function billing.entitlements(p_tenant uuid)
returns table (plan_id text, plan_name text, kind text, status text, max_employees int, employees int,
               ends_at timestamptz, expired boolean, features jsonb, contact_sales boolean)
language sql stable security definer set search_path = '' as $$
  select p.id, p.name, p.kind, s.status, p.max_employees,
         (select count(*)::int from workforce.employees e where e.tenant_id = p_tenant and e.status <> 'terminated'),
         s.ends_at,
         (s.status = 'cancelled' or (s.ends_at is not null and s.ends_at < now())
          or (s.status = 'past_due' and s.grace_until is not null and s.grace_until < now())),
         p.features, p.contact_sales
  from billing.subscriptions s join billing.plans p on p.id = s.plan_id
  where s.tenant_id = p_tenant and s.status <> 'cancelled'
  order by s.created_at desc limit 1
$$;

-- ---------------------------------------------------------------- 2) operações no gateway
create table billing.provider_operations (
  id                  uuid primary key,
  tenant_id           uuid not null references platform.tenants (id) on delete cascade,
  provider            text not null check (provider in ('asaas', 'simulated')),
  environment         text not null check (environment in ('sandbox', 'production', 'simulated')),
  operation           text not null check (operation in ('create_customer', 'update_customer', 'create_subscription',
                                                         'update_subscription', 'cancel_subscription', 'configure_invoice')),
  subscription_id     uuid references billing.subscriptions (id) on delete set null,
  external_reference  text not null check (length(external_reference) <= 100),   -- o que vai ao gateway (conciliação)
  status              text not null default 'pending' check (status in ('pending', 'succeeded', 'failed', 'unknown')),
  external_id         text,
  request             jsonb not null default '{}',     -- valores da operação, sem CPF/CNPJ nem e-mail
  error               text check (length(error) <= 1000),
  created_by          uuid references auth.users (id) on delete set null,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  completed_at        timestamptz
);
create index on billing.provider_operations (tenant_id, created_at desc);
create index on billing.provider_operations (external_id) where external_id is not null;
-- Uma criação de cliente ou assinatura em andamento (ou de resultado desconhecido) por empresa: a segunda espera
-- a conciliação da primeira, em vez de criar outra no gateway.
create unique index provider_operations_one_inflight on billing.provider_operations (tenant_id, operation)
  where status in ('pending', 'unknown') and operation in ('create_customer', 'create_subscription');

alter table billing.provider_operations enable row level security;      -- sem políticas: só o backend
grant all on billing.provider_operations to service_role;
create trigger audit_provider_operations after insert or update or delete on billing.provider_operations
  for each row execute function audit.capture();

-- ---------------------------------------------------------------- 3) webhooks reprocessáveis
alter table billing.webhook_events
  add column attempts int not null default 0,
  add column last_attempt_at timestamptz;
create index webhook_events_pending on billing.webhook_events (received_at) where processed_at is null;
