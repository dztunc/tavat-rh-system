-- Limites de recorrência do anexo (docs/modelo-intermediacao-anexo-respostas.md, 2.2): cinco janelas no lugar de
-- "8 por mês". Nenhum número vem da lei: são analogia (LC 150, Lei 6.019) e prudência, e ficam configuráveis.
--   * até 2 trabalhos por semana com a mesma empresa (espelha a LC 150);
--   * até 6 em qualquer janela de 30 dias e até 18 em qualquer janela de 90 dias;
--   * até 3 semanas seguidas (depois, uma semana de pausa);
--   * no máximo 3 vezes seguidas no mesmo dia da semana e horário ("todo sábado" é o caso clássico de vínculo).
-- Aviso à empresa a partir de 80% de qualquer limite; bloqueio de oferta, candidatura e aceite acima de 100%.
-- Quando existir a reserva paga, ela também entra nesta conta.

alter table marketplace.rules
  add column max_jobs_week        int not null default 2  check (max_jobs_week between 1 and 7),
  add column max_jobs_30d         int not null default 6  check (max_jobs_30d between 1 and 30),
  add column max_jobs_90d         int not null default 18 check (max_jobs_90d between 1 and 90),
  add column max_same_slot_streak int not null default 3  check (max_same_slot_streak between 1 and 52),
  add column warn_ratio           numeric(3, 2) not null default 0.80 check (warn_ratio > 0 and warn_ratio <= 1);
alter table marketplace.rules drop column max_jobs_month, drop column warn_before;

drop function marketplace.recurrence_block(uuid, uuid, date);
drop function marketplace.recurrence(uuid, uuid, date);

-- Contagens já incluindo um trabalho hipotético na data e horário pedidos. Para as janelas de 30 e 90 dias vale a
-- pior janela que contém a data (máximo entre todas as janelas que passam por ela).
create function marketplace.recurrence(p_pro uuid, p_tenant uuid, p_date date, p_start time default null)
returns table (week_jobs int, jobs_30d int, jobs_90d int, week_streak int, slot_streak int)
language plpgsql stable security definer set search_path = '' as $$
declare
  days date[];
  slots date[];
  weeks date[];
  target date := date_trunc('week', p_date)::date;
  ws int := 1;
  ss int := 1;
  k int;
begin
  select coalesce(array_agg(o.work_date), '{}'),
         coalesce(array_agg(o.work_date) filter (where p_start is not null and o.start_time = p_start), '{}'),
         coalesce(array_agg(distinct date_trunc('week', o.work_date)::date), '{}')
    into days, slots, weeks
    from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
   where g.professional_id = p_pro and g.tenant_id = p_tenant and g.status <> 'cancelled';

  k := 1; while (target - 7 * k) = any(weeks) loop ws := ws + 1; k := k + 1; end loop;
  k := 1; while (target + 7 * k) = any(weeks) loop ws := ws + 1; k := k + 1; end loop;
  if p_start is not null then
    k := 1; while (p_date - 7 * k) = any(slots) loop ss := ss + 1; k := k + 1; end loop;
    k := 1; while (p_date + 7 * k) = any(slots) loop ss := ss + 1; k := k + 1; end loop;
  end if;

  return query select
    1 + (select count(*)::int from unnest(days) d where date_trunc('week', d)::date = target),
    1 + (select coalesce(max(c), 0)::int from (
           select (select count(*) from unnest(days) d where d between g::date and g::date + 29) c
             from generate_series((p_date - 29)::timestamp, p_date::timestamp, interval '1 day') g) w),
    1 + (select coalesce(max(c), 0)::int from (
           select (select count(*) from unnest(days) d where d between g::date and g::date + 89) c
             from generate_series((p_date - 89)::timestamp, p_date::timestamp, interval '1 day') g) w),
    ws,
    ss;
end $$;

