-- Fase 3 do plano: operação de escalas (seções 10 e 11).
-- Escala = equipe + período. Cada geração/edição vira uma versão:
--   draft (rascunho) -> published (publicada) -> superseded (substituída por nova publicação)
-- Só rascunhos podem ser alterados; o colaborador só enxerga versões publicadas.

create schema if not exists scheduling;

-- ---------------------------------------------------------------- cadastros
create table scheduling.shift_templates (
  id             uuid primary key default gen_random_uuid(),
  tenant_id      uuid not null references platform.tenants (id) on delete cascade,
  name           text not null,
  start_time     time not null,
  end_time       time not null,
  break_minutes  smallint not null default 60 check (break_minutes between 0 and 240),
  created_at     timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, name)
);

-- Regras e cobertura por equipe.
create table scheduling.team_settings (
  tenant_id                 uuid not null,
  team_id                   uuid not null,
  default_shift_id          uuid,
  sunday_off_every_weeks    smallint not null default 3 check (sunday_off_every_weeks between 1 and 7),
  max_consecutive_days      smallint not null default 6 check (max_consecutive_days between 1 and 7),
  work_days_per_week        smallint not null default 5 check (work_days_per_week between 1 and 6),
  marketplace_area_id       smallint references professionals.areas (id),
  marketplace_daily_rate    numeric(10, 2) check (marketplace_daily_rate >= 0),
  primary key (tenant_id, team_id),
  foreign key (tenant_id, team_id) references organization.teams (tenant_id, id) on delete cascade,
  foreign key (tenant_id, default_shift_id) references scheduling.shift_templates (tenant_id, id) on delete set null (default_shift_id)
);

-- Pessoas mínimas trabalhando por dia da semana (0 = domingo).
create table scheduling.coverage_requirements (
  tenant_id  uuid not null,
  team_id    uuid not null,
  weekday    smallint not null check (weekday between 0 and 6),
  min_staff  smallint not null check (min_staff between 0 and 1000),
  primary key (tenant_id, team_id, weekday),
  foreign key (tenant_id, team_id) references organization.teams (tenant_id, id) on delete cascade
);

-- Férias e afastamentos (plano, workforce.absences).
create table workforce.absences (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null,
  employee_id  uuid not null,
  kind         text not null check (kind in ('vacation', 'leave', 'other')),
  start_date   date not null,
  end_date     date not null check (end_date >= start_date),
  note         text,
  created_at   timestamptz not null default now(),
  foreign key (tenant_id, employee_id) references workforce.employees (tenant_id, id) on delete cascade
);
create index on workforce.absences (tenant_id, employee_id, start_date);

-- ---------------------------------------------------------------- escalas e versões
create table scheduling.schedules (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null,
  team_id       uuid not null,
  period_start  date not null,
  period_end    date not null check (period_end >= period_start and period_end - period_start <= 62),
  created_at    timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, team_id, period_start, period_end),
  foreign key (tenant_id, team_id) references organization.teams (tenant_id, id) on delete cascade
);

create table scheduling.schedule_versions (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null,
  schedule_id   uuid not null,
  version_no    int not null,
  status        text not null default 'draft' check (status in ('draft', 'published', 'superseded', 'discarded')),
  source        text not null default 'manual' check (source in ('manual', 'engine', 'assistant')),
  notes         text,
  stats         jsonb,                    -- resultado do motor: déficits, domingos, tempo de solução
  created_by    uuid references auth.users (id) on delete set null,
  created_at    timestamptz not null default now(),
  published_by  uuid references auth.users (id) on delete set null,
  published_at  timestamptz,
  unique (tenant_id, id),
  unique (schedule_id, version_no),
  foreign key (tenant_id, schedule_id) references scheduling.schedules (tenant_id, id) on delete cascade
);
-- No máximo uma versão publicada por escala.
create unique index schedule_one_published on scheduling.schedule_versions (schedule_id) where status = 'published';

