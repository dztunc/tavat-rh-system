-- Fase 0: o feed do profissional só mostra vagas de empresa com plano válido.
-- Publicar e contratar já exigem plano (API); sem este filtro, as vagas abertas de uma demonstração
-- vencida continuariam no feed e a candidatura nunca seria aceita.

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
    and not coalesce((select e.expired from billing.entitlements(o.tenant_id) e), false)
    and coalesce((select (e.features ->> 'marketplace')::boolean from billing.entitlements(o.tenant_id) e), true)
  order by o.work_date, 12 nulls last
  limit p_limit
$$;