-- Mensagem de bloqueio (null = pode). A ordem é da regra mais curta para a mais longa.
create function marketplace.recurrence_block(p_pro uuid, p_tenant uuid, p_date date, p_start time default null)
returns text
language sql stable security definer set search_path = '' as $$
  select case
    when r.week_jobs > l.max_jobs_week then
      format('Você já tem %s trabalhos com esta empresa nesta semana. Para o trabalho continuar eventual, o limite '
             'é %s por semana com a mesma empresa.', r.week_jobs - 1, l.max_jobs_week)
    when r.slot_streak > l.max_same_slot_streak then
      format('Você já trabalhou com esta empresa %s semanas seguidas neste mesmo dia e horário. Para o trabalho '
             'continuar eventual, o limite é %s vezes seguidas.', r.slot_streak - 1, l.max_same_slot_streak)
    when r.week_streak > l.max_consecutive_weeks then
      format('Você já trabalhou com esta empresa %s semanas seguidas. Para o trabalho continuar eventual, o limite '
             'é %s; depois de uma semana de intervalo, as vagas dela voltam.', r.week_streak - 1, l.max_consecutive_weeks)
    when r.jobs_30d > l.max_jobs_30d then
      format('Você chegou a %s trabalhos com esta empresa em 30 dias. Para o trabalho continuar eventual, o limite '
             'é %s em 30 dias.', r.jobs_30d - 1, l.max_jobs_30d)
    when r.jobs_90d > l.max_jobs_90d then
      format('Você chegou a %s trabalhos com esta empresa em 90 dias. Para o trabalho continuar eventual, o limite '
             'é %s em 90 dias.', r.jobs_90d - 1, l.max_jobs_90d)
  end
  from marketplace.recurrence(p_pro, p_tenant, p_date, p_start) r cross join marketplace.rules l
$$;
revoke all on function marketplace.recurrence(uuid, uuid, date, time),
  marketplace.recurrence_block(uuid, uuid, date, time) from public, anon, authenticated;

-- As chamadas passam a informar o horário de início, para a regra do mesmo dia e horário.
create or replace function engagements.check_recurrence() returns trigger
language plpgsql security definer set search_path = '' as $$
declare msg text;
begin
  select marketplace.recurrence_block(new.professional_id, new.tenant_id, o.work_date, o.start_time) into msg
    from marketplace.opportunities o where o.id = new.opportunity_id;
  if msg is not null then
    raise exception '%', msg using errcode = 'check_violation';
  end if;
  return new;
end $$;

create or replace function marketplace.check_application() returns trigger
language plpgsql security definer set search_path = '' as $$
declare o record; msg text;
begin
  select * into o from marketplace.opportunities where id = new.opportunity_id;
  if tg_op = 'INSERT' then
    if o.status <> 'open' or o.work_date < current_date then
      raise exception 'Vaga não está aberta' using errcode = 'check_violation';
    end if;
    if exists (select 1 from workforce.employees e
               join identity.user_profiles p on p.cpf = e.cpf
               where e.tenant_id = o.tenant_id and e.status <> 'terminated' and p.user_id = new.professional_id) then
      raise exception 'Você tem vínculo de emprego com esta empresa e não pode atuar como freela nela'
        using errcode = 'check_violation';
    end if;
    msg := marketplace.recurrence_block(new.professional_id, o.tenant_id, o.work_date, o.start_time);
    if msg is not null then
      raise exception '%', msg using errcode = 'check_violation';
    end if;
  end if;
  return new;
end $$;

-- ---------------------------------------------------------------- ranking das ondas
create or replace function matching.rank_candidates(p_opportunity uuid, p_limit int default 10,
                                                    p_exclude_offered boolean default true)
returns table (professional_id uuid, distance_km numeric, avg_rating numeric, jobs_done int)
language sql stable security definer set search_path = '' as $$
  select p.user_id, round((extensions.st_distance(p.location, o.location) / 1000)::numeric, 1), r.avg_rating, r.jobs_done
  from marketplace.opportunities o
  join professionals.profile_areas pa on pa.area_id = o.area_id
  join professionals.profiles p on p.user_id = pa.user_id and p.status = 'active'
  cross join lateral matching.rating(p.user_id) r
  where o.id = p_opportunity
    and verification.professional_verified(p.user_id)
    and (o.location is null or p.location is null
         or extensions.st_dwithin(p.location, o.location, coalesce(p.max_distance_km, 15) * 1000))
    and matching.is_available(p.user_id, o.work_date, o.start_time, o.end_time)
    and not exists (select 1 from workforce.employees e join identity.user_profiles up on up.cpf = e.cpf
                    where e.tenant_id = o.tenant_id and e.status <> 'terminated' and up.user_id = p.user_id)
    and not exists (select 1 from engagements.engagements g join marketplace.opportunities x on x.id = g.opportunity_id
                    where g.professional_id = p.user_id and g.status in ('confirmed', 'checked_in')
                      and x.work_date = o.work_date and x.start_time < o.end_time and o.start_time < x.end_time)
    and not (p_exclude_offered and exists (select 1 from marketplace.offers f
                                           where f.opportunity_id = o.id and f.professional_id = p.user_id))
    and not (p.hide_below_rate and p.daily_rate is not null and o.daily_rate < p.daily_rate)
    and marketplace.recurrence_block(p.user_id, o.tenant_id, o.work_date, o.start_time) is null
  -- mérito: nota, trabalhos feitos e distância. Recusas e ofertas ignoradas NUNCA entram aqui
  -- (liberdade de recusar; ver docs/modelo-intermediacao.md, 4.4).
  order by r.avg_rating desc nulls last, r.jobs_done desc, 2 asc nulls last
  limit p_limit
