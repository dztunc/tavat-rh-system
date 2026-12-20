-- Fase 2: chegada (check-in), falta, cancelamento simétrico e reserva paga.
-- Regras em docs/marketplace-regras.md (7 e 7.1) e docs/modelo-intermediacao.md (4.5 e 4.7), com os ajustes do
-- anexo (2.3 e 2.4): as consequências valem para os dois lados e são compensatórias, nunca disciplinares. Quem cancela
-- tarde ou falta perde a prioridade da onda 1 por um tempo; a empresa que cancela tarde paga parte da diária. A reserva
-- é disponibilidade paga, opcional e restrita ao horário da vaga.
-- Valores devidos ficam registrados aqui; a cobrança e o repasse são do módulo financeiro (Fase 5).

-- ---------------------------------------------------------------- parâmetros (configuráveis, como os limites)
alter table marketplace.rules
  add column checkin_radius_m          int not null default 200 check (checkin_radius_m between 50 and 2000),
  add column checkin_early_min         int not null default 15  check (checkin_early_min between 0 and 120),
  add column late_after_min            int not null default 15  check (late_after_min between 0 and 120),
  add column no_show_after_min         int not null default 60  check (no_show_after_min between 15 and 240),
  add column free_cancel_hours         int not null default 24  check (free_cancel_hours between 1 and 168),
  add column company_late_cancel_pct   numeric(5, 2) not null default 50 check (company_late_cancel_pct between 0 and 100),
  add column late_cancel_hold_days     int not null default 7   check (late_cancel_hold_days between 0 and 90),
  add column no_show_hold_days         int not null default 30  check (no_show_hold_days between 0 and 180),
  add column no_show_review_count      int not null default 3   check (no_show_review_count between 1 and 20),
  add column reserve_fee_pct           numeric(5, 2) not null default 20 check (reserve_fee_pct between 0 and 100),
  add column reserve_release_hours     int not null default 12  check (reserve_release_hours between 0 and 72),
  add column reserve_activation_hours  int not null default 2   check (reserve_activation_hours between 0 and 24),
  add column reserve_response_min      int not null default 30  check (reserve_response_min between 5 and 240),
  add column max_reserves_week         int not null default 2   check (max_reserves_week between 0 and 7);

-- Percentual da reserva por cliente (decidido: 20%, configurável por cliente). Nulo = o padrão das regras.
alter table marketplace.activations
  add column reserve_fee_pct numeric(5, 2) check (reserve_fee_pct between 0 and 100);

-- Postos de reserva por vaga (opcional; 0 = sem reserva).
alter table marketplace.opportunities
  add column reserve_slots smallint not null default 0 check (reserve_slots between 0 and 20);

-- Início da vaga como instante (as datas e horas das vagas são de Brasília).
create function marketplace.starts_at(p_date date, p_start time) returns timestamptz
language sql immutable set search_path = '' as $$
  select (p_date + p_start) at time zone 'America/Sao_Paulo'
$$;

-- ---------------------------------------------------------------- código de chegada
-- Fica fora da tabela de vagas, que o profissional lê: só a equipe da empresa vê o código.
create table marketplace.checkin_codes (
  opportunity_id uuid primary key references marketplace.opportunities (id) on delete cascade,
  tenant_id      uuid not null,
  code           char(4) not null default lpad(floor(random() * 10000)::int::text, 4, '0')
);
alter table marketplace.checkin_codes enable row level security;
grant select on marketplace.checkin_codes to authenticated;
grant all on marketplace.checkin_codes to service_role;
create policy staff_read on marketplace.checkin_codes for select to authenticated
  using ((select marketplace.is_company_staff(tenant_id)));

create function marketplace.new_checkin_code() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into marketplace.checkin_codes (opportunity_id, tenant_id) values (new.id, new.tenant_id)
  on conflict do nothing;
  return new;
end $$;
create trigger opportunity_checkin_code after insert on marketplace.opportunities
  for each row execute function marketplace.new_checkin_code();
insert into marketplace.checkin_codes (opportunity_id, tenant_id)
  select id, tenant_id from marketplace.opportunities on conflict do nothing;

-- ---------------------------------------------------------------- trabalho: chegada, saída e valores devidos
alter table engagements.engagements
  add column check_in_method     text check (check_in_method in ('geo', 'code', 'company')),
  add column check_in_distance_m int,
  add column late                boolean not null default false,
  add column check_out_by        text check (check_out_by in ('professional', 'company')),
  add column worked_minutes      int check (worked_minutes >= 0),
  add column dismissed_at        timestamptz,
  add column no_show_at          timestamptz,
  add column no_show_by          text check (no_show_by in ('company', 'system')),
  -- quanto a empresa deve ao profissional por cancelar tarde (parte da diária) ou dispensar quem chegou (diária cheia)
  add column company_owes        numeric(10, 2) not null default 0 check (company_owes >= 0);

