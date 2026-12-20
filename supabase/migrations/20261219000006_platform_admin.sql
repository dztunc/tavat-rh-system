-- Acesso 4: equipe Tavat (backoffice). Controla empresas (tenants), planos, assinaturas e cadastros.
-- Plano, seção 2: o administrador do SaaS NÃO tem acesso automático aos dados pessoais dos colaboradores.
-- Por isso nada aqui concede leitura das tabelas de workforce/scheduling; o backoffice só vê agregados
-- por funções security definer.

create schema if not exists billing;

-- E-mail de contato informado no cadastro (o login continua sendo o CPF).
alter table identity.user_profiles add column if not exists email text;

create table identity.platform_admins (
  user_id     uuid primary key references identity.user_profiles (user_id) on delete cascade,
  role        text not null check (role in ('owner', 'support', 'finance')),
  active      boolean not null default true,
  created_at  timestamptz not null default now()
);
alter table identity.platform_admins enable row level security;
grant select on identity.platform_admins to authenticated;
create policy self_read on identity.platform_admins for select to authenticated using (user_id = (select auth.uid()));

create function identity.is_platform_admin(p_roles text[] default array['owner', 'support', 'finance']) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from identity.platform_admins
                 where user_id = (select auth.uid()) and active and role = any (p_roles))
$$;
revoke all on function identity.is_platform_admin(text[]) from public, anon;
grant execute on function identity.is_platform_admin(text[]) to authenticated;

-- ---------------------------------------------------------------- planos e assinaturas
create table billing.plans (
  id                   text primary key,                 -- starter | business | enterprise
  name                 text not null,
  price_per_employee   numeric(10, 2) not null,
  min_monthly          numeric(10, 2) not null default 0,
  features             jsonb not null default '{}',
  active               boolean not null default true
);
insert into billing.plans (id, name, price_per_employee, min_monthly, features) values
  ('starter', 'Starter', 5.00, 199, '{"escala_5x2": true, "equipes": true, "marketplace": true}'),
  ('business', 'Business', 4.50, 990, '{"escala_5x2": true, "equipes": true, "marketplace": true, "relatorios": true, "api": true, "sso": "opcional"}'),
  ('enterprise', 'Enterprise', 4.00, 4990, '{"escala_5x2": true, "equipes": true, "marketplace": true, "relatorios": true, "api": true, "sso": true, "banco_dedicado": "opcional", "sla": true}');

create table billing.subscriptions (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references platform.tenants (id) on delete cascade,
  plan_id       text not null references billing.plans (id),
  status        text not null default 'trial' check (status in ('trial', 'active', 'past_due', 'cancelled')),
  seats         int not null default 0 check (seats >= 0),        -- funcionários contratados
  price_per_employee numeric(10, 2),                               -- preço negociado (nulo = do plano)
  trial_ends_at date,
  started_at    date not null default current_date,
  cancelled_at  date,
  notes         text,
  created_at    timestamptz not null default now()
);
create unique index one_current_subscription on billing.subscriptions (tenant_id) where status <> 'cancelled';

grant usage on schema billing to authenticated, service_role;
grant select on billing.plans to authenticated;
grant all on all tables in schema billing to service_role;
alter table billing.plans enable row level security;
alter table billing.subscriptions enable row level security;
create policy read_active on billing.plans for select to authenticated using (active or identity.is_platform_admin());
-- A empresa vê a própria assinatura; o backoffice vê e altera todas.
grant select, insert, update on billing.subscriptions to authenticated;
create policy tenant_read on billing.subscriptions for select to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));
create policy admin_all on billing.subscriptions for all to authenticated
  using ((select identity.is_platform_admin(array['owner', 'finance'])))
  with check ((select identity.is_platform_admin(array['owner', 'finance'])));

create trigger audit_subscriptions after insert or update or delete on billing.subscriptions
  for each row execute function audit.capture();

-- Backoffice altera status do tenant (suspender/reativar).
grant update (status, name) on platform.tenants to authenticated;
create policy admin_read on platform.tenants for select to authenticated using ((select identity.is_platform_admin()));
create policy admin_update on platform.tenants for update to authenticated
  using ((select identity.is_platform_admin(array['owner', 'support'])))
  with check ((select identity.is_platform_admin(array['owner', 'support'])));

