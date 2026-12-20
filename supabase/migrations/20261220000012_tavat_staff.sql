-- Fase 1: equipe Tavat com papéis de TI, comercial e experiência do cliente, carteira e funil das empresas.
--
-- Papéis da equipe. `legacy_groups` diz a quais grupos antigos (owner / support / finance) cada papel
-- pertence: as regras do banco que já existem continuam valendo sem reescrever cada função.
-- O que cada papel pode fazer em detalhe é decidido na API (app/staff.py), que é quem expõe as ações.

create table identity.platform_roles (
  role           text primary key,
  label          text not null,
  description    text not null,
  legacy_groups  text[] not null default '{}',
  sort           int not null default 100
);
insert into identity.platform_roles (role, label, description, legacy_groups, sort) values
  ('owner',           'Owner',                    'Tudo, inclusive a equipe Tavat e o financeiro', '{owner}', 10),
  ('it',              'TI / Plataforma',          'Configurações, integrações, pedidos e saúde do sistema. Sem financeiro', '{}', 20),
  ('account_manager', 'Gerente de conta',         'Sua carteira de empresas: plano, uso, prorrogar demonstração', '{support,finance}', 30),
  ('sales',           'Vendedor',                 'Cria demonstrações e POCs, acompanha cadastros e o funil', '{support}', 40),
  ('cs',              'Experiência do cliente',   'Ajuda empresas e profissionais, cadastros, bloqueios, pedidos', '{support}', 50),
  ('verification',    'Verificação',              'Analisa documentos de empresas e profissionais', '{}', 60),
  ('finance',         'Financeiro',               'Planos, assinaturas, faturas e comissões', '{finance}', 70),
  ('readonly',        'Leitura',                  'Vê painéis e relatórios, sem alterar nada', '{}', 80);
alter table identity.platform_roles enable row level security;
grant select on identity.platform_roles to authenticated;
create policy staff_read on identity.platform_roles for select to authenticated using (true);

-- O antigo "support" vira Experiência do cliente.
alter table identity.platform_admins drop constraint platform_admins_role_check;
update identity.platform_admins set role = 'cs' where role = 'support';
alter table identity.platform_admins
  add constraint platform_admins_role_fk foreign key (role) references identity.platform_roles (role),
  add column invited_by uuid references auth.users (id) on delete set null,
  add column updated_at timestamptz not null default now();

-- p_roles = grupos antigos ou papéis; nulo = qualquer pessoa ativa da equipe.
create or replace function identity.is_platform_admin(p_roles text[] default null) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from identity.platform_admins a join identity.platform_roles r on r.role = a.role
                 where a.user_id = (select auth.uid()) and a.active
                   and (p_roles is null or a.role = any (p_roles) or r.legacy_groups && p_roles))
$$;

create function identity.platform_role() returns text
language sql stable security definer set search_path = '' as $$
  select role from identity.platform_admins where user_id = (select auth.uid()) and active
$$;
revoke all on function identity.platform_role() from public, anon;
grant execute on function identity.platform_role() to authenticated;

create trigger audit_platform_admins after insert or update or delete on identity.platform_admins
  for each row execute function audit.capture();

-- ---------------------------------------------------------------- carteira e funil
alter table platform.tenants
  add column account_manager_id uuid references identity.user_profiles (user_id) on delete set null,
  add column sales_stage text not null default 'demo'
    check (sales_stage in ('lead', 'demo', 'poc', 'proposal', 'customer', 'lost')),
  add column lead_source text check (length(lead_source) <= 60),
  add column lost_reason text check (length(lost_reason) <= 300),
  add column stage_changed_at timestamptz not null default now();

update platform.tenants t set sales_stage = case p.kind when 'poc' then 'poc' when 'trial' then 'demo' else 'customer' end
from billing.subscriptions s join billing.plans p on p.id = s.plan_id
where s.tenant_id = t.id and s.status <> 'cancelled';

create index on platform.tenants (account_manager_id);

drop function platform.admin_tenants();
create function platform.admin_tenants()
returns table (tenant_id uuid, name text, slug text, status text, created_at timestamptz,
               companies int, employees int, users int, plan text, plan_name text, subscription_status text, seats int,
               max_employees int, ends_at timestamptz, monthly_estimate numeric, opportunities_30d int, gmv_30d numeric,
               account_manager_id uuid, account_manager_name text, sales_stage text, lead_source text, lost_reason text,
               stage_changed_at timestamptz)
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
           where g.tenant_id = t.id and g.status = 'completed' and g.created_at > now() - interval '30 days'),
         t.account_manager_id, am.full_name, t.sales_stage, t.lead_source, t.lost_reason, t.stage_changed_at
  from platform.tenants t
  left join billing.subscriptions s on s.tenant_id = t.id and s.status <> 'cancelled'
  left join billing.plans pl on pl.id = s.plan_id
  left join identity.user_profiles am on am.user_id = t.account_manager_id
  order by t.created_at desc;
end $$;
revoke all on function platform.admin_tenants() from public, anon;
grant execute on function platform.admin_tenants() to authenticated;

drop function platform.admin_staff();
create function platform.admin_staff()
returns table (user_id uuid, full_name text, email text, role text, role_label text, active boolean,
               created_at timestamptz, last_sign_in_at timestamptz, accounts int)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select pa.user_id, p.full_name, p.email, pa.role, r.label, pa.active, pa.created_at, u.last_sign_in_at,
         (select count(*)::int from platform.tenants t where t.account_manager_id = pa.user_id)
  from identity.platform_admins pa
  join identity.user_profiles p on p.user_id = pa.user_id
  join identity.platform_roles r on r.role = pa.role
  left join auth.users u on u.id = pa.user_id
  order by pa.active desc, r.sort, p.full_name;
end $$;
revoke all on function platform.admin_staff() from public, anon;
grant execute on function platform.admin_staff() to authenticated;

-- ---------------------------------------------------------------- códigos ligados à conta
-- Além de colaborador (RH) e cadastro (landing), o código pode apontar para uma conta que já existe:
-- convite da equipe Tavat e "esqueci a senha".
alter table identity.activation_codes
  add column user_id uuid references auth.users (id) on delete cascade,
  add column purpose text not null default 'activation' check (purpose in ('activation', 'invite', 'reset')),
  drop constraint activation_target,
  add constraint activation_target check (num_nonnulls(employee_id, signup_id, user_id) = 1);
create index on identity.activation_codes (user_id) where used_at is null;