create table scheduling.assignments (
  tenant_id    uuid not null,
  version_id   uuid not null,
  employee_id  uuid not null,
  work_date    date not null,
  kind         text not null check (kind in ('work', 'off', 'absence')),
  shift_id     uuid,
  start_time   time,
  end_time     time,
  primary key (version_id, employee_id, work_date),
  check ((kind = 'work') = (start_time is not null and end_time is not null)),
  foreign key (tenant_id, version_id) references scheduling.schedule_versions (tenant_id, id) on delete cascade,
  foreign key (tenant_id, employee_id) references workforce.employees (tenant_id, id) on delete cascade,
  foreign key (tenant_id, shift_id) references scheduling.shift_templates (tenant_id, id) on delete set null (shift_id)
);
create index idx_assignment_employee_date on scheduling.assignments (tenant_id, employee_id, work_date);
create index idx_assignment_version on scheduling.assignments (tenant_id, version_id);

-- Ciência do colaborador sobre a escala publicada.
create table scheduling.acknowledgements (
  tenant_id     uuid not null,
  version_id    uuid not null,
  employee_id   uuid not null,
  acknowledged_at timestamptz not null default now(),
  primary key (version_id, employee_id),
  foreign key (tenant_id, version_id) references scheduling.schedule_versions (tenant_id, id) on delete cascade,
  foreign key (tenant_id, employee_id) references workforce.employees (tenant_id, id) on delete cascade
);

-- ---------------------------------------------------------------- regras de integridade
-- Só rascunhos aceitam alteração nas atribuições.
create function scheduling.only_draft_assignments() returns trigger
language plpgsql security definer set search_path = '' as $$
declare st text;
begin
  select status into st from scheduling.schedule_versions where id = coalesce(new.version_id, old.version_id);
  -- st nulo = versão já removida (exclusão em cascata): permitido.
  if st is not null and st <> 'draft' then
    raise exception 'Somente rascunhos podem ser alterados (versão está %)', st using errcode = 'check_violation';
  end if;
  return coalesce(new, old);
end $$;
create trigger assignments_only_draft before insert or update or delete on scheduling.assignments
  for each row execute function scheduling.only_draft_assignments();

create trigger audit_schedule_versions after insert or update or delete on scheduling.schedule_versions
  for each row execute function audit.capture();
create trigger audit_absences after insert or update or delete on workforce.absences
  for each row execute function audit.capture();

-- ---------------------------------------------------------------- helpers de permissão
create function scheduling.can_manage_team(p_tenant uuid, p_team uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select identity.has_role(p_tenant, array['tenant_admin', 'hr']) or identity.manages_team(p_tenant, p_team)
$$;

create function scheduling.can_manage_schedule(p_tenant uuid, p_schedule uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from scheduling.schedules s
                 where s.tenant_id = p_tenant and s.id = p_schedule
                   and scheduling.can_manage_team(s.tenant_id, s.team_id))
$$;

create function scheduling.can_manage_version(p_tenant uuid, p_version uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from scheduling.schedule_versions v
                 where v.tenant_id = p_tenant and v.id = p_version
                   and scheduling.can_manage_schedule(v.tenant_id, v.schedule_id))
$$;

create function scheduling.is_published(p_version uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from scheduling.schedule_versions where id = p_version and status = 'published')
$$;

create function workforce.is_self(p_tenant uuid, p_employee uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from workforce.employees e
                 where e.tenant_id = p_tenant and e.id = p_employee and e.user_id = (select auth.uid()))
$$;

create function workforce.employee_team(p_tenant uuid, p_employee uuid) returns uuid
language sql stable security definer set search_path = '' as $$
  select team_id from workforce.employees where tenant_id = p_tenant and id = p_employee
$$;

revoke all on function scheduling.can_manage_team(uuid, uuid), scheduling.can_manage_schedule(uuid, uuid),
  scheduling.can_manage_version(uuid, uuid), scheduling.is_published(uuid),
  workforce.is_self(uuid, uuid), workforce.employee_team(uuid, uuid) from public, anon;
grant execute on function scheduling.can_manage_team(uuid, uuid), scheduling.can_manage_schedule(uuid, uuid),
  scheduling.can_manage_version(uuid, uuid), scheduling.is_published(uuid),
  workforce.is_self(uuid, uuid), workforce.employee_team(uuid, uuid) to authenticated;

-- ---------------------------------------------------------------- grants + RLS
grant usage on schema scheduling to authenticated, service_role;
grant select, insert, update, delete on all tables in schema scheduling to authenticated;
grant select, insert, update, delete on workforce.absences to authenticated;
grant all on all tables in schema scheduling to service_role;
grant all on workforce.absences to service_role;

alter table scheduling.shift_templates        enable row level security;
alter table scheduling.team_settings          enable row level security;
alter table scheduling.coverage_requirements  enable row level security;
alter table scheduling.schedules              enable row level security;
alter table scheduling.schedule_versions      enable row level security;
alter table scheduling.assignments            enable row level security;
alter table scheduling.acknowledgements       enable row level security;
alter table workforce.absences                enable row level security;

-- Turnos: membros leem; RH escreve.
create policy member_read on scheduling.shift_templates for select to authenticated
  using ((select identity.is_member(tenant_id)));
create policy hr_write on scheduling.shift_templates for all to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])))
  with check ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));