$$;
revoke all on function matching.rank_candidates(uuid, int, boolean) from public, anon, authenticated;

-- ---------------------------------------------------------------- feed
drop function matching.feed(int);
create function matching.feed(p_limit int default 50)
returns table (opportunity_id uuid, company text, title text, description text, area text, work_date date,
               start_time time, end_time time, daily_rate numeric, city text, state char(2),
               distance_km numeric, slots_left int, application_status text, company_verified boolean,
               fill_mode text, offered boolean, exclusive_until timestamptz, site_notes text)
language sql stable security definer set search_path = '' as $$
  select o.id, coalesce(c.trade_name, t.name), o.title, o.description, ar.name, o.work_date, o.start_time, o.end_time,
         o.daily_rate, o.city, o.state,
         round((extensions.st_distance(p.location, o.location) / 1000)::numeric, 1),
         o.slots - (select count(*)::int from engagements.engagements g
                    where g.opportunity_id = o.id and g.status <> 'cancelled'),
         (select a.status from marketplace.applications a where a.opportunity_id = o.id and a.professional_id = p.user_id),
         true, o.fill_mode, f.professional_id is not null,
         case when o.fill_mode = 'instant' and f.wave = 1 and now() < o.published_at + interval '2 minutes'
              then o.published_at + interval '2 minutes' end,
         o.site_notes
  from professionals.profiles p
  join marketplace.opportunities o on o.status = 'open' and o.work_date >= current_date
  join professionals.areas ar on ar.id = o.area_id
  join platform.tenants t on t.id = o.tenant_id and t.status = 'active'
  left join marketplace.offers f on f.opportunity_id = o.id and f.professional_id = p.user_id
  left join lateral (select trade_name from organization.companies c where c.tenant_id = o.tenant_id
                     order by created_at limit 1) c on true
  where p.user_id = (select auth.uid()) and p.status = 'active'
    and verification.tenant_verified(o.tenant_id)
    and not coalesce((select e.expired from billing.entitlements(o.tenant_id) e), false)
    and coalesce((select (e.features ->> 'marketplace')::boolean from billing.entitlements(o.tenant_id) e), true)
    and exists (select 1 from professionals.profile_areas pa where pa.user_id = p.user_id and pa.area_id = o.area_id)
    and (o.location is null or p.location is null
         or extensions.st_dwithin(p.location, o.location, coalesce(p.max_distance_km, 15) * 1000))
    and not marketplace.is_employee_of(o.tenant_id)
    -- aceite imediato: na exclusividade só quem recebeu a oferta vê; quem disse "não posso" não vê mais
    and (o.fill_mode = 'review'
         or (f.declined_at is null
             and (marketplace.current_wave(o.fill_mode, o.published_at) = 3
                  or (f.professional_id is not null and f.wave <= marketplace.current_wave(o.fill_mode, o.published_at)))))
    -- vaga imediata que a pessoa já pegou (ou desfez) sai do feed; na de candidatura o estado aparece no card
    and (o.fill_mode = 'review'
         or not exists (select 1 from engagements.engagements g where g.opportunity_id = o.id and g.professional_id = p.user_id))
    -- diária mínima escolhida pelo profissional
    and not (p.hide_below_rate and p.daily_rate is not null and o.daily_rate < p.daily_rate)
    -- limite de recorrência com a mesma empresa (vagas em que já há candidatura continuam visíveis)
    and (marketplace.recurrence_block(p.user_id, o.tenant_id, o.work_date, o.start_time) is null
         or exists (select 1 from marketplace.applications a where a.opportunity_id = o.id and a.professional_id = p.user_id))
  order by (f.professional_id is not null and f.declined_at is null) desc, o.work_date, 12 nulls last
  limit p_limit
$$;
revoke all on function matching.feed(int) from public, anon;
grant execute on function matching.feed(int) to authenticated;
