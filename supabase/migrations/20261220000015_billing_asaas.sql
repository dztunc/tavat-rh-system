-- Fase 1: cobrança das assinaturas pelo Asaas (boleto, Pix, cartão e nota fiscal de serviço).

create table billing.customers (
  tenant_id             uuid primary key references platform.tenants (id) on delete cascade,
  provider              text not null default 'asaas' check (provider in ('asaas', 'simulated')),
  provider_customer_id  text not null,
  billing_name          text not null,
  cpf_cnpj              text not null check (cpf_cnpj ~ '^([0-9]{11}|[0-9]{14})$'),
  email                 text not null,
  created_at            timestamptz not null default now(),
  updated_at            timestamptz not null default now()
);

alter table billing.subscriptions
  add column provider text check (provider in ('asaas', 'simulated')),
  add column provider_subscription_id text,
  add column billing_type text check (billing_type in ('BOLETO', 'PIX', 'CREDIT_CARD', 'UNDEFINED')),
  add column monthly_value numeric(10, 2),
  add column next_due_date date,
  add column past_due_since timestamptz;

create table billing.invoices (
  id                   uuid primary key default gen_random_uuid(),
  tenant_id            uuid not null references platform.tenants (id) on delete cascade,
  subscription_id      uuid references billing.subscriptions (id) on delete set null,
  provider             text not null check (provider in ('asaas', 'simulated')),
  provider_payment_id  text not null unique,
  description          text,
  amount               numeric(10, 2) not null,
  net_amount           numeric(10, 2),
  due_date             date not null,
  status               text not null check (status in ('pending', 'paid', 'overdue', 'refunded', 'cancelled')),
  billing_type         text,
  invoice_url          text,
  bank_slip_url        text,
  paid_at              timestamptz,
  fiscal_invoice_url   text,                  -- nota fiscal de serviço emitida pelo Asaas
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now()
);
create index on billing.invoices (tenant_id, due_date desc);
create index on billing.invoices (status, due_date) where status in ('pending', 'overdue');

-- Webhooks recebidos (idempotência: o Asaas pode mandar o mesmo evento mais de uma vez).
create table billing.webhook_events (
  id            text primary key,
  provider      text not null,
  event         text not null,
  payload       jsonb not null,
  received_at   timestamptz not null default now(),
  processed_at  timestamptz,
  error         text
);

grant select on billing.customers, billing.invoices to authenticated;
grant all on billing.customers, billing.invoices, billing.webhook_events to service_role;
alter table billing.customers enable row level security;
alter table billing.invoices enable row level security;
alter table billing.webhook_events enable row level security;          -- só o backend
create policy tenant_read on billing.customers for select to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'finance'])));
create policy tenant_read on billing.invoices for select to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'finance'])));
create policy admin_read on billing.customers for select to authenticated
  using ((select identity.is_platform_admin(array['owner', 'finance'])));
create policy admin_read on billing.invoices for select to authenticated
  using ((select identity.is_platform_admin(array['owner', 'finance'])));

-- O financeiro da empresa também vê a assinatura.
drop policy tenant_read on billing.subscriptions;
create policy tenant_read on billing.subscriptions for select to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr', 'finance'])));

create trigger audit_invoices after insert or update or delete on billing.invoices
  for each row execute function audit.capture();

-- Em atraso há mais de 7 dias = bloqueado como demonstração vencida (aviso antes disso, na tela).
create or replace function billing.entitlements(p_tenant uuid)
returns table (plan_id text, plan_name text, kind text, status text, max_employees int, employees int,
               ends_at timestamptz, expired boolean, features jsonb, contact_sales boolean)
language sql stable security definer set search_path = '' as $$
  select p.id, p.name, p.kind, s.status, p.max_employees,
         (select count(*)::int from workforce.employees e where e.tenant_id = p_tenant and e.status <> 'terminated'),
         s.ends_at,
         (s.status = 'cancelled' or (s.ends_at is not null and s.ends_at < now())
          or (s.status = 'past_due' and s.past_due_since is not null and s.past_due_since < now() - interval '7 days')),
         p.features, p.contact_sales
  from billing.subscriptions s join billing.plans p on p.id = s.plan_id
  where s.tenant_id = p_tenant and s.status <> 'cancelled'
  order by s.created_at desc limit 1
$$;
