-- Fase 2: aceite imediato (modelo Uber). A empresa publica; o primeiro profissional que aceitar leva a vaga.
-- Ondas: 1) os 10 mais compatíveis têm 2 minutos de exclusividade; 2) até 10 minutos, todos os compatíveis
-- recebem a oferta; 3) depois, a vaga fica aberta no feed. O aceite trava a vaga (sem dois na mesma vaga),
-- o profissional pode desfazer em até 5 minutos sem penalidade, e ninguém pega dois trabalhos no mesmo horário.
-- O modo "review" (candidaturas e a empresa escolhe) continua existindo.

alter table marketplace.opportunities
  add column fill_mode text not null default 'review' check (fill_mode in ('review', 'instant')),
  add column published_at timestamptz not null default now();

alter table engagements.engagements
  add column cancelled_at  timestamptz,
  add column cancelled_by  text check (cancelled_by in ('professional', 'company', 'system')),
  add column cancel_reason text check (length(cancel_reason) <= 300);

-- Quem recebeu a oferta em cada onda (e quem disse "não posso").
create table marketplace.offers (
  opportunity_id   uuid not null references marketplace.opportunities (id) on delete cascade,
  professional_id  uuid not null references professionals.profiles (user_id) on delete cascade,
  tenant_id        uuid not null,
  wave             smallint not null check (wave in (1, 2)),
  sent_at          timestamptz not null default now(),
  declined_at      timestamptz,
  primary key (opportunity_id, professional_id)
);
create index on marketplace.offers (professional_id, sent_at desc);
alter table marketplace.offers enable row level security;
grant select on marketplace.offers to authenticated;
grant all on marketplace.offers to service_role;
create policy own_offers on marketplace.offers for select to authenticated
  using (professional_id = (select auth.uid()) or marketplace.is_company_staff(tenant_id));

-- Em que onda a vaga está agora (vagas por candidatura ficam sempre "abertas", onda 3).
create function marketplace.current_wave(p_mode text, p_published timestamptz) returns smallint
language sql stable set search_path = '' as $$
  select case when p_mode <> 'instant' then 3
              when now() < p_published + interval '2 minutes' then 1
              when now() < p_published + interval '10 minutes' then 2
              else 3 end::smallint
$$;

-- ---------------------------------------------------------------- sem dois trabalhos no mesmo horário
create function engagements.check_overlap() returns trigger
language plpgsql security definer set search_path = '' as $$
declare o marketplace.opportunities;
begin
  if new.status not in ('confirmed', 'checked_in') then return new; end if;
  select * into o from marketplace.opportunities where id = new.opportunity_id;
  if exists (
    select 1 from engagements.engagements g join marketplace.opportunities x on x.id = g.opportunity_id
    where g.professional_id = new.professional_id and g.id <> new.id and g.status in ('confirmed', 'checked_in')
      and x.work_date = o.work_date and x.start_time < o.end_time and o.start_time < x.end_time) then
    raise exception 'Você já tem um trabalho neste horário' using errcode = 'check_violation';
  end if;
  return new;
end $$;
create trigger engagements_overlap before insert or update of status on engagements.engagements
  for each row execute function engagements.check_overlap();

-- ---------------------------------------------------------------- ranking para as ondas (só o backend chama)
create function matching.rank_candidates(p_opportunity uuid, p_limit int default 10, p_exclude_offered boolean default true)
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
  -- mais bem avaliados e com mais trabalhos primeiro; novatos entram pela distância
  order by r.avg_rating desc nulls last, r.jobs_done desc, 2 asc nulls last
  limit p_limit
$$;
revoke all on function matching.rank_candidates(uuid, int, boolean) from public, anon, authenticated;