-- ---------------------------------------------------------------- prioridade da onda 1
-- Consequência compensatória (4.5): quem cancela tarde ou falta não recebe a oferta exclusiva da onda 1 por um
-- tempo. Continua vendo e aceitando vagas nas ondas 2 e 3. Nada de suspensão automática.
create table marketplace.priority_holds (
  id              uuid primary key default gen_random_uuid(),
  professional_id uuid not null references professionals.profiles (user_id) on delete cascade,
  engagement_id   uuid references engagements.engagements (id) on delete set null,
  reason          text not null check (reason in ('late_cancel', 'no_show')),
  until           timestamptz not null,
  created_at      timestamptz not null default now()
);
create index on marketplace.priority_holds (professional_id, until desc);
alter table marketplace.priority_holds enable row level security;
grant select on marketplace.priority_holds to authenticated;
grant all on marketplace.priority_holds to service_role;
create policy own_read on marketplace.priority_holds for select to authenticated
  using (professional_id = (select auth.uid()));

create function marketplace.hold(p_pro uuid, p_engagement uuid, p_reason text) returns void
language sql security definer set search_path = '' as $$
  insert into marketplace.priority_holds (professional_id, engagement_id, reason, until)
  select p_pro, p_engagement, p_reason,
         now() + make_interval(days => case when p_reason = 'no_show' then r.no_show_hold_days
                                            else r.late_cancel_hold_days end)
  from marketplace.rules r
  where (case when p_reason = 'no_show' then r.no_show_hold_days else r.late_cancel_hold_days end) > 0
$$;
revoke all on function marketplace.hold(uuid, uuid, text) from public, anon, authenticated;

-- Comparecimento do profissional nos últimos 90 dias (para ele e para a revisão da Tavat).
create function marketplace.attendance(p_pro uuid)
returns table (done_90d int, no_shows_90d int, late_cancels_90d int, priority_until timestamptz, review_needed boolean)
language sql stable security definer set search_path = '' as $$
  select (select count(*)::int from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
           where g.professional_id = p_pro and g.status = 'completed' and o.work_date > current_date - 90),
         (select count(*)::int from engagements.engagements g
           where g.professional_id = p_pro and g.status = 'no_show' and g.no_show_at > now() - interval '90 days'),
         (select count(*)::int from marketplace.priority_holds h
           where h.professional_id = p_pro and h.reason = 'late_cancel' and h.created_at > now() - interval '90 days'),
         (select max(until) from marketplace.priority_holds h where h.professional_id = p_pro and h.until > now()),
         (select count(*) from engagements.engagements g
           where g.professional_id = p_pro and g.status = 'no_show' and g.no_show_at > now() - interval '90 days')
           >= (select no_show_review_count from marketplace.rules)
  where p_pro = (select auth.uid()) or (select identity.is_platform_admin()) or auth.uid() is null
$$;
revoke all on function marketplace.attendance(uuid) from public, anon;
grant execute on function marketplace.attendance(uuid) to authenticated;

-- ---------------------------------------------------------------- reserva paga
-- reserved: disponível no horário da vaga · released: o profissional liberou sem custo (até 12 h antes)
-- activation_pending: foi acionado e tem 30 min para responder · activated: aceitou e virou trabalho
-- declined: não atendeu ao acionamento, perde o valor (sem efeito no ranking) · expired: passou a hora limite sem
-- acionamento, o valor é devido.
create table marketplace.reserves (
  id              uuid primary key default gen_random_uuid(),
  tenant_id       uuid not null,
  opportunity_id  uuid not null references marketplace.opportunities (id) on delete cascade,
  professional_id uuid not null references professionals.profiles (user_id),
  fee             numeric(10, 2) not null check (fee >= 0),
  status          text not null default 'reserved'
                  check (status in ('reserved', 'released', 'activation_pending', 'activated', 'declined', 'expired')),
  activated_at    timestamptz,
  responded_at    timestamptz,
  ended_at        timestamptz,
  engagement_id   uuid references engagements.engagements (id),
  created_at      timestamptz not null default now(),
  unique (opportunity_id, professional_id)
);
create index on marketplace.reserves (professional_id, status);
create index on marketplace.reserves (opportunity_id, status);
alter table marketplace.reserves enable row level security;
grant select on marketplace.reserves to authenticated;
grant all on marketplace.reserves to service_role;
create policy own_or_staff on marketplace.reserves for select to authenticated
  using (professional_id = (select auth.uid()) or (select marketplace.is_company_staff(tenant_id)));
