-- Backoffice: atividade recente, vagas do marketplace e equipe Tavat.
-- Mesma regra da migração 6: a equipe Tavat vê agregados, nunca dados pessoais dos colaboradores.
-- A atividade agrupa eventos do audit por empresa, tipo e minuto e devolve só o que aconteceu
-- (ex.: "43 colaboradores cadastrados"), sem nomes, CPFs ou conteúdo dos registros.
-- O nome de quem agiu só aparece quando é alguém da própria equipe Tavat.

create function platform.admin_activity(p_limit int default 30, p_tenant uuid default null)
returns table (at timestamptz, tenant_id uuid, tenant_name text, entity text, action text, n int,
               detail text, tavat_actor text)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  with ev as (
    select e.*,
           date_trunc('minute', e.created_at) as minute,
           case
             when e.entity = 'scheduling.schedule_versions' and e.action = 'UPDATE'
               then 'STATUS_' || coalesce(e.new_data ->> 'status', '')
             when e.entity = 'billing.subscriptions'
               then e.action || '_' || coalesce(e.new_data ->> 'status', '')
             else e.action
           end as kind
    from audit.events e
    where (p_tenant is null or e.tenant_id = p_tenant)
      and e.created_at > now() - interval '90 days'
      and e.entity in ('workforce.employees', 'scheduling.schedule_versions', 'marketplace.opportunities',
                       'marketplace.applications', 'engagements.engagements', 'billing.subscriptions',
                       'platform.tenants', 'identity.memberships', 'scheduling.transfers', 'organization.branches',
                       'organization.teams', 'workforce.absences')
      and not (e.entity = 'scheduling.schedule_versions' and e.action = 'UPDATE'
               and e.old_data ->> 'status' is not distinct from e.new_data ->> 'status')
      and not (e.entity = 'workforce.employees' and e.action = 'UPDATE')
  )
  select max(ev.created_at), ev.tenant_id, t.name, ev.entity, ev.kind, count(*)::int,
         -- detalhe sem dado pessoal: título da vaga, plano da assinatura, origem do rascunho
         max(case
               when ev.entity = 'marketplace.opportunities' then ev.new_data ->> 'title'
               when ev.entity = 'billing.subscriptions' then ev.new_data ->> 'plan_id'
               when ev.entity = 'scheduling.schedule_versions' then ev.new_data ->> 'source'
             end),
         max(p.full_name) filter (where pa.user_id is not null)
  from ev
  left join platform.tenants t on t.id = ev.tenant_id
  left join identity.platform_admins pa on pa.user_id = ev.actor_id
  left join identity.user_profiles p on p.user_id = pa.user_id
  group by ev.tenant_id, t.name, ev.entity, ev.kind, ev.minute
  order by max(ev.created_at) desc
  limit least(greatest(p_limit, 1), 200);
end $$;

create function platform.admin_opportunities(p_status text default null)
returns table (id uuid, tenant_id uuid, tenant_name text, title text, area text, work_date date,
               start_time time, end_time time, slots int, daily_rate numeric, city text, state text,
               status text, source text, applicants int, accepted int, created_at timestamptz)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select o.id, o.tenant_id, t.name, o.title, a.name, o.work_date, o.start_time, o.end_time, o.slots::int,
         o.daily_rate, o.city, o.state::text, o.status, o.source,
         (select count(*)::int from marketplace.applications ap where ap.opportunity_id = o.id and ap.status <> 'withdrawn'),
         (select count(*)::int from marketplace.applications ap where ap.opportunity_id = o.id and ap.status = 'accepted')
  , o.created_at
  from marketplace.opportunities o
  join platform.tenants t on t.id = o.tenant_id
  join professionals.areas a on a.id = o.area_id
  where p_status is null or o.status = p_status
  order by (o.status = 'open') desc, o.work_date, o.created_at desc
  limit 500;
end $$;

create function platform.admin_staff()
returns table (user_id uuid, full_name text, email text, role text, active boolean, created_at timestamptz)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select pa.user_id, p.full_name, p.email, pa.role, pa.active, pa.created_at
  from identity.platform_admins pa join identity.user_profiles p on p.user_id = pa.user_id
  order by pa.active desc, p.full_name;
end $$;

revoke all on function platform.admin_activity(int, uuid), platform.admin_opportunities(text), platform.admin_staff()
  from public, anon;
grant execute on function platform.admin_activity(int, uuid), platform.admin_opportunities(text), platform.admin_staff()
  to authenticated;
