-- Ponto dos colaboradores (fase 2, item 4): controle de presença ligado à escala publicada.
-- Decidido em 20/12: NÃO é ponto oficial (REP-P da Portaria MTP 671/2021). A empresa segue com o ponto dela;
-- aqui o gerente compara o realizado com o planejado.
--
-- Regras:
--   * a hora da marcação é a do servidor (now()), nunca a do celular;
--   * dentro do raio da unidade do dia (a do remanejamento, se houver) a marcação vale na hora; fora do raio,
--     ou sem a localização do celular, fica pendente de aprovação do gerente;
--   * só a distância até a unidade é guardada, nunca as coordenadas (minimização, LGPD);
--   * nenhuma marcação é apagada nem tem a hora alterada: a correção é um ajuste aprovado, que entra ao lado
--     da original e a marca como substituída;
--   * o espelho do mês é assinado pelo colaborador no app, com o resumo e um resumo criptográfico guardados.

create schema if not exists attendance;
grant usage on schema attendance to authenticated, service_role;

-- ---------------------------------------------------------------- configuração por empresa
create table attendance.settings (
  tenant_id     uuid primary key references platform.tenants(id) on delete cascade,
  enabled       boolean not null default false,
  radius_m      integer not null default 200 check (radius_m between 50 and 2000),
  -- tolerância por marcação (CLT art. 58, § 1º: até 5 min, no máximo 10 por dia, não contam)
  tolerance_min integer not null default 5 check (tolerance_min between 0 and 10),
  updated_by    uuid references auth.users(id) on delete set null,
  updated_at    timestamptz not null default now()
);
alter table attendance.settings enable row level security;
grant select on attendance.settings to authenticated;
grant all on attendance.settings to service_role;
create policy member_read on attendance.settings for select to authenticated
  using ((select identity.is_member(tenant_id)));

-- ---------------------------------------------------------------- marcações
create table attendance.punches (
  id             uuid primary key default gen_random_uuid(),
  tenant_id      uuid not null references platform.tenants(id) on delete cascade,
  employee_id    uuid not null,
  work_date      date not null,
  kind           text not null check (kind in ('in', 'break_start', 'break_end', 'out')),
  punched_at     timestamptz not null default now(),
  branch_id      uuid,
  distance_m     integer,
  accuracy_m     integer,
  source         text not null default 'app' check (source in ('app', 'adjustment')),
  -- ok: dentro do raio (ou unidade sem local cadastrado); pending: aguarda o gerente
  status         text not null default 'ok' check (status in ('ok', 'pending', 'approved', 'rejected')),
  reason         text check (reason in ('outside', 'no_location', 'no_site')),
  receipt        text not null,
  adjustment_id  uuid,
  superseded_by  uuid references attendance.punches(id),
  decided_by     uuid references auth.users(id) on delete set null,
  decided_at     timestamptz,
  decision_note  text check (length(decision_note) <= 300),
  created_at     timestamptz not null default now(),
  foreign key (tenant_id, employee_id) references workforce.employees(tenant_id, id) on delete cascade
);
create index punches_employee_day on attendance.punches (tenant_id, employee_id, work_date);
create index punches_pending on attendance.punches (tenant_id) where status = 'pending';
alter table attendance.punches enable row level security;
grant select on attendance.punches to authenticated;
grant all on attendance.punches to service_role;
create policy self_or_manager on attendance.punches for select to authenticated
  using ((select workforce.is_self(tenant_id, employee_id))
         or (select scheduling.can_manage_team(tenant_id, workforce.employee_team(tenant_id, employee_id))));
create policy tenant_active on attendance.punches as restrictive for all to authenticated
  using ((select platform.tenant_active(tenant_id)));

-- A marcação original nunca muda de hora, tipo ou pessoa, e nunca é apagada.
create function attendance.punch_immutable() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'DELETE' then
    raise exception 'Marcações de ponto não podem ser apagadas' using errcode = '42501';
  end if;
  if new.punched_at <> old.punched_at or new.kind <> old.kind or new.employee_id <> old.employee_id
     or new.work_date <> old.work_date or new.tenant_id <> old.tenant_id or new.receipt <> old.receipt then
    raise exception 'A marcação original não pode ser alterada; peça um ajuste' using errcode = '42501';
  end if;
  return new;
