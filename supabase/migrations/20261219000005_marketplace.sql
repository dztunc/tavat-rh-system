-- Anexo 1, fase 3: marketplace controlado.
-- Empresa publica vaga (à mão ou a partir de um déficit da escala) -> profissionais compatíveis
-- se candidatam -> empresa aceita -> contratação (engagement) -> check-in/out -> avaliações.
-- Regra: ninguém faz freela na empresa onde tem vínculo de emprego ativo.
-- Pagamentos, comissão e repasses (fase 4) entram com o provedor de pagamentos.

create schema if not exists marketplace;
create schema if not exists engagements;
create schema if not exists reputation;
create schema if not exists matching;

-- ---------------------------------------------------------------- localização
create table platform.cities (
  id        smallint generated always as identity primary key,
  name      text not null,
  state     char(2) not null,
  location  extensions.geography(point, 4326) not null,
  unique (name, state)
);
insert into platform.cities (name, state, location) values
  ('Goiânia', 'GO', extensions.st_point(-49.2648, -16.6869)::extensions.geography),
  ('Aparecida de Goiânia', 'GO', extensions.st_point(-49.2469, -16.8198)::extensions.geography),
  ('Anápolis', 'GO', extensions.st_point(-48.9534, -16.3281)::extensions.geography),
  ('Brasília', 'DF', extensions.st_point(-47.8828, -15.7939)::extensions.geography),
  ('Belo Horizonte', 'MG', extensions.st_point(-43.9345, -19.9167)::extensions.geography),
  ('São Paulo', 'SP', extensions.st_point(-46.6333, -23.5505)::extensions.geography),
  ('Campinas', 'SP', extensions.st_point(-47.0626, -22.9099)::extensions.geography),
  ('Ribeirão Preto', 'SP', extensions.st_point(-47.8103, -21.1775)::extensions.geography),
  ('Rio de Janeiro', 'RJ', extensions.st_point(-43.1729, -22.9068)::extensions.geography),
  ('Curitiba', 'PR', extensions.st_point(-49.2733, -25.4284)::extensions.geography),
  ('Recife', 'PE', extensions.st_point(-34.8770, -8.0476)::extensions.geography);
grant usage on schema platform to anon;
grant select on platform.cities to anon, authenticated;
alter table platform.cities enable row level security;
create policy public_read on platform.cities for select to anon, authenticated using (true);

alter table organization.branches add column location extensions.geography(point, 4326);

create function platform.city_location(p_city text, p_state text) returns extensions.geography
language sql stable set search_path = '' as $$
  select location from platform.cities
  where lower(name) = lower(trim(p_city)) and (p_state is null or state = upper(p_state)) limit 1
$$;

-- ---------------------------------------------------------------- cadastro pela landing
create table platform.signups (
  id            uuid primary key default gen_random_uuid(),
  kind          text not null check (kind in ('company', 'professional')),
  cpf           char(11) not null check (cpf ~ '^[0-9]{11}$'),
  full_name     text not null,
  email         text,
  phone         text,
  data          jsonb not null default '{}',
  status        text not null default 'pending' check (status in ('pending', 'activated', 'cancelled')),
  user_id       uuid references auth.users (id) on delete set null,
  created_at    timestamptz not null default now(),
  activated_at  timestamptz
);
create index on platform.signups (cpf) where status = 'pending';
alter table platform.signups enable row level security;   -- sem políticas: só o backend acessa
grant all on platform.signups to service_role;

alter table identity.activation_codes
  alter column tenant_id drop not null,
  alter column employee_id drop not null,
  add column signup_id uuid references platform.signups (id) on delete cascade,
  add constraint activation_target check ((employee_id is not null) <> (signup_id is not null));

-- ---------------------------------------------------------------- vagas
create table marketplace.opportunities (
  id                   uuid primary key default gen_random_uuid(),
  tenant_id            uuid not null references platform.tenants (id) on delete cascade,
  branch_id            uuid,
  team_id              uuid,
  area_id              smallint not null references professionals.areas (id),
  title                text not null,
  description          text,
  work_date            date not null,
  start_time           time not null,
  end_time             time not null check (end_time > start_time),
  slots                smallint not null default 1 check (slots between 1 and 200),
  daily_rate           numeric(10, 2) not null check (daily_rate > 0),
  city                 text not null,
  state                char(2),
  location             extensions.geography(point, 4326),
  status               text not null default 'open' check (status in ('open', 'filled', 'cancelled', 'closed')),
  source               text not null default 'manual' check (source in ('manual', 'coverage_gap')),
  schedule_version_id  uuid,
  created_by           uuid references auth.users (id) on delete set null,
  created_at           timestamptz not null default now(),
  unique (tenant_id, id),
  foreign key (tenant_id, branch_id) references organization.branches (tenant_id, id) on delete set null (branch_id),
  foreign key (tenant_id, team_id) references organization.teams (tenant_id, id) on delete set null (team_id)
);
create index on marketplace.opportunities (status, work_date) where status = 'open';
create index on marketplace.opportunities using gist (location);
create index on marketplace.opportunities (tenant_id, work_date);

