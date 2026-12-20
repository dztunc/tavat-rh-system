-- Prioridade 3 do estudo escala × marketplace (docs/estudo-escala-e-marketplace.md, 5.3):
-- cada vaga que vem da ponte guarda o tipo de lacuna que a originou.
--   unforeseen  imprevista: surgiu depois de a escala ser publicada (falta, atestado, afastamento)
--   peak        pico pontual: a empresa aumentou a necessidade só naquele dia
--   structural  estrutural: já nasce na escala planejada; no máximo 3 semanas seguidas pela ponte
-- Vaga criada à mão no marketplace fica sem tipo (null).

alter table marketplace.opportunities add column gap_kind text
  check (gap_kind in ('unforeseen', 'peak', 'structural'));
alter table marketplace.opportunities add constraint opportunities_gap_kind_only_bridge
  check (gap_kind is null or source = 'coverage_gap');

-- Corte das 3 semanas: busca por equipe, tipo e data.
create index idx_opportunity_team_gap on marketplace.opportunities (tenant_id, team_id, work_date)
  where gap_kind = 'structural' and status <> 'cancelled';

-- Dias de pico declarados pela empresa: soma pessoas à cobertura mínima daquele dia.
create table scheduling.demand_peaks (
  tenant_id    uuid not null,
  team_id      uuid not null,
  peak_date    date not null,
  extra_staff  smallint not null check (extra_staff between 1 and 1000),
  reason       text not null check (length(btrim(reason)) between 3 and 120),
  created_by   uuid references auth.users (id) on delete set null,
  created_at   timestamptz not null default now(),
  primary key (tenant_id, team_id, peak_date),
  foreign key (tenant_id, team_id) references organization.teams (tenant_id, id) on delete cascade
);

alter table scheduling.demand_peaks enable row level security;
create policy manage on scheduling.demand_peaks for all to authenticated
  using ((select scheduling.can_manage_team(tenant_id, team_id)))
  with check ((select scheduling.can_manage_team(tenant_id, team_id)));
create policy tenant_active on scheduling.demand_peaks as restrictive for all to authenticated
  using ((select platform.tenant_active(tenant_id))) with check ((select platform.tenant_active(tenant_id)));

grant select, insert, update, delete on scheduling.demand_peaks to authenticated;
grant all on scheduling.demand_peaks to service_role;