create policy tenant_active on marketplace.reserves as restrictive for all to authenticated
  using ((select platform.tenant_active(tenant_id)));

-- Valor devido da reserva: disponibilidade contratada, paga com ou sem acionamento.
create function marketplace.reserve_fee_due(p_status text, p_fee numeric) returns numeric
language sql immutable set search_path = '' as $$
  select case when p_status in ('reserved', 'activation_pending', 'activated', 'expired') then p_fee else 0 end
$$;

-- ---------------------------------------------------------------- sem dois compromissos no mesmo horário
-- A reserva bloqueia só o horário da vaga (4.7), igual a um trabalho.
create or replace function engagements.check_overlap() returns trigger
language plpgsql security definer set search_path = '' as $$
declare o marketplace.opportunities;
begin
  if new.status not in ('confirmed', 'checked_in') then return new; end if;
  select * into o from marketplace.opportunities where id = new.opportunity_id;
  if exists (
    select 1 from engagements.engagements g join marketplace.opportunities x on x.id = g.opportunity_id
    where g.professional_id = new.professional_id and g.id <> new.id and g.status in ('confirmed', 'checked_in')
      and x.work_date = o.work_date and x.start_time < o.end_time and o.start_time < x.end_time)
  or exists (
    select 1 from marketplace.reserves r join marketplace.opportunities x on x.id = r.opportunity_id
    where r.professional_id = new.professional_id and r.opportunity_id <> new.opportunity_id
      and r.status in ('reserved', 'activation_pending')
      and x.work_date = o.work_date and x.start_time < o.end_time and o.start_time < x.end_time) then
    raise exception 'Você já tem um compromisso neste horário' using errcode = 'check_violation';
  end if;
  return new;
end $$;

-- A reserva conta no limite de recorrência com a empresa (anexo 2.2 e 2.3).
create or replace function marketplace.recurrence(p_pro uuid, p_tenant uuid, p_date date, p_start time default null)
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
  with mine as (
    select o.work_date, o.start_time
      from engagements.engagements g join marketplace.opportunities o on o.id = g.opportunity_id
     where g.professional_id = p_pro and g.tenant_id = p_tenant and g.status <> 'cancelled'
    union all
    select o.work_date, o.start_time
      from marketplace.reserves r join marketplace.opportunities o on o.id = r.opportunity_id
     where r.professional_id = p_pro and r.tenant_id = p_tenant
       and r.status in ('reserved', 'activation_pending', 'expired'))
  select coalesce(array_agg(m.work_date), '{}'),
         coalesce(array_agg(m.work_date) filter (where p_start is not null and m.start_time = p_start), '{}'),
         coalesce(array_agg(distinct date_trunc('week', m.work_date)::date), '{}')
    into days, slots, weeks
    from mine m;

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

-- ---------------------------------------------------------------- chegada pelo profissional
-- Pelo app, a até 200 m da unidade (quando a vaga tem unidade com localização) ou pelo código de 4 dígitos que o
-- gerente mostra. Abre 15 min antes do início e fecha quando vira falta (60 min depois). Depois de 15 min, atraso.
create function matching.check_in(p_engagement uuid, p_lat double precision default null,
                                  p_lng double precision default null, p_code text default null)
returns text
language plpgsql security definer set search_path = '' as $$
declare
  g engagements.engagements;
  o marketplace.opportunities;
  r marketplace.rules;
  starts timestamptz;
  site extensions.geography;
  dist int;
  method text;