end $$;
create trigger punches_immutable before update or delete on attendance.punches
  for each row execute function attendance.punch_immutable();
create trigger audit_punches after insert or update on attendance.punches
  for each row execute function audit.capture();

-- ---------------------------------------------------------------- pedidos de ajuste
create table attendance.adjustments (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references platform.tenants(id) on delete cascade,
  employee_id   uuid not null,
  work_date     date not null,
  kind          text not null check (kind in ('in', 'break_start', 'break_end', 'out')),
  proposed_at   timestamptz not null,
  punch_id      uuid references attendance.punches(id),   -- a marcação que está sendo corrigida (opcional)
  reason        text not null check (length(reason) between 5 and 300),
  status        text not null default 'pending' check (status in ('pending', 'approved', 'rejected')),
  decided_by    uuid references auth.users(id) on delete set null,
  decided_at    timestamptz,
  decision_note text check (length(decision_note) <= 300),
  created_punch uuid references attendance.punches(id),
  created_at    timestamptz not null default now(),
  foreign key (tenant_id, employee_id) references workforce.employees(tenant_id, id) on delete cascade
);
create index adjustments_pending on attendance.adjustments (tenant_id) where status = 'pending';
alter table attendance.adjustments enable row level security;
grant select on attendance.adjustments to authenticated;
grant all on attendance.adjustments to service_role;
create policy self_or_manager on attendance.adjustments for select to authenticated
  using ((select workforce.is_self(tenant_id, employee_id))
         or (select scheduling.can_manage_team(tenant_id, workforce.employee_team(tenant_id, employee_id))));
create policy tenant_active on attendance.adjustments as restrictive for all to authenticated
  using ((select platform.tenant_active(tenant_id)));
alter table attendance.punches add foreign key (adjustment_id) references attendance.adjustments(id);
create trigger audit_adjustments after insert or update on attendance.adjustments
  for each row execute function audit.capture();

-- ---------------------------------------------------------------- espelho assinado
create table attendance.mirror_signatures (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null references platform.tenants(id) on delete cascade,
  employee_id uuid not null,
  month       date not null check (extract(day from month) = 1),
  summary     jsonb not null,
  digest      text not null,
  signed_at   timestamptz not null default now(),
  foreign key (tenant_id, employee_id) references workforce.employees(tenant_id, id) on delete cascade
);
create index mirror_signatures_lookup on attendance.mirror_signatures (tenant_id, employee_id, month, signed_at desc);
alter table attendance.mirror_signatures enable row level security;
grant select on attendance.mirror_signatures to authenticated;
grant all on attendance.mirror_signatures to service_role;
create policy self_or_manager on attendance.mirror_signatures for select to authenticated
  using ((select workforce.is_self(tenant_id, employee_id))
         or (select scheduling.can_manage_team(tenant_id, workforce.employee_team(tenant_id, employee_id))));

-- ---------------------------------------------------------------- funções
create function attendance.local_date(p_at timestamptz default now()) returns date
language sql stable set search_path = '' as $$ select (p_at at time zone 'America/Sao_Paulo')::date $$;

/* Unidade do colaborador num dia: a do remanejamento planejado, se houver; senão a da equipe dele. */
create function attendance.branch_for(p_tenant uuid, p_employee uuid, p_day date) returns uuid
language sql stable security definer set search_path = '' as $$
  select coalesce(
    (select d.branch_id from scheduling.transfers x
       join organization.teams t on t.tenant_id = x.tenant_id and t.id = x.to_team_id
       join organization.departments d on d.tenant_id = t.tenant_id and d.id = t.department_id
      where x.tenant_id = p_tenant and x.employee_id = p_employee and x.work_date = p_day and x.status = 'planned'
      limit 1),
    (select d.branch_id from workforce.employees e
       join organization.teams t on t.tenant_id = e.tenant_id and t.id = e.team_id
       join organization.departments d on d.tenant_id = t.tenant_id and d.id = t.department_id
      where e.tenant_id = p_tenant and e.id = p_employee))
