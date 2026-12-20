-- Fase 0: empresa suspensa deixa de usar o sistema de verdade.
-- Antes, status = 'suspended' só escondia a empresa da lista de /me; as regras de acesso não olhavam para ele.
--
-- 1. As funções de papel (has_role, is_member, manages_team) exigem empresa ativa. Elas sustentam todas as
--    políticas de RH, gerente e marketplace e as funções security definer que conferem permissão.
-- 2. Uma política restritiva por tabela da empresa fecha também os acessos "a si mesmo" (colaborador lendo
--    a própria escala, a própria ciência, o próprio vínculo).
-- 3. O histórico do profissional (candidaturas, trabalhos, avaliações) continua visível para ele; só não
--    entra candidatura nova em empresa suspensa, e o feed não mostra as vagas dela.

create function platform.tenant_active(p_tenant uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from platform.tenants t where t.id = p_tenant and t.status = 'active')
$$;
revoke all on function platform.tenant_active(uuid) from public, anon;
grant execute on function platform.tenant_active(uuid) to authenticated, service_role;

-- ---------------------------------------------------------------- funções de papel
create or replace function identity.has_role(p_tenant uuid, p_roles text[]) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from identity.memberships m
    join platform.tenants t on t.id = m.tenant_id and t.status = 'active'
    where m.tenant_id = p_tenant and m.user_id = (select auth.uid())
      and m.active and m.role = any (p_roles)
  )
$$;

create or replace function identity.is_member(p_tenant uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from identity.memberships m
    join platform.tenants t on t.id = m.tenant_id and t.status = 'active'
    where m.tenant_id = p_tenant and m.user_id = (select auth.uid()) and m.active
  )
$$;

create or replace function identity.manages_team(p_tenant uuid, p_team uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1
    from identity.management_scopes s
    join identity.memberships m on m.tenant_id = s.tenant_id and m.id = s.membership_id
    join platform.tenants t on t.id = s.tenant_id and t.status = 'active'
    where s.tenant_id = p_tenant and s.team_id = p_team
      and m.user_id = (select auth.uid()) and m.active and m.role = 'manager'
  )
$$;

-- ---------------------------------------------------------------- política restritiva por tabela
-- Restritiva = soma-se (AND) às políticas que já existem: nenhuma delas libera linha de empresa suspensa.
do $$
declare t text;
begin
  foreach t in array array[
    'audit.events', 'billing.subscriptions', 'identity.management_scopes', 'identity.memberships',
    'marketplace.opportunities', 'organization.branches', 'organization.companies', 'organization.departments',
    'organization.teams', 'scheduling.acknowledgements', 'scheduling.assignments', 'scheduling.coverage_requirements',
    'scheduling.plans', 'scheduling.schedule_versions', 'scheduling.schedules', 'scheduling.shift_templates',
    'scheduling.team_settings', 'scheduling.transfers', 'workforce.absences', 'workforce.employees'
  ] loop
    execute format(
      'create policy tenant_active on %s as restrictive for all to authenticated
         using ((select platform.tenant_active(tenant_id))) with check ((select platform.tenant_active(tenant_id)))', t);
  end loop;
end $$;

-- Profissional: lê o próprio histórico mesmo com a empresa suspensa; a empresa suspensa não lê nem escreve.
create policy tenant_active on marketplace.applications as restrictive for all to authenticated
  using (professional_id = (select auth.uid()) or (select platform.tenant_active(tenant_id)))
  with check ((select platform.tenant_active(tenant_id)));
create policy tenant_active on engagements.engagements as restrictive for all to authenticated
  using (professional_id = (select auth.uid()) or (select platform.tenant_active(tenant_id)))
  with check ((select platform.tenant_active(tenant_id)));
create policy tenant_active on reputation.reviews as restrictive for insert to authenticated
  with check ((select platform.tenant_active(tenant_id)));

-- ---------------------------------------------------------------- funções security definer do profissional
-- (security definer ignora RLS: o filtro precisa estar na própria função)
create or replace function matching.feed(p_limit int default 50)
returns table (opportunity_id uuid, company text, title text, description text, area text, work_date date,
               start_time time, end_time time, daily_rate numeric, city text, state char(2),
               distance_km numeric, slots_left int, application_status text)
language sql stable security definer set search_path = '' as $$
  select o.id, coalesce(c.trade_name, t.name), o.title, o.description, ar.name, o.work_date, o.start_time, o.end_time,
         o.daily_rate, o.city, o.state,
         round((extensions.st_distance(p.location, o.location) / 1000)::numeric, 1),
         o.slots - (select count(*)::int from engagements.engagements g
                    where g.opportunity_id = o.id and g.status <> 'cancelled'),
         (select a.status from marketplace.applications a where a.opportunity_id = o.id and a.professional_id = p.user_id)
  from professionals.profiles p
  join marketplace.opportunities o on o.status = 'open' and o.work_date >= current_date
  join professionals.areas ar on ar.id = o.area_id
  join platform.tenants t on t.id = o.tenant_id and t.status = 'active'
  left join lateral (select trade_name from organization.companies c where c.tenant_id = o.tenant_id
                     order by created_at limit 1) c on true
  where p.user_id = (select auth.uid()) and p.status = 'active'
    and exists (select 1 from professionals.profile_areas pa where pa.user_id = p.user_id and pa.area_id = o.area_id)
    and (o.location is null or p.location is null
         or extensions.st_dwithin(p.location, o.location, coalesce(p.max_distance_km, 15) * 1000))
    and not marketplace.is_employee_of(o.tenant_id)
  order by o.work_date, 12 nulls last
  limit p_limit
$$;

-- Candidatura: também recusa empresa suspensa (o gatilho roda como definer, antes da RLS).
create or replace function marketplace.check_application() returns trigger
language plpgsql security definer set search_path = '' as $$
declare o record;
begin
  select * into o from marketplace.opportunities where id = new.opportunity_id;
  if tg_op = 'INSERT' then
    if o.status <> 'open' or o.work_date < current_date or not platform.tenant_active(o.tenant_id) then
      raise exception 'Vaga não está aberta' using errcode = 'check_violation';
    end if;
    if exists (select 1 from workforce.employees e
               join identity.user_profiles p on p.cpf = e.cpf
               where e.tenant_id = o.tenant_id and e.status <> 'terminated' and p.user_id = new.professional_id) then
      raise exception 'Você tem vínculo de emprego com esta empresa e não pode atuar como freela nela'
        using errcode = 'check_violation';
    end if;
  end if;
  return new;
end $$;
