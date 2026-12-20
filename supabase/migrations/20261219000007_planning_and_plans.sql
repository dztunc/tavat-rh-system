-- 1) Planejamento da loja na 5x2 (cenários) e remanejamento interno.
-- 2) Planos de assinatura configuráveis pelo backoffice: demonstração, POC, pagos e "fale com a gente".

-- ---------------------------------------------------------------- função da equipe
-- Equipes da mesma função (ex.: "vendas") podem ceder gente umas às outras no remanejamento.
alter table organization.teams add column if not exists job_role text check (job_role ~ '^[a-z0-9_-]{2,40}$');

-- ---------------------------------------------------------------- planos (cenários) salvos
create table scheduling.plans (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references platform.tenants (id) on delete cascade,
  branch_id    uuid not null,
  period_start date not null,
  period_end   date not null check (period_end >= period_start and period_end - period_start <= 62),
  params       jsonb not null,
  result       jsonb not null,
  status       text not null default 'simulated' check (status in ('simulated', 'applied')),
  created_by   uuid references auth.users (id) on delete set null,
  created_at   timestamptz not null default now(),
  applied_at   timestamptz,
  unique (tenant_id, id),
  foreign key (tenant_id, branch_id) references organization.branches (tenant_id, id) on delete cascade
);
create index on scheduling.plans (tenant_id, branch_id, created_at desc);

-- Remanejamento: num dia em que trabalharia de qualquer jeito, a pessoa atende em outra equipe/loja.
-- Não cria dia extra de trabalho, então não fere a 5x2.
create table scheduling.transfers (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references platform.tenants (id) on delete cascade,
  employee_id   uuid not null,
  from_team_id  uuid,
  to_team_id    uuid not null,
  work_date     date not null,
  plan_id       uuid references scheduling.plans (id) on delete set null,
  status        text not null default 'planned' check (status in ('planned', 'cancelled')),
  created_by    uuid references auth.users (id) on delete set null,
  created_at    timestamptz not null default now(),
  unique (employee_id, work_date),
  foreign key (tenant_id, employee_id) references workforce.employees (tenant_id, id) on delete cascade,
  foreign key (tenant_id, to_team_id) references organization.teams (tenant_id, id) on delete cascade
);

grant select, insert, update, delete on scheduling.plans, scheduling.transfers to authenticated;
grant all on scheduling.plans, scheduling.transfers to service_role;
alter table scheduling.plans enable row level security;
alter table scheduling.transfers enable row level security;
create policy hr_all on scheduling.plans for all to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])))
  with check ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));
create policy hr_all on scheduling.transfers for all to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])))
  with check ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));
create policy self_read on scheduling.transfers for select to authenticated
  using ((select workforce.is_self(tenant_id, employee_id)));
create trigger audit_transfers after insert or update or delete on scheduling.transfers
  for each row execute function audit.capture();

-- ---------------------------------------------------------------- planos de assinatura
alter table billing.plans
  add column if not exists kind text not null default 'paid' check (kind in ('trial', 'poc', 'paid', 'enterprise')),
  add column if not exists description text,
  add column if not exists max_employees int check (max_employees > 0),      -- nulo = sem limite
  add column if not exists duration_hours int check (duration_hours > 0),    -- demonstração/POC: validade
  add column if not exists contact_sales boolean not null default false,     -- "fale com a gente"
  add column if not exists public boolean not null default true,            -- aparece para clientes
  add column if not exists sort smallint not null default 100,
  add column if not exists created_at timestamptz not null default now();
alter table billing.plans alter column price_per_employee drop not null;
alter table billing.plans add constraint plan_id_format check (id ~ '^[a-z0-9-]{2,40}$');

alter table billing.subscriptions add column if not exists ends_at timestamptz;   -- fim da demonstração/POC

-- Cinco planos de exemplo (editáveis no backoffice).
update billing.plans set name = 'Essencial', kind = 'paid', sort = 30, max_employees = 50,
  description = 'Para uma loja: escala 5x2 automática, ciência dos colaboradores e vagas no marketplace.',
  features = '{"escala": true, "planejamento": true, "marketplace": true, "assistente_ia": false, "relatorios": false, "api": false, "sso": false, "suporte": "e-mail"}'
  where id = 'starter';
update billing.plans set name = 'Profissional', kind = 'paid', sort = 40, max_employees = 500,
  description = 'Para redes com várias lojas: planejamento de cenários, assistente de escalas com IA e remanejamento entre lojas.',
  features = '{"escala": true, "planejamento": true, "marketplace": true, "assistente_ia": true, "relatorios": true, "api": true, "sso": false, "suporte": "WhatsApp em horário comercial"}'
  where id = 'business';
update billing.plans set name = 'Rede', kind = 'enterprise', sort = 50, max_employees = null, contact_sales = true,
  price_per_employee = null, min_monthly = 0,
  description = 'Grandes operações: sem limite de pessoas, SSO, API, banco dedicado opcional e SLA. Preço sob consulta.',
  features = '{"escala": true, "planejamento": true, "marketplace": true, "assistente_ia": true, "relatorios": true, "api": true, "sso": true, "banco_dedicado": "opcional", "sla": true, "suporte": "gerente de conta"}'
  where id = 'enterprise';