-- Regras e cobertura da equipe: quem gerencia a equipe.
create policy manage on scheduling.team_settings for all to authenticated
  using (scheduling.can_manage_team(tenant_id, team_id)) with check (scheduling.can_manage_team(tenant_id, team_id));
create policy manage on scheduling.coverage_requirements for all to authenticated
  using (scheduling.can_manage_team(tenant_id, team_id)) with check (scheduling.can_manage_team(tenant_id, team_id));

-- Ausências: RH escreve; gerente da equipe lê; colaborador lê as próprias.
create policy read on workforce.absences for select to authenticated
  using (workforce.is_self(tenant_id, employee_id)
         or scheduling.can_manage_team(tenant_id, workforce.employee_team(tenant_id, employee_id)));
create policy hr_write on workforce.absences for all to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])))
  with check ((select identity.has_role(tenant_id, array['tenant_admin', 'hr'])));

-- Escalas e versões: quem gerencia a equipe lê e escreve; colaborador lê as publicadas onde aparece.
create policy manage on scheduling.schedules for all to authenticated
  using (scheduling.can_manage_team(tenant_id, team_id)) with check (scheduling.can_manage_team(tenant_id, team_id));
create policy member_read_published on scheduling.schedules for select to authenticated
  using ((select identity.is_member(tenant_id)) and exists (
    select 1 from scheduling.schedule_versions v where v.schedule_id = schedules.id and v.status in ('published', 'superseded')));

create policy manage on scheduling.schedule_versions for all to authenticated
  using (scheduling.can_manage_schedule(tenant_id, schedule_id))
  with check (scheduling.can_manage_schedule(tenant_id, schedule_id));
create policy member_read_published on scheduling.schedule_versions for select to authenticated
  using (status in ('published', 'superseded') and (select identity.is_member(tenant_id)));

create policy manage on scheduling.assignments for all to authenticated
  using (scheduling.can_manage_version(tenant_id, version_id))
  with check (scheduling.can_manage_version(tenant_id, version_id));
create policy self_read_published on scheduling.assignments for select to authenticated
  using (workforce.is_self(tenant_id, employee_id) and scheduling.is_published(version_id));

create policy self_ack on scheduling.acknowledgements for all to authenticated
  using (workforce.is_self(tenant_id, employee_id))
  with check (workforce.is_self(tenant_id, employee_id) and scheduling.is_published(version_id));
create policy manager_read on scheduling.acknowledgements for select to authenticated
  using (scheduling.can_manage_version(tenant_id, version_id));