-- ---------------------------------------------------------------- aceitar (atômico) e desfazer
create function marketplace.instant_accept(p_opportunity uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  uid uuid := (select auth.uid());
  o marketplace.opportunities;
  hired int;
  app uuid;
  eng uuid;
begin
  -- trava a linha da vaga: dois aceites ao mesmo tempo ficam em fila e o segundo vê a vaga cheia
  select * into o from marketplace.opportunities where id = p_opportunity for update;
  if o.id is null or o.fill_mode <> 'instant' then
    raise exception 'Vaga não encontrada' using errcode = 'no_data_found';
  end if;
  hired := (select count(*) from engagements.engagements where opportunity_id = o.id and status <> 'cancelled');
  if o.status <> 'open' or hired >= o.slots or o.work_date < current_date then
    raise exception 'Esta vaga acabou de ser preenchida' using errcode = 'check_violation';
  end if;
  if not exists (select 1 from professionals.profiles where user_id = uid and status = 'active') then
    raise exception 'Ative seu perfil profissional para aceitar vagas' using errcode = 'check_violation';
  end if;
  if marketplace.current_wave(o.fill_mode, o.published_at) < 3 and not exists (
       select 1 from marketplace.offers f where f.opportunity_id = o.id and f.professional_id = uid
         and f.declined_at is null and f.wave <= marketplace.current_wave(o.fill_mode, o.published_at)) then
    raise exception 'Esta vaga ainda está reservada para outros profissionais. Ela abre em alguns minutos.'
      using errcode = 'check_violation';
  end if;
  -- candidatura já aceita (o trigger de candidatura confere verificação, vínculo de emprego e empresa ativa)
  select id into app from marketplace.applications where opportunity_id = o.id and professional_id = uid;
  if app is null then
    insert into marketplace.applications (tenant_id, opportunity_id, professional_id, status, decided_at)
    values (o.tenant_id, o.id, uid, 'accepted', now()) returning id into app;
  else
    if exists (select 1 from engagements.engagements where application_id = app) then
      raise exception 'Você já aceitou esta vaga antes. Se desfez, ela não volta para você.' using errcode = 'check_violation';
    end if;
    if not verification.professional_verified(uid) then
      raise exception 'Conclua a verificação da sua identidade para aceitar vagas' using errcode = 'check_violation';
    end if;
    update marketplace.applications set status = 'accepted', decided_at = now() where id = app;
  end if;
  insert into engagements.engagements (tenant_id, opportunity_id, application_id, professional_id, agreed_rate)
  values (o.tenant_id, o.id, app, uid, o.daily_rate) returning id into eng;
  if hired + 1 >= o.slots then
    update marketplace.opportunities set status = 'filled' where id = o.id;
  end if;
  return eng;
end $$;

create function marketplace.undo_accept(p_engagement uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare g engagements.engagements;
begin
  select * into g from engagements.engagements where id = p_engagement and professional_id = (select auth.uid())
    for update;
  if g.id is null then raise exception 'Trabalho não encontrado' using errcode = 'no_data_found'; end if;
  if g.status <> 'confirmed' or g.created_at < now() - interval '5 minutes' then
    raise exception 'O prazo de 5 minutos para desfazer acabou. Para sair, cancele o trabalho.'
      using errcode = 'check_violation';
  end if;
  update engagements.engagements set status = 'cancelled', cancelled_at = now(), cancelled_by = 'professional',
         cancel_reason = 'Desfeito em até 5 minutos' where id = g.id;
  update marketplace.applications set status = 'withdrawn' where id = g.application_id;
  update marketplace.opportunities set status = 'open' where id = g.opportunity_id and status = 'filled';
  return g.opportunity_id;
end $$;

create function marketplace.decline_offer(p_opportunity uuid) returns void
language sql security definer set search_path = '' as $$
  update marketplace.offers set declined_at = now()
  where opportunity_id = p_opportunity and professional_id = (select auth.uid())
$$;

revoke all on function marketplace.instant_accept(uuid), marketplace.undo_accept(uuid),
  marketplace.decline_offer(uuid), marketplace.current_wave(text, timestamptz) from public, anon;
grant execute on function marketplace.instant_accept(uuid), marketplace.undo_accept(uuid),
  marketplace.decline_offer(uuid), marketplace.current_wave(text, timestamptz) to authenticated;

-- ---------------------------------------------------------------- feed com o modo de aceite e a exclusividade
drop function matching.feed(int);
create function matching.feed(p_limit int default 50)
returns table (opportunity_id uuid, company text, title text, description text, area text, work_date date,
               start_time time, end_time time, daily_rate numeric, city text, state char(2),
               distance_km numeric, slots_left int, application_status text, company_verified boolean,
               fill_mode text, offered boolean, exclusive_until timestamptz)
language sql stable security definer set search_path = '' as $$
  select o.id, coalesce(c.trade_name, t.name), o.title, o.description, ar.name, o.work_date, o.start_time, o.end_time,
         o.daily_rate, o.city, o.state,
         round((extensions.st_distance(p.location, o.location) / 1000)::numeric, 1),
         o.slots - (select count(*)::int from engagements.engagements g
                    where g.opportunity_id = o.id and g.status <> 'cancelled'),
         (select a.status from marketplace.applications a where a.opportunity_id = o.id and a.professional_id = p.user_id),
         true, o.fill_mode, f.professional_id is not null,
         case when o.fill_mode = 'instant' and f.wave = 1 and now() < o.published_at + interval '2 minutes'
              then o.published_at + interval '2 minutes' end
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
  order by (f.professional_id is not null and f.declined_at is null) desc, o.work_date, 12 nulls last
  limit p_limit
$$;
revoke all on function matching.feed(int) from public, anon;
grant execute on function matching.feed(int) to authenticated;

-- Trabalhos do profissional, com o prazo para desfazer.
drop function matching.my_engagements();
create function matching.my_engagements()
returns table (engagement_id uuid, status text, company text, title text, work_date date, start_time time,
               end_time time, city text, agreed_rate numeric, reviewed boolean, undo_until timestamptz,
               cancelled_by text)
language sql stable security definer set search_path = '' as $$
  select g.id, g.status, coalesce(c.trade_name, t.name), o.title, o.work_date, o.start_time, o.end_time, o.city,
         g.agreed_rate,
         exists (select 1 from reputation.reviews r where r.engagement_id = g.id and r.reviewer = 'professional'),
         case when g.status = 'confirmed' and g.created_at > now() - interval '5 minutes'
              then g.created_at + interval '5 minutes' end,
         g.cancelled_by
  from engagements.engagements g
  join marketplace.opportunities o on o.id = g.opportunity_id
  join platform.tenants t on t.id = g.tenant_id
  left join lateral (select trade_name from organization.companies c where c.tenant_id = g.tenant_id
                     order by created_at limit 1) c on true
  where g.professional_id = (select auth.uid())
  order by o.work_date desc
$$;
revoke all on function matching.my_engagements() from public, anon;
grant execute on function matching.my_engagements() to authenticated;