$$;

/* Próximas marcações aceitas, pela última marcação válida do dia. */
create function attendance.next_kinds(p_tenant uuid, p_employee uuid, p_day date) returns text[]
language sql stable security definer set search_path = '' as $$
  select case (select p.kind from attendance.punches p
                where p.tenant_id = p_tenant and p.employee_id = p_employee and p.work_date = p_day
                  and p.status <> 'rejected' and p.superseded_by is null
                order by p.punched_at desc limit 1)
    when 'in' then array['break_start', 'out']
    when 'break_start' then array['break_end']
    when 'break_end' then array['break_start', 'out']
    else array['in'] end
$$;

create function attendance.receipt_code(p_id uuid, p_employee uuid, p_at timestamptz) returns text
language sql immutable set search_path = '' as $$
  select upper(substr(encode(extensions.digest(p_id::text || p_employee::text || p_at::text, 'sha256'), 'hex'), 1, 10))
$$;

/* O colaborador marca o ponto. A hora é a do servidor. */
create function attendance.punch(p_tenant uuid, p_kind text, p_lat double precision default null,
                                 p_lng double precision default null, p_accuracy integer default null)
returns attendance.punches
language plpgsql security definer set search_path = '' as $$
declare
  cfg attendance.settings;
  emp uuid;
  today date := attendance.local_date();
  site extensions.geography;
  br uuid;
  dist integer;
  st text := 'ok';
  why text;
  r attendance.punches;
  pid uuid := gen_random_uuid();
  at timestamptz := now();
begin
  select * into cfg from attendance.settings where tenant_id = p_tenant;
  if not coalesce(cfg.enabled, false) then
    raise exception 'O ponto não está ligado nesta empresa' using errcode = 'P0001';
  end if;
  select id into emp from workforce.employees
   where tenant_id = p_tenant and user_id = (select auth.uid()) and status <> 'terminated';
  if emp is null then
    raise exception 'Você não é colaborador desta empresa' using errcode = '42501';
  end if;
  if not platform.tenant_active(p_tenant) then
    raise exception 'Empresa suspensa' using errcode = '42501';
  end if;
  if not (p_kind = any (attendance.next_kinds(p_tenant, emp, today))) then
    raise exception 'Marcação fora de ordem: a próxima é %', array_to_string(attendance.next_kinds(p_tenant, emp, today), ' ou ')
      using errcode = 'P0001';
  end if;
  if exists (select 1 from attendance.punches where tenant_id = p_tenant and employee_id = emp
               and punched_at > at - interval '1 minute' and source = 'app') then
    raise exception 'Você acabou de marcar. Espere um minuto' using errcode = 'P0001';
  end if;

  br := attendance.branch_for(p_tenant, emp, today);
  select location into site from organization.branches where tenant_id = p_tenant and id = br;
  if site is null then
    why := 'no_site';                       -- unidade sem endereço no mapa: vale, mas fica indicado
  elsif p_lat is null or p_lng is null then
    st := 'pending'; why := 'no_location';
  else
    dist := round(extensions.st_distance(site, extensions.st_point(p_lng, p_lat)::extensions.geography));
    if dist > cfg.radius_m then st := 'pending'; why := 'outside'; end if;
  end if;

  insert into attendance.punches (id, tenant_id, employee_id, work_date, kind, punched_at, branch_id, distance_m,
                                  accuracy_m, status, reason, receipt)
  values (pid, p_tenant, emp, today, p_kind, at, br, dist, p_accuracy, st, why,
          attendance.receipt_code(pid, emp, at))
  returning * into r;
  return r;
end $$;

/* Pedido de ajuste do próprio colaborador. */
create function attendance.request_adjustment(p_tenant uuid, p_day date, p_kind text, p_at timestamptz,
                                              p_reason text, p_punch uuid default null)