create table marketplace.applications (
  id               uuid primary key default gen_random_uuid(),
  tenant_id        uuid not null,
  opportunity_id   uuid not null,
  professional_id  uuid not null references professionals.profiles (user_id) on delete cascade,
  status           text not null default 'applied' check (status in ('applied', 'accepted', 'rejected', 'withdrawn')),
  message          text check (length(message) <= 500),
  created_at       timestamptz not null default now(),
  decided_at       timestamptz,
  unique (opportunity_id, professional_id),
  unique (tenant_id, id),
  foreign key (tenant_id, opportunity_id) references marketplace.opportunities (tenant_id, id) on delete cascade
);
create index on marketplace.applications (professional_id);

create table engagements.engagements (
  id               uuid primary key default gen_random_uuid(),
  tenant_id        uuid not null,
  opportunity_id   uuid not null,
  application_id   uuid not null unique,
  professional_id  uuid not null references professionals.profiles (user_id),
  status           text not null default 'confirmed'
                   check (status in ('confirmed', 'checked_in', 'completed', 'cancelled', 'no_show')),
  agreed_rate      numeric(10, 2) not null,
  commission_rate  numeric(5, 4) not null default 0.15,
  check_in_at      timestamptz,
  check_out_at     timestamptz,
  created_at       timestamptz not null default now(),
  unique (tenant_id, id),
  foreign key (tenant_id, opportunity_id) references marketplace.opportunities (tenant_id, id),
  foreign key (tenant_id, application_id) references marketplace.applications (tenant_id, id)
);
create index on engagements.engagements (professional_id);
create index on engagements.engagements (tenant_id, opportunity_id);

create table reputation.reviews (
  id             uuid primary key default gen_random_uuid(),
  tenant_id      uuid not null,
  engagement_id  uuid not null,
  reviewer       text not null check (reviewer in ('company', 'professional')),
  rating         smallint not null check (rating between 1 and 5),
  comment        text check (length(comment) <= 1000),
  created_by     uuid references auth.users (id) on delete set null,
  created_at     timestamptz not null default now(),
  unique (engagement_id, reviewer),
  foreign key (tenant_id, engagement_id) references engagements.engagements (tenant_id, id) on delete cascade
);

create trigger audit_opportunities after insert or update or delete on marketplace.opportunities
  for each row execute function audit.capture();
create trigger audit_applications after insert or update or delete on marketplace.applications
  for each row execute function audit.capture();
create trigger audit_engagements after insert or update or delete on engagements.engagements
  for each row execute function audit.capture();

-- ---------------------------------------------------------------- regras
-- Vínculo de emprego ativo do usuário atual com o tenant (por usuário ou por CPF).
create function marketplace.is_employee_of(p_tenant uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from workforce.employees e
    where e.tenant_id = p_tenant and e.status <> 'terminated'
      and (e.user_id = (select auth.uid())
           or e.cpf = (select p.cpf from identity.user_profiles p where p.user_id = (select auth.uid())))
  )
$$;

create function marketplace.is_company_staff(p_tenant uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select identity.has_role(p_tenant, array['tenant_admin', 'hr', 'manager'])
$$;

create function marketplace.is_active_professional() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from professionals.profiles where user_id = (select auth.uid()) and status = 'active')
$$;

-- Candidatura só para vaga aberta, futura, fora da própria empregadora.
create function marketplace.check_application() returns trigger
language plpgsql security definer set search_path = '' as $$
declare o record;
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
  end if;
  return new;
end $$;
create trigger applications_check before insert on marketplace.applications
  for each row execute function marketplace.check_application();

revoke all on function marketplace.is_employee_of(uuid), marketplace.is_company_staff(uuid),
  marketplace.is_active_professional() from public, anon;
grant execute on function marketplace.is_employee_of(uuid), marketplace.is_company_staff(uuid),
  marketplace.is_active_professional() to authenticated;

-- ---------------------------------------------------------------- grants + RLS
grant usage on schema marketplace, engagements, reputation, matching to authenticated, service_role;
grant select, insert, update on marketplace.opportunities, marketplace.applications,
  engagements.engagements, reputation.reviews to authenticated;
grant all on all tables in schema marketplace, engagements, reputation to service_role;

alter table marketplace.opportunities  enable row level security;
alter table marketplace.applications   enable row level security;
alter table engagements.engagements    enable row level security;
alter table reputation.reviews         enable row level security;

