-- Anexo 1 do plano: Tavat Profissionais.
-- A identidade é global (identity.user_profiles). O perfil profissional pertence à pessoa,
-- não a um tenant: vínculos empregatícios (workforce.employees) continuam privados de cada empresa
-- e nada aqui referencia tenant.
-- A disponibilidade só é exposta a empresas com consentimento explícito (shared_with_marketplace);
-- a leitura por empresas entra junto com o marketplace (fase 3).

create extension if not exists postgis with schema extensions;

create schema if not exists professionals;
create schema if not exists availability;

create table professionals.areas (
  id    smallint generated always as identity primary key,
  slug  text not null unique,
  name  text not null
);

insert into professionals.areas (slug, name) values
  ('eventos', 'Eventos e produção'), ('atendimento', 'Atendimento e recepção'),
  ('varejo', 'Vendas e varejo'), ('bares-restaurantes', 'Bares e restaurantes'),
  ('cozinha', 'Cozinha e alimentação'), ('beleza', 'Beleza e estética'),
  ('audiovisual', 'Comunicação e audiovisual'), ('logistica', 'Logística e montagem'),
  ('limpeza', 'Limpeza e conservação'), ('seguranca', 'Segurança e portaria'),
  ('recreacao', 'Lazer e recreação'), ('tecnica', 'Som, iluminação e técnica');

create table professionals.profiles (
  user_id          uuid primary key references identity.user_profiles (user_id) on delete cascade,
  headline         text,
  bio              text,
  city             text,
  state            char(2),
  location         extensions.geography(point, 4326),
  max_distance_km  int check (max_distance_km between 1 and 500),
  hourly_rate      numeric(10, 2) check (hourly_rate >= 0),
  daily_rate       numeric(10, 2) check (daily_rate >= 0),
  status           text not null default 'draft' check (status in ('draft', 'active', 'paused', 'blocked')),
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);
create index on professionals.profiles using gist (location);

create table professionals.profile_areas (
  user_id      uuid not null references professionals.profiles (user_id) on delete cascade,
  area_id      smallint not null references professionals.areas (id),
  skills       text[] not null default '{}',
  years_exp    smallint check (years_exp between 0 and 60),
  primary key (user_id, area_id)
);
create index on professionals.profile_areas (area_id);

-- Janelas semanais recorrentes (ex.: sábado 08h-18h) e exceções por data.
create table availability.weekly_slots (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references professionals.profiles (user_id) on delete cascade,
  weekday     smallint not null check (weekday between 0 and 6),   -- 0 = domingo
  start_time  time not null,
  end_time    time not null check (end_time > start_time),
  created_at  timestamptz not null default now()
);
create index on availability.weekly_slots (user_id);

create table availability.date_overrides (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references professionals.profiles (user_id) on delete cascade,
  day         date not null,
  available   boolean not null,
  start_time  time,
  end_time    time,
  check ((start_time is null) = (end_time is null) and (end_time is null or end_time > start_time)),
  unique (user_id, day, start_time)
);
create index on availability.date_overrides (user_id, day);

create table availability.sharing_consents (
  user_id                  uuid primary key references professionals.profiles (user_id) on delete cascade,
  shared_with_marketplace  boolean not null default false,
  consented_at             timestamptz,
  revoked_at               timestamptz
);

-- ---------------------------------------------------------------- grants + RLS: só o dono
grant usage on schema professionals, availability to authenticated, service_role;
grant select on professionals.areas to authenticated;
grant select, insert, update, delete on professionals.profiles, professionals.profile_areas,
  availability.weekly_slots, availability.date_overrides, availability.sharing_consents to authenticated;
grant all on all tables in schema professionals, availability to service_role;

alter table professionals.areas            enable row level security;
alter table professionals.profiles         enable row level security;
alter table professionals.profile_areas    enable row level security;
alter table availability.weekly_slots      enable row level security;
alter table availability.date_overrides    enable row level security;
alter table availability.sharing_consents  enable row level security;

create policy areas_read on professionals.areas for select to authenticated using (true);

do $$
declare t text;
begin
  foreach t in array array['professionals.profiles', 'professionals.profile_areas', 'availability.weekly_slots',
                           'availability.date_overrides', 'availability.sharing_consents'] loop
    execute format('create policy owner_all on %s for all to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()))', t);
  end loop;
end $$;

create trigger profiles_updated_at before update on professionals.profiles
  for each row execute function workforce.touch_updated_at();