-- ---------------------------------------------------------------- visões agregadas (sem dados pessoais)
create function platform.admin_tenants()
returns table (tenant_id uuid, name text, slug text, status text, created_at timestamptz,
               companies int, employees int, users int, plan text, subscription_status text, seats int,
               monthly_estimate numeric, opportunities_30d int, gmv_30d numeric)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select t.id, t.name, t.slug, t.status, t.created_at,
         (select count(*)::int from organization.companies c where c.tenant_id = t.id),
         (select count(*)::int from workforce.employees e where e.tenant_id = t.id and e.status <> 'terminated'),
         (select count(*)::int from identity.memberships m where m.tenant_id = t.id and m.active),
         s.plan_id, s.status, s.seats,
         greatest(coalesce(pl.min_monthly, 0),
                  s.seats * coalesce(s.price_per_employee, pl.price_per_employee)),
         (select count(*)::int from marketplace.opportunities o
           where o.tenant_id = t.id and o.created_at > now() - interval '30 days'),
         (select coalesce(sum(g.agreed_rate), 0) from engagements.engagements g
           where g.tenant_id = t.id and g.status = 'completed' and g.created_at > now() - interval '30 days')
  from platform.tenants t
  left join billing.subscriptions s on s.tenant_id = t.id and s.status <> 'cancelled'
  left join billing.plans pl on pl.id = s.plan_id
  order by t.created_at desc;
end $$;

create function platform.admin_overview()
returns table (tenants int, active_tenants int, employees int, professionals int, active_professionals int,
               pending_signups int, open_opportunities int, engagements_30d int, gmv_30d numeric,
               commission_30d numeric, mrr_estimate numeric)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select (select count(*)::int from platform.tenants),
         (select count(*)::int from platform.tenants where status = 'active'),
         (select count(*)::int from workforce.employees where status <> 'terminated'),
         (select count(*)::int from professionals.profiles),
         (select count(*)::int from professionals.profiles where status = 'active'),
         (select count(*)::int from platform.signups where status = 'pending'),
         (select count(*)::int from marketplace.opportunities where status = 'open'),
         (select count(*)::int from engagements.engagements where created_at > now() - interval '30 days'),
         (select coalesce(sum(agreed_rate), 0) from engagements.engagements
           where status = 'completed' and created_at > now() - interval '30 days'),
         (select coalesce(sum(agreed_rate * commission_rate), 0) from engagements.engagements
           where status = 'completed' and created_at > now() - interval '30 days'),
         (select coalesce(sum(greatest(pl.min_monthly, s.seats * coalesce(s.price_per_employee, pl.price_per_employee))), 0)
            from billing.subscriptions s join billing.plans pl on pl.id = s.plan_id where s.status = 'active');
end $$;

create function platform.admin_signups(p_status text default 'pending')
returns table (id uuid, kind text, full_name text, email text, phone text, company text, city text,
               status text, created_at timestamptz)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin(array['owner', 'support']) then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select s.id, s.kind, s.full_name, s.email, s.phone, s.data ->> 'emp', coalesce(s.data ->> 'bairro', s.data ->> 'end'),
         s.status, s.created_at
  from platform.signups s where s.status = p_status order by s.created_at desc limit 500;
end $$;

-- Profissionais (o marketplace é da Tavat): dados de perfil, sem vínculos de emprego.
create function platform.admin_professionals(p_status text default null)
returns table (user_id uuid, full_name text, phone text, city text, state char(2), status text, areas text,
               avg_rating numeric, jobs_done int, created_at timestamptz)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin(array['owner', 'support']) then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select p.user_id, up.full_name, up.phone, p.city, p.state, p.status,
         (select string_agg(a.name, ', ' order by a.name) from professionals.profile_areas pa
            join professionals.areas a on a.id = pa.area_id where pa.user_id = p.user_id),
         r.avg_rating, r.jobs_done, p.created_at
  from professionals.profiles p join identity.user_profiles up on up.user_id = p.user_id
  cross join lateral matching.rating(p.user_id) r
  where p_status is null or p.status = p_status
  order by p.created_at desc limit 500;
end $$;

create function platform.admin_set_professional_status(p_user uuid, p_status text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin(array['owner', 'support']) then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  if p_status not in ('active', 'paused', 'blocked') then raise exception 'Status inválido'; end if;
  update professionals.profiles set status = p_status where user_id = p_user;
  insert into audit.events (tenant_id, actor_id, action, entity, entity_id, new_data)
  values ('00000000-0000-0000-0000-000000000000', (select auth.uid()), 'PROFESSIONAL_STATUS',
          'professionals.profiles', p_user, jsonb_build_object('status', p_status));
end $$;

revoke all on function platform.admin_tenants(), platform.admin_overview(), platform.admin_signups(text),
  platform.admin_professionals(text), platform.admin_set_professional_status(uuid, text) from public, anon;
grant execute on function platform.admin_tenants(), platform.admin_overview(), platform.admin_signups(text),
  platform.admin_professionals(text), platform.admin_set_professional_status(uuid, text) to authenticated;