create policy staff_all on marketplace.opportunities for all to authenticated
  using ((select marketplace.is_company_staff(tenant_id)))
  with check ((select marketplace.is_company_staff(tenant_id)));
-- Profissional ativo vê vagas abertas, exceto da própria empregadora.
create policy professional_read on marketplace.opportunities for select to authenticated
  using (status = 'open' and (select marketplace.is_active_professional())
         and not (select marketplace.is_employee_of(tenant_id)));

create policy own_read on marketplace.applications for select to authenticated
  using (professional_id = (select auth.uid()));
create policy own_apply on marketplace.applications for insert to authenticated
  with check (professional_id = (select auth.uid()) and status = 'applied'
              and (select marketplace.is_active_professional()));
create policy own_withdraw on marketplace.applications for update to authenticated
  using (professional_id = (select auth.uid()) and status = 'applied')
  with check (professional_id = (select auth.uid()) and status = 'withdrawn');
create policy staff_read on marketplace.applications for select to authenticated
  using ((select marketplace.is_company_staff(tenant_id)));
create policy staff_decide on marketplace.applications for update to authenticated
  using ((select marketplace.is_company_staff(tenant_id)))
  with check ((select marketplace.is_company_staff(tenant_id)) and status in ('accepted', 'rejected'));

create policy own_read on engagements.engagements for select to authenticated
  using (professional_id = (select auth.uid()));
create policy staff_all on engagements.engagements for all to authenticated
  using ((select marketplace.is_company_staff(tenant_id)))
  with check ((select marketplace.is_company_staff(tenant_id)));

create policy staff_review on reputation.reviews for insert to authenticated
  with check ((select marketplace.is_company_staff(tenant_id)) and reviewer = 'company'
              and exists (select 1 from engagements.engagements g where g.id = engagement_id and g.status = 'completed'));
create policy participants_read on reputation.reviews for select to authenticated
  using ((select marketplace.is_company_staff(tenant_id))
         or exists (select 1 from engagements.engagements g
                    where g.id = engagement_id and g.professional_id = (select auth.uid())));

-- ---------------------------------------------------------------- matching (seção 6 do anexo)
-- Nome exibido antes da contratação: primeiro nome + inicial (sem CPF, sem telefone).
create function matching.display_name(p_user uuid) returns text
language sql stable security definer set search_path = '' as $$
  select split_part(full_name, ' ', 1) ||
         coalesce(' ' || left(nullif(split_part(full_name, ' ', 2), ''), 1) || '.', '')
  from identity.user_profiles where user_id = p_user
$$;

create function matching.rating(p_user uuid, out avg_rating numeric, out jobs_done int)
language sql stable security definer set search_path = '' as $$
  select round(avg(r.rating)::numeric, 1),
         (select count(*)::int from engagements.engagements g where g.professional_id = p_user and g.status = 'completed')
  from reputation.reviews r join engagements.engagements g on g.id = r.engagement_id
  where g.professional_id = p_user and r.reviewer = 'company'
$$;

-- Disponível naquele dia e horário, compartilhando com o marketplace e sem outro trabalho no horário.
create function matching.is_available(p_user uuid, p_date date, p_start time, p_end time) returns boolean
language sql stable security definer set search_path = '' as $$
  select coalesce((select shared_with_marketplace from availability.sharing_consents where user_id = p_user), false)
    and not exists (select 1 from availability.date_overrides o
                    where o.user_id = p_user and o.day = p_date and not o.available)
    and (
      exists (select 1 from availability.weekly_slots w
              where w.user_id = p_user and w.weekday = extract(dow from p_date)
                and w.start_time <= p_start and w.end_time >= p_end)
      or exists (select 1 from availability.date_overrides o
                 where o.user_id = p_user and o.day = p_date and o.available
                   and (o.start_time is null or (o.start_time <= p_start and o.end_time >= p_end)))
    )
    and not exists (select 1 from engagements.engagements g
                    join marketplace.opportunities x on x.id = g.opportunity_id
                    where g.professional_id = p_user and g.status in ('confirmed', 'checked_in')
                      and x.work_date = p_date and x.start_time < p_end and x.end_time > p_start)
$$;

-- Candidatos compatíveis com uma vaga (para a empresa).
create function matching.candidates(p_opportunity uuid, p_limit int default 50)
returns table (professional_id uuid, display_name text, headline text, daily_rate numeric,
               distance_km numeric, avg_rating numeric, jobs_done int, applied boolean)
