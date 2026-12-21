-- Financeiro, Fase 2, limpeza (contract) de ADR-005 e ADR-006.
-- 1. Dinheiro da cobrança só em centavos: as colunas em reais de planos, assinaturas e faturas saem, junto com os
--    gatilhos que as mantinham iguais. As funções do backoffice passam a ler centavos (mesma assinatura e retorno).
-- 2. Ids do gateway só em billing.external_references e billing.payment_attempts: saem provider_customer_id,
--    provider_subscription_id e provider_payment_id. A coluna provider (gateway de origem) fica.
-- Antes de apagar, garante que tudo o que estava nas colunas antigas está nas tabelas novas.

-- ------------------------------------------------------------------ carga de segurança (nada se perde)
insert into billing.payment_attempts (invoice_id, tenant_id, provider, environment, external_id, status, amount_cents,
                                      billing_type, invoice_url, bank_slip_url, created_at, updated_at)
select i.id, i.tenant_id, i.provider, case i.provider when 'simulated' then 'simulated' else 'sandbox' end,
       i.provider_payment_id, i.status, i.amount_cents, i.billing_type, i.invoice_url, i.bank_slip_url,
       i.created_at, i.updated_at
from billing.invoices i
where i.provider_payment_id is not null
  and not exists (select 1 from billing.payment_attempts a where a.external_id = i.provider_payment_id)
on conflict do nothing;

insert into billing.external_references (entity_type, entity_id, tenant_id, provider, environment, external_id)
select 'payment_attempt', id, tenant_id, provider, environment, external_id from billing.payment_attempts
on conflict do nothing;

insert into billing.external_references (entity_type, entity_id, tenant_id, provider, environment, external_id)
select 'customer', tenant_id, tenant_id, provider, case provider when 'simulated' then 'simulated' else 'sandbox' end,
       provider_customer_id
from billing.customers where provider_customer_id is not null
on conflict do nothing;

insert into billing.external_references (entity_type, entity_id, tenant_id, provider, environment, external_id)
select 'subscription', id, tenant_id, provider, case provider when 'simulated' then 'simulated' else 'sandbox' end,
       provider_subscription_id
from billing.subscriptions where provider_subscription_id is not null and provider is not null
on conflict do nothing;

do $$
begin
  if exists (select 1 from billing.invoices i where not exists
               (select 1 from billing.payment_attempts a where a.invoice_id = i.id)
             and i.provider_payment_id is not null) then
    raise exception 'fatura com cobrança no gateway sem tentativa: limpeza abortada';
  end if;
end $$;

-- ------------------------------------------------------------------ backoffice lê centavos
create or replace function platform.admin_overview()
 returns table(tenants integer, active_tenants integer, employees integer, professionals integer,
               active_professionals integer, pending_signups integer, open_opportunities integer,
               engagements_30d integer, gmv_30d numeric, commission_30d numeric, mrr_estimate numeric)
 language plpgsql stable security definer set search_path to ''
as $function$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select (select count(*)::int from platform.tenants),
         (select count(*)::int from platform.tenants where status = 'active'),
         (select count(*)::int from workforce.employees where status <> 'terminated'),
         (select count(*)::int from professionals.profiles),
         (select count(*)::int from professionals.profiles where status = 'active'),
         (select count(*)::int from platform.signups where status = 'pending'),
         (select count(*)::int from marketplace.opportunities where status = 'open'),
         (select count(*)::int from engagements.engagements where created_at > now() - interval '30 days'),
         (select coalesce(sum(agreed_rate), 0) from engagements.engagements
           where status = 'completed' and created_at > now() - interval '30 days'),
         (select coalesce(sum(agreed_rate * commission_rate), 0) from engagements.engagements
           where status = 'completed' and created_at > now() - interval '30 days'),
         (select coalesce(sum(greatest(pl.min_monthly_cents,
                                       s.seats * coalesce(s.price_per_employee_cents, pl.price_per_employee_cents))), 0)
                 / 100.0
            from billing.subscriptions s join billing.plans pl on pl.id = s.plan_id where s.status = 'active');
