-- Financeiro, Fase 2, etapa 3 (ADR-005, RISK-FIN-R11, DEC-FIN-A): dinheiro em centavos (bigint).
-- Entrega 1 de 2 (expand): colunas *_cents ao lado das colunas em reais, preenchidas a partir delas. O código do
-- financeiro passa a ler e gravar centavos. Um gatilho mantém as duas iguais em qualquer escrita, nos dois sentidos,
-- para quem ainda lê ou grava reais (funções do backoffice, seed, onboarding) continuar certo.
-- Entrega 2 (contract, depois): esses leitores passam a centavos e as colunas em reais e os gatilhos saem.
-- Nada é apagado aqui.

-- ------------------------------------------------------------------ colunas e carga
alter table billing.plans
  add column price_per_employee_cents bigint check (price_per_employee_cents >= 0),
  add column min_monthly_cents        bigint not null default 0 check (min_monthly_cents >= 0);

alter table billing.subscriptions
  add column price_per_employee_cents         bigint check (price_per_employee_cents >= 0),
  add column monthly_value_cents              bigint check (monthly_value_cents >= 0),
  add column pending_price_per_employee_cents bigint check (pending_price_per_employee_cents >= 0),
  add column pending_monthly_value_cents      bigint check (pending_monthly_value_cents >= 0);

alter table billing.invoices
  add column amount_cents     bigint,
  add column net_amount_cents bigint;

-- round() em numeric arredonda metade para longe do zero, como o Python (Decimal ROUND_HALF_UP).
update billing.plans set price_per_employee_cents = round(price_per_employee * 100),
                         min_monthly_cents = round(min_monthly * 100);
update billing.subscriptions set price_per_employee_cents = round(price_per_employee * 100),
                                 monthly_value_cents = round(monthly_value * 100),
                                 pending_price_per_employee_cents = round(pending_price_per_employee * 100),
                                 pending_monthly_value_cents = round(pending_monthly_value * 100);
update billing.invoices set amount_cents = round(amount * 100), net_amount_cents = round(net_amount * 100);
alter table billing.invoices alter column amount_cents set not null;

-- ------------------------------------------------------------------ sincronia reais <-> centavos (só na entrega 1)
-- Regra: na inserção, vale o que veio preenchido (centavos ganham se vierem os dois). Na alteração, vale a coluna
-- que mudou (centavos ganham se mudarem as duas).
create function billing.sync_cents(n numeric, c bigint, old_n numeric, old_c bigint, is_insert boolean,
                                   out n_out numeric, out c_out bigint)
language plpgsql immutable set search_path = '' as $$
begin
  n_out := n; c_out := c;
  if (is_insert and c is not null) or (not is_insert and c is distinct from old_c) then
    n_out := c / 100.0;
  elsif (is_insert and n is not null) or (not is_insert and n is distinct from old_n) then
    c_out := round(n * 100);
  end if;
end $$;
comment on function billing.sync_cents is 'Entrega 1 dos centavos (ADR-005): mantém reais e centavos iguais. Sai na entrega 2.';

create function billing.plans_sync_cents() returns trigger language plpgsql set search_path = '' as $$
declare ins boolean := tg_op = 'INSERT';
begin
  select n_out, c_out into new.price_per_employee, new.price_per_employee_cents from billing.sync_cents(
    new.price_per_employee, new.price_per_employee_cents,
    case when ins then null else old.price_per_employee end, case when ins then null else old.price_per_employee_cents end, ins);
  -- min_monthly_cents tem default 0: na inserção, quem grava só reais não pode perder o valor para o default.
  if ins and new.min_monthly_cents = 0 and coalesce(new.min_monthly, 0) <> 0 then
    new.min_monthly_cents := round(new.min_monthly * 100);
  else
    select n_out, c_out into new.min_monthly, new.min_monthly_cents from billing.sync_cents(
      new.min_monthly, new.min_monthly_cents,
      case when ins then null else old.min_monthly end, case when ins then null else old.min_monthly_cents end, ins);
  end if;
  return new;
end $$;

create function billing.subscriptions_sync_cents() returns trigger language plpgsql set search_path = '' as $$
declare ins boolean := tg_op = 'INSERT';
begin
  select n_out, c_out into new.price_per_employee, new.price_per_employee_cents from billing.sync_cents(
    new.price_per_employee, new.price_per_employee_cents,
    case when ins then null else old.price_per_employee end, case when ins then null else old.price_per_employee_cents end, ins);
  select n_out, c_out into new.monthly_value, new.monthly_value_cents from billing.sync_cents(
    new.monthly_value, new.monthly_value_cents,
    case when ins then null else old.monthly_value end, case when ins then null else old.monthly_value_cents end, ins);
  select n_out, c_out into new.pending_price_per_employee, new.pending_price_per_employee_cents from billing.sync_cents(
    new.pending_price_per_employee, new.pending_price_per_employee_cents,
    case when ins then null else old.pending_price_per_employee end,
    case when ins then null else old.pending_price_per_employee_cents end, ins);
  select n_out, c_out into new.pending_monthly_value, new.pending_monthly_value_cents from billing.sync_cents(
    new.pending_monthly_value, new.pending_monthly_value_cents,
    case when ins then null else old.pending_monthly_value end,
    case when ins then null else old.pending_monthly_value_cents end, ins);
  return new;
end $$;

create function billing.invoices_sync_cents() returns trigger language plpgsql set search_path = '' as $$
declare ins boolean := tg_op = 'INSERT';
begin
  select n_out, c_out into new.amount, new.amount_cents from billing.sync_cents(
    new.amount, new.amount_cents,
    case when ins then null else old.amount end, case when ins then null else old.amount_cents end, ins);
  select n_out, c_out into new.net_amount, new.net_amount_cents from billing.sync_cents(
    new.net_amount, new.net_amount_cents,
    case when ins then null else old.net_amount end, case when ins then null else old.net_amount_cents end, ins);
  return new;
end $$;

create trigger plans_sync_cents before insert or update on billing.plans
  for each row execute function billing.plans_sync_cents();
create trigger subscriptions_sync_cents before insert or update on billing.subscriptions
  for each row execute function billing.subscriptions_sync_cents();
create trigger invoices_sync_cents before insert or update on billing.invoices
  for each row execute function billing.invoices_sync_cents();

-- A coluna em reais de invoices é NOT NULL: com o gatilho, quem grava só centavos também passa.
-- (O gatilho BEFORE roda antes da checagem de NOT NULL.)

comment on column billing.invoices.amount_cents is 'Valor em centavos (ADR-005). A coluna amount (reais) sai na entrega 2.';
comment on column billing.subscriptions.monthly_value_cents is 'Mensalidade em centavos (ADR-005).';
comment on column billing.plans.price_per_employee_cents is 'Preço por colaborador em centavos (ADR-005).';