insert into billing.plans (id, name, kind, price_per_employee, min_monthly, max_employees, duration_hours, sort, description, features) values
  ('demo-48h', 'Demonstração 48h', 'trial', 0, 0, 20, 48, 10,
   'Teste grátis por 48 horas com até 20 pessoas. Para mais, fale com a gente.',
   '{"escala": true, "planejamento": true, "marketplace": true, "assistente_ia": true, "relatorios": false, "api": false, "sso": false, "suporte": "chat"}'),
  ('poc-30d', 'POC 30 dias', 'poc', 0, 0, 200, 720, 20,
   'Prova de conceito acompanhada pela Tavat: uma operação real por 30 dias, até 200 pessoas.',
   '{"escala": true, "planejamento": true, "marketplace": true, "assistente_ia": true, "relatorios": true, "api": true, "sso": false, "suporte": "consultor dedicado"}');
update billing.plans set public = false where id = 'poc-30d';   -- POC só é criada pela Tavat

-- Situação do tenant: plano, limite, validade e uso (usado pela API para bloquear o que o plano não permite).
create function billing.entitlements(p_tenant uuid)
returns table (plan_id text, plan_name text, kind text, status text, max_employees int, employees int,
               ends_at timestamptz, expired boolean, features jsonb, contact_sales boolean)
language sql stable security definer set search_path = '' as $$
  select p.id, p.name, p.kind, s.status, p.max_employees,
         (select count(*)::int from workforce.employees e where e.tenant_id = p_tenant and e.status <> 'terminated'),
         s.ends_at,
         (s.status = 'cancelled' or (s.ends_at is not null and s.ends_at < now())),
         p.features, p.contact_sales
  from billing.subscriptions s join billing.plans p on p.id = s.plan_id
  where s.tenant_id = p_tenant and s.status <> 'cancelled'
  order by s.created_at desc limit 1
$$;
revoke all on function billing.entitlements(uuid) from public, anon;
grant execute on function billing.entitlements(uuid) to authenticated, service_role;

-- Limite de pessoas do plano, garantido no banco (vale para CSV, API e qualquer outro caminho).
create function billing.enforce_employee_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_max int; v_count int; v_expired boolean;
begin
  -- Reimportação (upsert) de quem já existe não conta como pessoa nova.
  if exists (select 1 from workforce.employees where tenant_id = new.tenant_id and cpf = new.cpf) then
    return new;
  end if;
  select max_employees, employees, expired into v_max, v_count, v_expired from billing.entitlements(new.tenant_id);
  if v_expired then
    raise exception 'O período de teste desta empresa terminou. Fale com a Tavat para continuar.'
      using errcode = 'check_violation';
  end if;
  if v_max is not null and v_count >= v_max then
    raise exception 'O plano permite até % pessoas. Fale com a Tavat para ampliar.', v_max
      using errcode = 'check_violation';
  end if;
  return new;
end $$;
create trigger employees_plan_limit before insert on workforce.employees
  for each row execute function billing.enforce_employee_limit();

-- Backoffice (owner/finance) cria e edita planos.
grant insert, update on billing.plans to authenticated;
create policy admin_write on billing.plans for insert to authenticated
  with check ((select identity.is_platform_admin(array['owner', 'finance'])));
create policy admin_update on billing.plans for update to authenticated
  using ((select identity.is_platform_admin(array['owner', 'finance'])))
  with check ((select identity.is_platform_admin(array['owner', 'finance'])));
-- Planos públicos aparecem para visitantes (página de preços / cadastro).
grant usage on schema billing to anon;
grant select on billing.plans to anon;
create policy public_read on billing.plans for select to anon using (active and public);

-- Visão do backoffice: inclui validade da assinatura.
drop function platform.admin_tenants();
create function platform.admin_tenants()
returns table (tenant_id uuid, name text, slug text, status text, created_at timestamptz,
               companies int, employees int, users int, plan text, plan_name text, subscription_status text, seats int,
               max_employees int, ends_at timestamptz, monthly_estimate numeric, opportunities_30d int, gmv_30d numeric)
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
         s.plan_id, pl.name, s.status, s.seats, pl.max_employees, s.ends_at,
         case when pl.price_per_employee is null then null
              else greatest(coalesce(pl.min_monthly, 0), s.seats * coalesce(s.price_per_employee, pl.price_per_employee)) end,
         (select count(*)::int from marketplace.opportunities o
           where o.tenant_id = t.id and o.created_at > now() - interval '30 days'),
         (select coalesce(sum(g.agreed_rate), 0) from engagements.engagements g
           where g.tenant_id = t.id and g.status = 'completed' and g.created_at > now() - interval '30 days')
  from platform.tenants t
  left join billing.subscriptions s on s.tenant_id = t.id and s.status <> 'cancelled'
  left join billing.plans pl on pl.id = s.plan_id
  order by t.created_at desc;
end $$;
revoke all on function platform.admin_tenants() from public, anon;
grant execute on function platform.admin_tenants() to authenticated;