begin
  select * into g from engagements.engagements where id = p_engagement and professional_id = (select auth.uid())
    for update;
  if g.id is null then raise exception 'Trabalho não encontrado' using errcode = 'no_data_found'; end if;
  if g.status <> 'confirmed' then
    raise exception 'Este trabalho não está aguardando chegada' using errcode = 'check_violation';
  end if;
  select * into o from marketplace.opportunities where id = g.opportunity_id;
  select * into r from marketplace.rules;
  starts := marketplace.starts_at(o.work_date, o.start_time);
  if now() < starts - make_interval(mins => r.checkin_early_min) then
    raise exception 'A chegada abre % minutos antes do início', r.checkin_early_min using errcode = 'check_violation';
  end if;
  if now() > starts + make_interval(mins => r.no_show_after_min) then
    raise exception 'O prazo de chegada acabou. Fale com a empresa.' using errcode = 'check_violation';
  end if;

  if p_code is not null and length(trim(p_code)) > 0 then
    if not exists (select 1 from marketplace.checkin_codes c where c.opportunity_id = o.id and c.code = trim(p_code)) then
      raise exception 'Código incorreto. Confira com o gerente do local.' using errcode = 'check_violation';
    end if;
    method := 'code';
  elsif p_lat is not null and p_lng is not null then
    select b.location into site from organization.branches b where b.id = o.branch_id;
    if site is null then
      raise exception 'Este local não tem localização cadastrada. Use o código que o gerente mostra.'
        using errcode = 'check_violation';
    end if;
    dist := round(extensions.st_distance(site, extensions.st_point(p_lng, p_lat)::extensions.geography));
    if dist > r.checkin_radius_m then
      raise exception 'Você está a % m do local. A chegada pelo app vale a até % m; ou use o código do gerente.',
        dist, r.checkin_radius_m using errcode = 'check_violation';
    end if;
    method := 'geo';
  else
    raise exception 'Envie sua localização ou o código do gerente' using errcode = 'check_violation';
  end if;

  update engagements.engagements
     set status = 'checked_in', check_in_at = now(), check_in_method = method, check_in_distance_m = dist,
         late = now() > starts + make_interval(mins => r.late_after_min)
   where id = g.id;
  return method;
end $$;
revoke all on function matching.check_in(uuid, double precision, double precision, text) from public, anon;
grant execute on function matching.check_in(uuid, double precision, double precision, text) to authenticated;

-- Saída pelo profissional: registra as horas reais. A empresa conclui o trabalho (ou o sistema, depois).
create or replace function matching.professional_action(p_engagement uuid, p_action text, p_rating int default null,
                                                        p_comment text default null) returns text
language plpgsql security definer set search_path = '' as $$
declare g engagements.engagements;
begin
  select * into g from engagements.engagements where id = p_engagement and professional_id = (select auth.uid());
  if g.id is null then raise exception 'Trabalho não encontrado' using errcode = 'no_data_found'; end if;
  if p_action = 'check_out' and g.status = 'checked_in' and g.check_out_at is null then
    update engagements.engagements set check_out_at = now(), check_out_by = 'professional',
           worked_minutes = (extract(epoch from now() - g.check_in_at) / 60)::int
     where id = g.id;
  elsif p_action = 'review' and g.status = 'completed' and p_rating between 1 and 5 then
    insert into reputation.reviews (tenant_id, engagement_id, reviewer, rating, comment, created_by)
    values (g.tenant_id, g.id, 'professional', p_rating, p_comment, (select auth.uid()));
  else
    raise exception 'Ação % não permitida no status %', p_action, g.status using errcode = 'check_violation';
  end if;
  return p_action;
end $$;

-- ---------------------------------------------------------------- cancelamento pelo profissional
-- Depois dos 5 minutos de "desfazer". Com mais de 24 h, sem consequência. Com menos, perde a prioridade da onda 1
-- por 7 dias. Devolve se foi tarde, para a API acionar a reserva e avisar a empresa.
create function marketplace.professional_cancel(p_engagement uuid, p_reason text default null)
returns table (opportunity_id uuid, late boolean)
language plpgsql security definer set search_path = '' as $$
declare
  g engagements.engagements;
  o marketplace.opportunities;
  r marketplace.rules;
  is_late boolean;
begin
  select * into g from engagements.engagements where id = p_engagement and professional_id = (select auth.uid())
    for update;
  if g.id is null then raise exception 'Trabalho não encontrado' using errcode = 'no_data_found'; end if;
  if g.status <> 'confirmed' then
    raise exception 'Só dá para cancelar antes da chegada' using errcode = 'check_violation';
  end if;
  select * into o from marketplace.opportunities where id = g.opportunity_id;
  select * into r from marketplace.rules;
  if now() >= marketplace.starts_at(o.work_date, o.start_time) then
    raise exception 'O trabalho já começou. Fale com a empresa.' using errcode = 'check_violation';
  end if;
  is_late := marketplace.starts_at(o.work_date, o.start_time) - now() < make_interval(hours => r.free_cancel_hours);
  update engagements.engagements set status = 'cancelled', cancelled_at = now(), cancelled_by = 'professional',
         cancel_reason = coalesce(nullif(trim(p_reason), ''), 'Cancelado pelo profissional')
   where id = g.id;
  update marketplace.applications set status = 'withdrawn' where id = g.application_id;
  if is_late then
    perform marketplace.hold(g.professional_id, g.id, 'late_cancel');
  end if;
  return query select o.id, is_late;