returns uuid
language plpgsql security definer set search_path = '' as $$
declare emp uuid; aid uuid;
begin
  select id into emp from workforce.employees where tenant_id = p_tenant and user_id = (select auth.uid());
  if emp is null then raise exception 'Você não é colaborador desta empresa' using errcode = '42501'; end if;
  if not exists (select 1 from attendance.settings where tenant_id = p_tenant and enabled) then
    raise exception 'O ponto não está ligado nesta empresa' using errcode = 'P0001';
  end if;
  if p_day > attendance.local_date() or p_day < attendance.local_date() - 45 then
    raise exception 'Ajuste só para os últimos 45 dias' using errcode = 'P0001';
  end if;
  if attendance.local_date(p_at) <> p_day then
    raise exception 'O horário precisa ser do mesmo dia' using errcode = 'P0001';
  end if;
  if p_punch is not null and not exists (select 1 from attendance.punches where id = p_punch and tenant_id = p_tenant
                                           and employee_id = emp and work_date = p_day and superseded_by is null) then
    raise exception 'Marcação não encontrada' using errcode = 'P0001';
  end if;
  if exists (select 1 from attendance.adjustments where tenant_id = p_tenant and employee_id = emp
               and work_date = p_day and kind = p_kind and status = 'pending') then
    raise exception 'Já existe um pedido igual aguardando o gerente' using errcode = 'P0001';
  end if;
  insert into attendance.adjustments (tenant_id, employee_id, work_date, kind, proposed_at, punch_id, reason)
  values (p_tenant, emp, p_day, p_kind, p_at, p_punch, btrim(p_reason)) returning id into aid;
  return aid;
end $$;

/* O gerente (ou o RH) decide uma marcação pendente. */
create function attendance.decide_punch(p_punch uuid, p_approve boolean, p_note text default null)
returns attendance.punches
language plpgsql security definer set search_path = '' as $$
declare r attendance.punches;
begin
  select * into r from attendance.punches where id = p_punch for update;
  if r.id is null or not scheduling.can_manage_team(r.tenant_id, workforce.employee_team(r.tenant_id, r.employee_id)) then
    raise exception 'Marcação não encontrada' using errcode = '42501';
  end if;
  if workforce.is_self(r.tenant_id, r.employee_id) then
    raise exception 'Você não pode aprovar o próprio ponto' using errcode = '42501';
  end if;
  if r.status <> 'pending' then raise exception 'Essa marcação já foi decidida' using errcode = 'P0001'; end if;
  update attendance.punches set status = case when p_approve then 'approved' else 'rejected' end,
         decided_by = (select auth.uid()), decided_at = now(), decision_note = nullif(btrim(p_note), '')
   where id = p_punch returning * into r;
  return r;
end $$;

/* O gerente (ou o RH) decide um pedido de ajuste. Aprovado, vira marcação ao lado da original. */
create function attendance.decide_adjustment(p_adjustment uuid, p_approve boolean, p_note text default null)
returns attendance.adjustments
language plpgsql security definer set search_path = '' as $$
declare a attendance.adjustments; pid uuid := gen_random_uuid();
begin
  select * into a from attendance.adjustments where id = p_adjustment for update;
  if a.id is null or not scheduling.can_manage_team(a.tenant_id, workforce.employee_team(a.tenant_id, a.employee_id)) then
    raise exception 'Pedido não encontrado' using errcode = '42501';
  end if;
  if workforce.is_self(a.tenant_id, a.employee_id) then
    raise exception 'Você não pode aprovar o próprio ajuste' using errcode = '42501';
  end if;
  if a.status <> 'pending' then raise exception 'Esse pedido já foi decidido' using errcode = 'P0001'; end if;
  if p_approve then
    insert into attendance.punches (id, tenant_id, employee_id, work_date, kind, punched_at, branch_id, source,
                                    status, receipt, adjustment_id, decided_by, decided_at)
    values (pid, a.tenant_id, a.employee_id, a.work_date, a.kind, a.proposed_at,
            attendance.branch_for(a.tenant_id, a.employee_id, a.work_date), 'adjustment', 'approved',
            attendance.receipt_code(pid, a.employee_id, a.proposed_at), a.id, (select auth.uid()), now());
    if a.punch_id is not null then
      update attendance.punches set superseded_by = pid where id = a.punch_id;
    end if;
  end if;
  update attendance.adjustments set status = case when p_approve then 'approved' else 'rejected' end,
         decided_by = (select auth.uid()), decided_at = now(), decision_note = nullif(btrim(p_note), ''),
         created_punch = case when p_approve then pid end
   where id = p_adjustment returning * into a;
  return a;
