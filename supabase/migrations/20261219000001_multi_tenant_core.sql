-- Fase 2 do plano: estrutura multi-tenant (Modelo A: banco e tabelas compartilhados + RLS).
-- Hierarquia: tenant -> empresa (CNPJ) -> unidade -> departamento -> equipe -> colaborador.
-- Toda tabela de negócio carrega tenant_id, e as FKs são compostas (tenant_id, id)
-- para que um registro nunca aponte para outro tenant.

create schema if not exists platform;
create schema if not exists identity;
create schema if not exists organization;
create schema if not exists workforce;
create schema if not exists audit;

-- ---------------------------------------------------------------- platform
create table platform.tenants (
  id          uuid primary key default gen_random_uuid(),
  name        text not null,
  slug        text not null unique check (slug ~ '^[a-z0-9-]{2,60}$'),
  status      text not null default 'active' check (status in ('active', 'suspended')),
  created_at  timestamptz not null default now()
);

-- ---------------------------------------------------------------- identity
-- Usuário (auth.users) é separado de colaborador (workforce.employees).
-- O login é por CPF: o CPF fica aqui, único na plataforma.
create table identity.user_profiles (
  user_id     uuid primary key references auth.users (id) on delete cascade,
  cpf         char(11) not null unique check (cpf ~ '^[0-9]{11}$'),
  full_name   text not null,
  phone       text,
  created_at  timestamptz not null default now()
);

create table identity.memberships (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null references platform.tenants (id) on delete cascade,
  user_id     uuid not null references auth.users (id) on delete cascade,
  role        text not null check (role in ('tenant_admin', 'hr', 'manager', 'employee')),
  active      boolean not null default true,
  created_at  timestamptz not null default now(),
  unique (tenant_id, user_id),
  unique (tenant_id, id)
);
create index on identity.memberships (user_id) where active;

-- ---------------------------------------------------------------- organization
create table organization.companies (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null references platform.tenants (id) on delete cascade,
  legal_name  text not null,
  trade_name  text,
  cnpj        char(14) check (cnpj ~ '^[0-9]{14}$'),
  created_at  timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, cnpj)
);

create table organization.branches (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null,
  company_id  uuid not null,
  name        text not null,
  city        text,
  state       char(2),
  created_at  timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, company_id, name),
  foreign key (tenant_id, company_id) references organization.companies (tenant_id, id) on delete cascade
);

create table organization.departments (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null,
  branch_id   uuid not null,
  name        text not null,
  created_at  timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, branch_id, name),
  foreign key (tenant_id, branch_id) references organization.branches (tenant_id, id) on delete cascade
);

create table organization.teams (
  id             uuid primary key default gen_random_uuid(),
  tenant_id      uuid not null,
  department_id  uuid not null,
  name           text not null,
  created_at     timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, department_id, name),
  foreign key (tenant_id, department_id) references organization.departments (tenant_id, id) on delete cascade
);

-- Equipes sob responsabilidade de um gerente.
create table identity.management_scopes (
  tenant_id      uuid not null,
  membership_id  uuid not null,
  team_id        uuid not null,
  primary key (tenant_id, membership_id, team_id),
  foreign key (tenant_id, membership_id) references identity.memberships (tenant_id, id) on delete cascade,
  foreign key (tenant_id, team_id) references organization.teams (tenant_id, id) on delete cascade
);
create index on identity.management_scopes (tenant_id, team_id);

-- ---------------------------------------------------------------- workforce
create table workforce.employees (
  id              uuid primary key default gen_random_uuid(),
  tenant_id       uuid not null references platform.tenants (id) on delete cascade,
  cpf             char(11) not null check (cpf ~ '^[0-9]{11}$'),
  full_name       text not null,
  email           text,
  phone           text,
  registration    text,                     -- matrícula no sistema do cliente
  job_title       text,
  team_id         uuid,
  admission_date  date,
  status          text not null default 'active' check (status in ('active', 'on_leave', 'terminated')),
  user_id         uuid references auth.users (id) on delete set null,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, cpf),
  foreign key (tenant_id, team_id) references organization.teams (tenant_id, id) on delete set null (team_id)
);
create index on workforce.employees (tenant_id, team_id);
create index on workforce.employees (user_id) where user_id is not null;

-- Código de primeiro acesso (hoje entregue pelo RH; depois por WhatsApp).
create table identity.activation_codes (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null,
  employee_id  uuid not null,
  code_hash    text not null,
  attempts     int not null default 0,
  expires_at   timestamptz not null,
  used_at      timestamptz,
  created_by   uuid references auth.users (id) on delete set null,
  created_at   timestamptz not null default now(),
  foreign key (tenant_id, employee_id) references workforce.employees (tenant_id, id) on delete cascade
);
create index on identity.activation_codes (tenant_id, employee_id) where used_at is null;

-- ---------------------------------------------------------------- audit
create table audit.events (
  id          bigint generated always as identity primary key,
  tenant_id   uuid not null,
  actor_id    uuid,
  action      text not null,               -- INSERT | UPDATE | DELETE | ação de negócio
  entity      text not null,               -- schema.tabela
  entity_id   uuid,
  old_data    jsonb,
  new_data    jsonb,
  created_at  timestamptz not null default now()
);
create index on audit.events (tenant_id, created_at desc);
create index on audit.events (tenant_id, entity, entity_id);

create function audit.capture() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  rec_old jsonb := case when tg_op <> 'INSERT' then to_jsonb(old) end;
  rec_new jsonb := case when tg_op <> 'DELETE' then to_jsonb(new) end;
  rec jsonb := coalesce(rec_new, rec_old);
begin
  insert into audit.events (tenant_id, actor_id, action, entity, entity_id, old_data, new_data)
  values (
    (rec ->> 'tenant_id')::uuid,
    auth.uid(),
    tg_op,
    tg_table_schema || '.' || tg_table_name,
    (rec ->> 'id')::uuid,
    rec_old,
    rec_new
  );
  return null;
end $$;

create trigger audit_companies   after insert or update or delete on organization.companies   for each row execute function audit.capture();
create trigger audit_branches    after insert or update or delete on organization.branches    for each row execute function audit.capture();
create trigger audit_departments after insert or update or delete on organization.departments for each row execute function audit.capture();
create trigger audit_teams       after insert or update or delete on organization.teams       for each row execute function audit.capture();
create trigger audit_employees   after insert or update or delete on workforce.employees      for each row execute function audit.capture();
create trigger audit_memberships after insert or update or delete on identity.memberships     for each row execute function audit.capture();

create function workforce.touch_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin new.updated_at := now(); return new; end $$;
create trigger employees_updated_at before update on workforce.employees
  for each row execute function workforce.touch_updated_at();