end $$;
revoke all on function marketplace.professional_cancel(uuid, text) from public, anon;
grant execute on function marketplace.professional_cancel(uuid, text) to authenticated;

-- ---------------------------------------------------------------- reserva: aceitar, liberar, responder
create function marketplace.reserve_accept(p_opportunity uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  uid uuid := (select auth.uid());
  o marketplace.opportunities;
  r marketplace.rules;
  pct numeric;
  taken int;
  msg text;
  rid uuid;
begin
  select * into o from marketplace.opportunities where id = p_opportunity for update;
  select * into r from marketplace.rules;
  if o.id is null or o.reserve_slots = 0 or o.status not in ('open', 'filled') then
    raise exception 'Reserva não encontrada' using errcode = 'no_data_found';
  end if;
  if now() > marketplace.starts_at(o.work_date, o.start_time) - make_interval(hours => r.reserve_activation_hours) then
    raise exception 'O prazo para reservar esta vaga acabou' using errcode = 'check_violation';
  end if;
  taken := (select count(*) from marketplace.reserves x where x.opportunity_id = o.id
             and x.status in ('reserved', 'activation_pending'));
  if taken >= o.reserve_slots then
    raise exception 'As reservas desta vaga já foram preenchidas' using errcode = 'check_violation';
  end if;
  if not exists (select 1 from professionals.profiles where user_id = uid and status = 'active')
     or not verification.professional_verified(uid) then
    raise exception 'Conclua seu perfil e a verificação para reservar' using errcode = 'check_violation';
  end if;
  if exists (select 1 from engagements.engagements g where g.opportunity_id = o.id and g.professional_id = uid
              and g.status <> 'cancelled') then
    raise exception 'Você já tem este trabalho' using errcode = 'check_violation';
  end if;
  if exists (select 1 from workforce.employees e join identity.user_profiles up on up.cpf = e.cpf
              where e.tenant_id = o.tenant_id and e.status <> 'terminated' and up.user_id = uid) then
    raise exception 'Você faz parte da equipe desta empresa' using errcode = 'check_violation';
  end if;
  if (select count(*) from marketplace.reserves x join marketplace.opportunities y on y.id = x.opportunity_id
       where x.professional_id = uid and x.status not in ('released', 'declined')
         and date_trunc('week', y.work_date) = date_trunc('week', o.work_date)) >= r.max_reserves_week then
    raise exception 'Você já tem % reservas nesta semana, o limite por semana', r.max_reserves_week
      using errcode = 'check_violation';
  end if;
  msg := marketplace.recurrence_block(uid, o.tenant_id, o.work_date, o.start_time);
  if msg is not null then raise exception '%', msg using errcode = 'check_violation'; end if;
  if exists (
    select 1 from engagements.engagements g join marketplace.opportunities x on x.id = g.opportunity_id
     where g.professional_id = uid and g.status in ('confirmed', 'checked_in')
       and x.work_date = o.work_date and x.start_time < o.end_time and o.start_time < x.end_time)
  or exists (
    select 1 from marketplace.reserves y join marketplace.opportunities x on x.id = y.opportunity_id
     where y.professional_id = uid and y.status in ('reserved', 'activation_pending')
       and x.work_date = o.work_date and x.start_time < o.end_time and o.start_time < x.end_time) then
    raise exception 'Você já tem um compromisso neste horário' using errcode = 'check_violation';
  end if;
  pct := coalesce((select a.reserve_fee_pct from marketplace.activations a where a.tenant_id = o.tenant_id),
                  r.reserve_fee_pct);
  insert into marketplace.reserves (tenant_id, opportunity_id, professional_id, fee)
  values (o.tenant_id, o.id, uid, round(o.daily_rate * pct / 100, 2))
  on conflict (opportunity_id, professional_id) do nothing
  returning id into rid;
  if rid is null then
    raise exception 'Você já reservou esta vaga antes' using errcode = 'check_violation';
  end if;
  return rid;
end $$;

create function marketplace.reserve_release(p_reserve uuid) returns void
language plpgsql security definer set search_path = '' as $$
declare x marketplace.reserves; o marketplace.opportunities; r marketplace.rules;
begin
  select * into x from marketplace.reserves where id = p_reserve and professional_id = (select auth.uid()) for update;
  if x.id is null then raise exception 'Reserva não encontrada' using errcode = 'no_data_found'; end if;
  if x.status <> 'reserved' then
    raise exception 'Esta reserva não está mais disponível para liberar' using errcode = 'check_violation';
  end if;
  select * into o from marketplace.opportunities where id = x.opportunity_id;
  select * into r from marketplace.rules;
  if now() > marketplace.starts_at(o.work_date, o.start_time) - make_interval(hours => r.reserve_release_hours) then
    raise exception 'Dá para liberar sem custo até % h antes do início', r.reserve_release_hours
      using errcode = 'check_violation';
  end if;
  update marketplace.reserves set status = 'released', ended_at = now() where id = x.id;
end $$;

-- Aceitar o acionamento cria o trabalho. Recusar ou não responder só faz perder o valor da reserva.
create function marketplace.reserve_respond(p_reserve uuid, p_accept boolean) returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  x marketplace.reserves;
  o marketplace.opportunities;
  r marketplace.rules;
  app uuid;
  eng uuid;
begin
  select * into x from marketplace.reserves where id = p_reserve and professional_id = (select auth.uid()) for update;
  if x.id is null then raise exception 'Reserva não encontrada' using errcode = 'no_data_found'; end if;
  select * into r from marketplace.rules;
  if x.status <> 'activation_pending' or now() > x.activated_at + make_interval(mins => r.reserve_response_min) then
    raise exception 'Este acionamento não está mais aberto' using errcode = 'check_violation';
  end if;
  if not p_accept then
    update marketplace.reserves set status = 'declined', responded_at = now(), ended_at = now() where id = x.id;
    return null;
  end if;
  select * into o from marketplace.opportunities where id = x.opportunity_id for update;
  if (select count(*) from engagements.engagements where opportunity_id = o.id and status <> 'cancelled') >= o.slots then
    update marketplace.reserves set status = 'reserved', activated_at = null where id = x.id;
    raise exception 'O posto já foi preenchido. Sua reserva continua valendo.' using errcode = 'check_violation';
  end if;
  -- a vaga fica "preenchida" enquanto a reserva é acionada, para ninguém pegar o posto; com a linha travada,
  -- ela volta a "aberta" só para a candidatura do reserva passar pelas travas de sempre (verificação, recorrência)
  update marketplace.opportunities set status = 'open' where id = o.id and status = 'filled';
  select id into app from marketplace.applications where opportunity_id = o.id and professional_id = x.professional_id;
  if app is null then
    insert into marketplace.applications (tenant_id, opportunity_id, professional_id, status, decided_at)
    values (o.tenant_id, o.id, x.professional_id, 'accepted', now()) returning id into app;
  else
    update marketplace.applications set status = 'accepted', decided_at = now() where id = app;
  end if;
  -- a reserva sai antes de o trabalho entrar, para a trava de horário não contar os dois
  update marketplace.reserves set status = 'activated', responded_at = now(), ended_at = now() where id = x.id;
  insert into engagements.engagements (tenant_id, opportunity_id, application_id, professional_id, agreed_rate)
  values (o.tenant_id, o.id, app, x.professional_id, o.daily_rate) returning id into eng;
  update marketplace.reserves set engagement_id = eng where id = x.id;
  if (select count(*) from engagements.engagements where opportunity_id = o.id and status <> 'cancelled') >= o.slots then
    update marketplace.opportunities set status = 'filled' where id = o.id and status = 'open';
  end if;
  return eng;
end $$;

-- Aciona a próxima reserva da vaga (quem reservou primeiro). Só o backend chama: depois de um cancelamento do
-- profissional ou pela empresa. Antes da hora limite (2 h antes do início).
create function marketplace.reserve_activate(p_opportunity uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare o marketplace.opportunities; r marketplace.rules; rid uuid;
begin
  select * into o from marketplace.opportunities where id = p_opportunity;
  select * into r from marketplace.rules;
  if o.id is null or now() > marketplace.starts_at(o.work_date, o.start_time)
                               - make_interval(hours => r.reserve_activation_hours) then
    return null;
  end if;
  -- só aciona com posto livre e sem outro acionamento em aberto
  if (select count(*) from engagements.engagements where opportunity_id = o.id and status <> 'cancelled') >= o.slots
     or exists (select 1 from marketplace.reserves where opportunity_id = o.id and status = 'activation_pending') then
    return null;
  end if;
  update marketplace.reserves set status = 'activation_pending', activated_at = now()
   where id = (select id from marketplace.reserves where opportunity_id = o.id and status = 'reserved'
                order by created_at limit 1 for update skip locked)
  returning id into rid;
  return rid;
end $$;

revoke all on function marketplace.reserve_accept(uuid), marketplace.reserve_release(uuid),
  marketplace.reserve_respond(uuid, boolean) from public, anon;
grant execute on function marketplace.reserve_accept(uuid), marketplace.reserve_release(uuid),
  marketplace.reserve_respond(uuid, boolean) to authenticated;
revoke all on function marketplace.reserve_activate(uuid) from public, anon, authenticated;

-- Vagas com reserva aberta compatíveis com o profissional (mesmos critérios das ofertas, sem as ondas).
create function matching.reserve_feed()
returns table (opportunity_id uuid, company text, title text, area text, work_date date, start_time time,
               end_time time, daily_rate numeric, fee numeric, city text, distance_km numeric, reserves_left int,
               release_until timestamptz, activation_until timestamptz)
language sql stable security definer set search_path = '' as $$
  select o.id, coalesce(c.trade_name, t.name), o.title, ar.name, o.work_date, o.start_time, o.end_time, o.daily_rate,
         round(o.daily_rate * coalesce(a.reserve_fee_pct, ru.reserve_fee_pct) / 100, 2), o.city,
         round((extensions.st_distance(p.location, o.location) / 1000)::numeric, 1),
         o.reserve_slots - (select count(*)::int from marketplace.reserves x
                             where x.opportunity_id = o.id and x.status in ('reserved', 'activation_pending')),
         marketplace.starts_at(o.work_date, o.start_time) - make_interval(hours => ru.reserve_release_hours),
         marketplace.starts_at(o.work_date, o.start_time) - make_interval(hours => ru.reserve_activation_hours)
  from professionals.profiles p
  cross join marketplace.rules ru
  join marketplace.opportunities o on o.status in ('open', 'filled') and o.reserve_slots > 0
       and o.work_date >= current_date
  join professionals.profile_areas pa on pa.user_id = p.user_id and pa.area_id = o.area_id
  join professionals.areas ar on ar.id = o.area_id
  join platform.tenants t on t.id = o.tenant_id and t.status = 'active'
  left join marketplace.activations a on a.tenant_id = o.tenant_id
  left join lateral (select trade_name from organization.companies c where c.tenant_id = o.tenant_id
                     order by created_at limit 1) c on true
  where p.user_id = (select auth.uid()) and p.status = 'active'
    and marketplace.tenant_enabled(o.tenant_id)
    and now() < marketplace.starts_at(o.work_date, o.start_time) - make_interval(hours => ru.reserve_activation_hours)
    and (o.location is null or p.location is null
         or extensions.st_dwithin(p.location, o.location, coalesce(p.max_distance_km, 15) * 1000))
    and o.reserve_slots > (select count(*) from marketplace.reserves x
                            where x.opportunity_id = o.id and x.status in ('reserved', 'activation_pending'))
    and not exists (select 1 from marketplace.reserves x where x.opportunity_id = o.id and x.professional_id = p.user_id)
    and not exists (select 1 from engagements.engagements g where g.opportunity_id = o.id
                     and g.professional_id = p.user_id and g.status <> 'cancelled')
  order by o.work_date, o.start_time
  limit 50
$$;
revoke all on function matching.reserve_feed() from public, anon;
grant execute on function matching.reserve_feed() to authenticated;

create function matching.my_reserves()
returns table (reserve_id uuid, opportunity_id uuid, status text, fee numeric, fee_due numeric, company text, title text,
               work_date date, start_time time, end_time time, city text, release_until timestamptz,
               respond_until timestamptz)
language sql stable security definer set search_path = '' as $$
  select x.id, o.id, x.status, x.fee, marketplace.reserve_fee_due(x.status, x.fee), coalesce(c.trade_name, t.name),
         o.title, o.work_date, o.start_time, o.end_time, o.city,
         marketplace.starts_at(o.work_date, o.start_time) - make_interval(hours => ru.reserve_release_hours),
         case when x.status = 'activation_pending' then x.activated_at + make_interval(mins => ru.reserve_response_min) end
  from marketplace.reserves x
  cross join marketplace.rules ru
  join marketplace.opportunities o on o.id = x.opportunity_id
  join platform.tenants t on t.id = x.tenant_id
  left join lateral (select trade_name from organization.companies c where c.tenant_id = x.tenant_id
                     order by created_at limit 1) c on true
  where x.professional_id = (select auth.uid())
  order by o.work_date desc, o.start_time desc
$$;
revoke all on function matching.my_reserves() from public, anon;
grant execute on function matching.my_reserves() to authenticated;

-- O que o profissional vê dos seus trabalhos agora inclui chegada, atraso e o que a empresa deve.
drop function matching.my_engagements();
create function matching.my_engagements()
returns table (engagement_id uuid, status text, company text, title text, work_date date, start_time time,
               end_time time, city text, agreed_rate numeric, reviewed boolean, undo_until timestamptz,
               cancelled_by text, check_in_at timestamptz, check_out_at timestamptz, late boolean,
               company_owes numeric, starts_at timestamptz, checkin_opens_at timestamptz, geo_checkin boolean,
               free_cancel_until timestamptz)
language sql stable security definer set search_path = '' as $$
  select g.id, g.status, coalesce(c.trade_name, t.name), o.title, o.work_date, o.start_time, o.end_time, o.city,
         g.agreed_rate,
         exists (select 1 from reputation.reviews r where r.engagement_id = g.id and r.reviewer = 'professional'),
         case when g.status = 'confirmed' and g.created_at > now() - interval '5 minutes'
              then g.created_at + interval '5 minutes' end,
         g.cancelled_by, g.check_in_at, g.check_out_at, g.late, g.company_owes,
         marketplace.starts_at(o.work_date, o.start_time),
         marketplace.starts_at(o.work_date, o.start_time) - make_interval(mins => ru.checkin_early_min),
         exists (select 1 from organization.branches b where b.id = o.branch_id and b.location is not null),
         marketplace.starts_at(o.work_date, o.start_time) - make_interval(hours => ru.free_cancel_hours)
  from engagements.engagements g
  cross join marketplace.rules ru
  join marketplace.opportunities o on o.id = g.opportunity_id
  join platform.tenants t on t.id = g.tenant_id
  left join lateral (select trade_name from organization.companies c where c.tenant_id = g.tenant_id
                     order by created_at limit 1) c on true
  where g.professional_id = (select auth.uid())
  order by o.work_date desc
$$;
revoke all on function matching.my_engagements() from public, anon;
grant execute on function matching.my_engagements() to authenticated;

-- ---------------------------------------------------------------- varredura (o worker chama a cada 5 minutos)
-- 1) sem chegada 60 min depois do início: falta (pelo sistema), com a perda de prioridade;
-- 2) reserva sem acionamento na hora limite: termina, valor devido;
-- 3) acionamento sem resposta em 30 min: termina sem valor.
-- Devolve o que mudou, para o worker avisar as pessoas.
create function marketplace.sweep()
returns table (kind text, id uuid, tenant_id uuid, professional_id uuid, opportunity_id uuid)
language plpgsql security definer set search_path = '' as $$
declare r marketplace.rules;
begin
  select * into r from marketplace.rules;

  return query
  with late as (
    update engagements.engagements g set status = 'no_show', no_show_at = now(), no_show_by = 'system'
      from marketplace.opportunities o
     where o.id = g.opportunity_id and g.status = 'confirmed'
       and now() > marketplace.starts_at(o.work_date, o.start_time) + make_interval(mins => r.no_show_after_min)
    returning g.id, g.tenant_id, g.professional_id, g.opportunity_id)
  select 'no_show'::text, l.id, l.tenant_id, l.professional_id, l.opportunity_id from late l;

  perform marketplace.hold(h.professional_id, h.id, 'no_show')
     from engagements.engagements h
    where h.status = 'no_show' and h.no_show_by = 'system' and h.no_show_at > now() - interval '1 minute'
      and not exists (select 1 from marketplace.priority_holds p where p.engagement_id = h.id);

  return query
  with ended as (
    update marketplace.reserves x set status = 'expired', ended_at = now()
      from marketplace.opportunities o
     where o.id = x.opportunity_id and x.status = 'reserved'
       and now() > marketplace.starts_at(o.work_date, o.start_time) - make_interval(hours => r.reserve_activation_hours)
    returning x.id, x.tenant_id, x.professional_id, x.opportunity_id)
  select 'reserve_expired'::text, e.id, e.tenant_id, e.professional_id, e.opportunity_id from ended e;

  return query
  with silent as (
    update marketplace.reserves x set status = 'declined', ended_at = now()
     where x.status = 'activation_pending' and now() > x.activated_at + make_interval(mins => r.reserve_response_min)
    returning x.id, x.tenant_id, x.professional_id, x.opportunity_id)
  select 'reserve_unanswered'::text, s.id, s.tenant_id, s.professional_id, s.opportunity_id from silent s;
end $$;
revoke all on function marketplace.sweep() from public, anon, authenticated;