end $$;

/* Assinatura do espelho do mês pelo próprio colaborador (o resumo é montado pela API). */
create function attendance.sign_mirror(p_tenant uuid, p_month date, p_summary jsonb) returns attendance.mirror_signatures
language plpgsql security definer set search_path = '' as $$
declare emp uuid; r attendance.mirror_signatures;
begin
  select id into emp from workforce.employees where tenant_id = p_tenant and user_id = (select auth.uid());
  if emp is null then raise exception 'Você não é colaborador desta empresa' using errcode = '42501'; end if;
  if p_month <> date_trunc('month', p_month)::date or p_month > date_trunc('month', attendance.local_date())::date then
    raise exception 'Mês inválido' using errcode = 'P0001';
  end if;
  insert into attendance.mirror_signatures (tenant_id, employee_id, month, summary, digest)
  values (p_tenant, emp, p_month, p_summary, encode(extensions.digest(p_summary::text, 'sha256'), 'hex'))
  returning * into r;
  return r;
end $$;

revoke all on function attendance.local_date(timestamptz), attendance.branch_for(uuid, uuid, date),
  attendance.next_kinds(uuid, uuid, date), attendance.receipt_code(uuid, uuid, timestamptz),
  attendance.punch(uuid, text, double precision, double precision, integer),
  attendance.request_adjustment(uuid, date, text, timestamptz, text, uuid),
  attendance.decide_punch(uuid, boolean, text), attendance.decide_adjustment(uuid, boolean, text),
  attendance.sign_mirror(uuid, date, jsonb), attendance.punch_immutable() from public, anon;
grant execute on function attendance.local_date(timestamptz), attendance.next_kinds(uuid, uuid, date),
  attendance.punch(uuid, text, double precision, double precision, integer),
  attendance.request_adjustment(uuid, date, text, timestamptz, text, uuid),
  attendance.decide_punch(uuid, boolean, text), attendance.decide_adjustment(uuid, boolean, text),
  attendance.sign_mirror(uuid, date, jsonb) to authenticated, service_role;
grant execute on function attendance.branch_for(uuid, uuid, date), attendance.receipt_code(uuid, uuid, timestamptz)
  to service_role;

-- ---------------------------------------------------------------- decisão pendente: preço
insert into platform.project_items (code, kind, area, title, summary, impact, blocks, options, status, priority, related, source, body_md) values
('DEC-PONTO-A', 'decision', 'comercial', 'Como cobrar o ponto dos colaboradores?',
 'O ponto (controle de presença ligado à escala) está pronto e é ligado pela empresa em Ponto. Hoje vale para todos os planos, sem cobrança, como piloto. O plano sugere um add-on por colaborador.',
 'attendance.settings.enabled por empresa; billing.plans.features ainda sem a chave "ponto".',
 'Cobrança do ponto e a trava por plano.',
 '[{"key":"addon","label":"Add-on por colaborador ativo no ponto","recommended":true,
    "description":"Valor por pessoa que marcou ponto no mês, somado à mensalidade. Só paga quem usa."},
   {"key":"plano","label":"Incluído nos planos Profissional e Rede","recommended":false,
    "description":"Mais simples de vender; vira argumento para subir de plano."}]',
 'open', 'medium', '{}', 'Plano: ponto dos colaboradores (20/12)',
 $md$
O ponto entra como **controle de presença**, não como ponto oficial (REP-P). A empresa mantém o ponto oficial dela.
Falta decidir o preço e se ele trava por plano. Enquanto isso, a empresa liga e usa sem custo.
$md$)
on conflict (code) do nothing;