language plpgsql stable security definer set search_path = '' as $$
declare o marketplace.opportunities;
begin
  select * into o from marketplace.opportunities where id = p_opportunity;
  if o.id is null or not marketplace.is_company_staff(o.tenant_id) then
    raise exception 'Sem permissão' using errcode = 'insufficient_privilege';
  end if;
  return query
  select p.user_id, matching.display_name(p.user_id), p.headline, p.daily_rate,
         round((extensions.st_distance(p.location, o.location) / 1000)::numeric, 1),
         r.avg_rating, r.jobs_done,
         exists (select 1 from marketplace.applications a where a.opportunity_id = o.id and a.professional_id = p.user_id)
  from professionals.profiles p
  join professionals.profile_areas pa on pa.user_id = p.user_id and pa.area_id = o.area_id
  cross join lateral matching.rating(p.user_id) r
  where p.status = 'active'
    and (o.location is null or p.location is null
         or extensions.st_dwithin(p.location, o.location, coalesce(p.max_distance_km, 15) * 1000))
    and matching.is_available(p.user_id, o.work_date, o.start_time, o.end_time)
    and not exists (select 1 from workforce.employees e join identity.user_profiles up on up.cpf = e.cpf
                    where e.tenant_id = o.tenant_id and e.status <> 'terminated' and up.user_id = p.user_id)
  order by 8 desc, r.avg_rating desc nulls last, 5 asc nulls last
  limit p_limit;
end $$;

-- Vagas compatíveis com o profissional atual.
create function matching.feed(p_limit int default 50)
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
  join platform.tenants t on t.id = o.tenant_id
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

-- Candidaturas de uma vaga (para a empresa). Nome completo e telefone só após o aceite.
create function matching.applicants(p_opportunity uuid)
returns table (application_id uuid, professional_id uuid, status text, display_name text, phone text,
               headline text, daily_rate numeric, avg_rating numeric, jobs_done int, message text,
               created_at timestamptz, engagement_id uuid, engagement_status text)
language plpgsql stable security definer set search_path = '' as $$
declare v_tenant uuid;
begin
  select tenant_id into v_tenant from marketplace.opportunities where id = p_opportunity;
  if v_tenant is null or not marketplace.is_company_staff(v_tenant) then
    raise exception 'Sem permissão' using errcode = 'insufficient_privilege';
  end if;
  return query
  select a.id, a.professional_id, a.status,
         case when a.status = 'accepted' then up.full_name else matching.display_name(a.professional_id) end,
         case when a.status = 'accepted' then up.phone end,
         p.headline, p.daily_rate, r.avg_rating, r.jobs_done, a.message, a.created_at, g.id, g.status
  from marketplace.applications a
  join professionals.profiles p on p.user_id = a.professional_id
  join identity.user_profiles up on up.user_id = a.professional_id
  cross join lateral matching.rating(a.professional_id) r
  left join engagements.engagements g on g.application_id = a.id
  where a.opportunity_id = p_opportunity
  order by (a.status = 'accepted') desc, a.created_at;
end $$;

-- Trabalhos do profissional atual.
create function matching.my_engagements()
returns table (engagement_id uuid, status text, company text, title text, work_date date, start_time time,
               end_time time, city text, agreed_rate numeric, reviewed boolean)
language sql stable security definer set search_path = '' as $$
  select g.id, g.status, coalesce(c.trade_name, t.name), o.title, o.work_date, o.start_time, o.end_time, o.city,
         g.agreed_rate,
         exists (select 1 from reputation.reviews r where r.engagement_id = g.id and r.reviewer = 'professional')
  from engagements.engagements g
  join marketplace.opportunities o on o.id = g.opportunity_id
  join platform.tenants t on t.id = g.tenant_id
  left join lateral (select trade_name from organization.companies c where c.tenant_id = g.tenant_id
                     order by created_at limit 1) c on true
  where g.professional_id = (select auth.uid())
  order by o.work_date desc
$$;

-- Ações do profissional sobre o próprio trabalho.
create function matching.professional_action(p_engagement uuid, p_action text, p_rating int default null,
                                             p_comment text default null) returns text
language plpgsql security definer set search_path = '' as $$
declare g engagements.engagements;
begin
  select * into g from engagements.engagements where id = p_engagement and professional_id = (select auth.uid());
  if g.id is null then raise exception 'Trabalho não encontrado' using errcode = 'no_data_found'; end if;
  if p_action = 'check_in' and g.status = 'confirmed' then
    update engagements.engagements set status = 'checked_in', check_in_at = now() where id = g.id;
  elsif p_action = 'check_out' and g.status = 'checked_in' then
    update engagements.engagements set check_out_at = now() where id = g.id;
  elsif p_action = 'review' and g.status = 'completed' and p_rating between 1 and 5 then
    insert into reputation.reviews (tenant_id, engagement_id, reviewer, rating, comment, created_by)
    values (g.tenant_id, g.id, 'professional', p_rating, p_comment, (select auth.uid()));
  else
    raise exception 'Ação % não permitida no status %', p_action, g.status using errcode = 'check_violation';
  end if;
  return p_action;
end $$;

revoke all on all functions in schema matching from public, anon;
grant execute on all functions in schema matching to authenticated;
