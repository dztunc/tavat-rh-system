-- Prioridade 5 do estudo escala × marketplace (docs/estudo-escala-e-marketplace.md, 5.2 e 5.4): cada lacuna abre
-- um menu de formas de resolver, com as internas primeiro. Cada escolha fica registrada (quem, quando, qual), o que
-- também prova que o marketplace foi uma opção entre outras, vaga por vaga.

create table scheduling.gap_resolutions (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null,
  team_id     uuid not null,
  version_id  uuid,
  gap_date    date not null,
  choice      text not null check (choice in ('swap', 'transfer', 'overtime', 'hire', 'marketplace', 'open')),
  slots       smallint not null default 1 check (slots between 1 and 1000),
  detail      jsonb not null default '{}',
  note        text check (length(note) <= 500),
  created_by  uuid references auth.users (id) on delete set null,
  created_at  timestamptz not null default now(),
  foreign key (tenant_id, team_id) references organization.teams (tenant_id, id) on delete cascade,
  foreign key (tenant_id, version_id) references scheduling.schedule_versions (tenant_id, id) on delete set null (version_id)
);
create index on scheduling.gap_resolutions (tenant_id, team_id, gap_date);

alter table scheduling.gap_resolutions enable row level security;
create policy manage_read on scheduling.gap_resolutions for select to authenticated
  using ((select scheduling.can_manage_team(tenant_id, team_id)));
create policy manage_insert on scheduling.gap_resolutions for insert to authenticated
  with check ((select scheduling.can_manage_team(tenant_id, team_id)) and created_by = (select auth.uid()));
create policy tenant_active on scheduling.gap_resolutions as restrictive for all to authenticated
  using ((select platform.tenant_active(tenant_id))) with check ((select platform.tenant_active(tenant_id)));
-- Registro: não se altera nem se apaga pela API.
grant select, insert on scheduling.gap_resolutions to authenticated;
grant all on scheduling.gap_resolutions to service_role;