end $function$;

create or replace function platform.admin_tenants()
 returns table(tenant_id uuid, name text, slug text, status text, created_at timestamp with time zone,
               companies integer, employees integer, users integer, plan text, plan_name text,
               subscription_status text, seats integer, max_employees integer, ends_at timestamp with time zone,
               monthly_estimate numeric, opportunities_30d integer, gmv_30d numeric, account_manager_id uuid,
               account_manager_name text, sales_stage text, lead_source text, lost_reason text,
               stage_changed_at timestamp with time zone)
 language plpgsql stable security definer set search_path to ''
as $function$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select t.id, t.name, t.slug, t.status, t.created_at,
         (select count(*)::int from organization.companies c where c.tenant_id = t.id),
         (select count(*)::int from workforce.employees e where e.tenant_id = t.id and e.status <> 'terminated'),
         (select count(*)::int from identity.memberships m where m.tenant_id = t.id and m.active),
         s.plan_id, pl.name, s.status, s.seats, pl.max_employees, s.ends_at,
         case when pl.price_per_employee_cents is null then null
              else greatest(coalesce(pl.min_monthly_cents, 0),
                            s.seats * coalesce(s.price_per_employee_cents, pl.price_per_employee_cents)) / 100.0 end,
         (select count(*)::int from marketplace.opportunities o
           where o.tenant_id = t.id and o.created_at > now() - interval '30 days'),
         (select coalesce(sum(g.agreed_rate), 0) from engagements.engagements g
           where g.tenant_id = t.id and g.status = 'completed' and g.created_at > now() - interval '30 days'),
         t.account_manager_id, am.full_name, t.sales_stage, t.lead_source, t.lost_reason, t.stage_changed_at
  from platform.tenants t
  left join billing.subscriptions s on s.tenant_id = t.id and s.status <> 'cancelled'
  left join billing.plans pl on pl.id = s.plan_id
  left join identity.user_profiles am on am.user_id = t.account_manager_id
  order by t.created_at desc;
end $function$;

-- ------------------------------------------------------------------ fim da entrega 1 dos centavos
drop trigger plans_sync_cents on billing.plans;
drop trigger subscriptions_sync_cents on billing.subscriptions;
drop trigger invoices_sync_cents on billing.invoices;
drop function billing.plans_sync_cents();
drop function billing.subscriptions_sync_cents();
drop function billing.invoices_sync_cents();
drop function billing.sync_cents(numeric, bigint, numeric, bigint, boolean);

alter table billing.plans
  drop column price_per_employee,
  drop column min_monthly;
alter table billing.subscriptions
  drop column price_per_employee,
  drop column monthly_value,
  drop column pending_price_per_employee,
  drop column pending_monthly_value,
  drop column provider_subscription_id;
alter table billing.invoices
  drop column amount,
  drop column net_amount,
  drop column provider_payment_id;            -- leva junto a unicidade: agora é payment_attempts (provider, external_id)
alter table billing.customers
  drop column provider_customer_id;

comment on column billing.invoices.amount_cents is 'Valor em centavos (ADR-005).';
comment on table billing.external_references is
  'Id de cada registro em cada gateway e ambiente (ADR-006). Única fonte dos ids de cliente e assinatura no gateway.';

-- ------------------------------------------------------------------ Central do projeto
update platform.project_items set updated_at = now(),
  body_md = coalesce(body_md || E'\n\n', '')
         || '**Entrega 2 feita (21/12/2026).** Backoffice, onboarding e assistente leem centavos; as colunas em reais da '
         || 'cobrança e os gatilhos de sincronia saíram. Falta só o dinheiro do marketplace (Fase 5).'
where code = 'RISK-FIN-R11';

update platform.project_items set updated_at = now(),
  body_md = coalesce(body_md || E'\n\n', '')
         || '**Limpeza feita (21/12/2026).** As colunas `provider_*` saíram. A fatura é achada pela tentativa '
         || '(`payment_attempts`, único por gateway e id), e cliente e assinatura pelas referências externas.'
where code = 'ADR-006';
