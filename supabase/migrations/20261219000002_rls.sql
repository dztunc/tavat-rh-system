-- Isolamento entre empresas (plano, seção 9): RBAC + escopo de equipe + RLS.
-- O backend (FastAPI) executa as consultas dos usuários como o papel `authenticated`
-- com as claims do JWT validadas, então estas políticas valem também para a API.

-- ---------------------------------------------------------------- helpers
-- security definer: leem memberships sem disparar RLS (evita recursão) e são estáveis por consulta.
create function identity.has_role(p_tenant uuid, p_roles text[]) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from identity.memberships m
    where m.tenant_id = p_tenant and m.user_id = (select auth.uid())
      and m.active and m.role = any (p_roles)
  )
$$;

create function identity.is_member(p_tenant uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from identity.memberships m
    where m.tenant_id = p_tenant and m.user_id = (select auth.uid()) and m.active
  )
$$;

create function identity.manages_team(p_tenant uuid, p_team uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1
    from identity.management_scopes s
    join identity.memberships m on m.tenant_id = s.tenant_id and m.id = s.membership_id
    where s.tenant_id = p_tenant and s.team_id = p_team
      and m.user_id = (select auth.uid()) and m.active and m.role = 'manager'
  )
$$;

revoke all on function identity.has_role(uuid, text[]), identity.is_member(uuid), identity.manages_team(uuid, uuid) from public, anon;
grant execute on function identity.has_role(uuid, text[]), identity.is_member(uuid), identity.manages_team(uuid, uuid) to authenticated;

-- ---------------------------------------------------------------- grants
-- anon não acessa nada. authenticated acessa tabelas, filtradas por RLS.
grant usage on schema platform, identity, organization, workforce, audit to authenticated, service_role;

grant select on platform.tenants to authenticated;
grant select on identity.user_profiles, identity.memberships, identity.management_scopes to authenticated;
grant select, insert, update, delete on organization.companies, organization.branches,
  organization.departments, organization.teams to authenticated;
grant select, insert, update, delete on workforce.employees to authenticated;
grant select on audit.events to authenticated;
-- activation_codes: só o backend, por caminho privilegiado.

grant all on all tables in schema platform, identity, organization, workforce, audit to service_role;
grant usage on all sequences in schema audit to service_role;

-- ---------------------------------------------------------------- RLS
alter table platform.tenants             enable row level security;
alter table identity.user_profiles       enable row level security;
alter table identity.memberships         enable row level security;
alter table identity.management_scopes   enable row level security;
alter table identity.activation_codes    enable row level security;
alter table organization.companies       enable row level security;
alter table organization.branches        enable row level security;
alter table organization.departments     enable row level security;
alter table organization.teams           enable row level security;
alter table workforce.employees          enable row level security;
alter table audit.events                 enable row level security;

create policy tenants_member_read on platform.tenants
  for select to authenticated using ((select identity.is_member(id)));

create policy profiles_self_read on identity.user_profiles
  for select to authenticated using (user_id = (select auth.uid()));

create policy memberships_read on identity.memberships
  for select to authenticated
  using (user_id = (select auth.uid()) or (select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));

create policy scopes_read on identity.management_scopes
  for select to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr']))
         or exists (select 1 from identity.memberships m
                    where m.tenant_id = management_scopes.tenant_id and m.id = management_scopes.membership_id
                      and m.user_id = (select auth.uid())));

-- Estrutura organizacional: membros leem; RH e admin escrevem.
do $$
declare t text;
begin
  foreach t in array array['organization.companies', 'organization.branches', 'organization.departments', 'organization.teams'] loop
    execute format('create policy member_read on %s for select to authenticated using ((select identity.is_member(tenant_id)))', t);
    execute format('create policy hr_insert on %s for insert to authenticated with check ((select identity.has_role(tenant_id, array[''tenant_admin'', ''hr''])))', t);
    execute format('create policy hr_update on %s for update to authenticated using ((select identity.has_role(tenant_id, array[''tenant_admin'', ''hr'']))) with check ((select identity.has_role(tenant_id, array[''tenant_admin'', ''hr''])))', t);
    execute format('create policy hr_delete on %s for delete to authenticated using ((select identity.has_role(tenant_id, array[''tenant_admin'', ''hr''])))', t);
  end loop;
end $$;

-- Colaboradores: RH vê todos do tenant, gerente vê as equipes que gerencia, colaborador vê a si.
create policy employees_read on workforce.employees
  for select to authenticated
  using (
    user_id = (select auth.uid())
    or (select identity.has_role(tenant_id, array['tenant_admin', 'hr']))
    or (team_id is not null and (select identity.manages_team(tenant_id, team_id)))
  );
create policy employees_hr_insert on workforce.employees
  for insert to authenticated with check ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));
create policy employees_hr_update on workforce.employees
  for update to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])))
  with check ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));
create policy employees_hr_delete on workforce.employees
  for delete to authenticated using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));

create policy audit_admin_read on audit.events
  for select to authenticated using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));
