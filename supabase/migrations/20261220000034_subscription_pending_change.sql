-- DEC-FIN-B (decidida em 20/12/2026): o plano atual continua valendo até o pagamento confirmar.
-- A contratação ou troca de plano fica guardada como mudança pendente (pending_*) e só é aplicada quando uma fatura
-- com o valor novo é paga. Quem nunca teve plano fica em "pending", sem acesso, até o primeiro pagamento.

alter table billing.subscriptions drop constraint subscriptions_status_check;
alter table billing.subscriptions add constraint subscriptions_status_check
  check (status in ('pending', 'trial', 'active', 'past_due', 'cancelled'));

alter table billing.subscriptions
  add column pending_plan_id             text references billing.plans (id),
  add column pending_seats               int check (pending_seats >= 0),
  add column pending_price_per_employee  numeric(10, 2),                  -- preço negociado (nulo = do plano)
  add column pending_monthly_value       numeric(10, 2),
  add column pending_since               timestamptz;

-- "pending" (nunca teve plano pago confirmado) não libera nada.
create or replace function billing.entitlements(p_tenant uuid)
returns table (plan_id text, plan_name text, kind text, status text, max_employees int, employees int,
               ends_at timestamptz, expired boolean, features jsonb, contact_sales boolean)
language sql stable security definer set search_path = '' as $$
  select p.id, p.name, p.kind, s.status, p.max_employees,
         (select count(*)::int from workforce.employees e where e.tenant_id = p_tenant and e.status <> 'terminated'),
         s.ends_at,
         (s.status in ('cancelled', 'pending') or (s.ends_at is not null and s.ends_at < now())
          or (s.status = 'past_due' and s.grace_until is not null and s.grace_until < now())),
         p.features, p.contact_sales
  from billing.subscriptions s join billing.plans p on p.id = s.plan_id
  where s.tenant_id = p_tenant and s.status <> 'cancelled'
  order by s.created_at desc limit 1
$$;

-- ---------------------------------------------------------------- central do projeto
update platform.project_items set status = 'decided', decision_option = 'mantem-atual', decided_at = now(), updated_at = now(),
  decision_md = 'O plano atual continua valendo até o pagamento confirmar. A mudança fica pendente e só é aplicada quando '
             || 'uma fatura com o valor novo é paga. Bloqueio total só para quem nunca teve plano.', blocks = null
where code = 'DEC-FIN-B';

update platform.project_items set status = 'accepted', decided_at = now(), updated_at = now(),
  decision_md = 'Carência em grace_until; mudança de plano pendente até o pagamento (DEC-FIN-B).'
where code = 'ADR-011';

update platform.project_items i set status = 'resolved', updated_at = now(),
  body_md = coalesce(i.body_md || E'\n\n', '') || '**Resolvido (DEC-FIN-B).** A contratação grava a mudança em pending_* sem '
         || 'mexer no plano vigente; o webhook de pagamento com o valor novo aplica a mudança e só então ativa. Uma fatura '
         || 'de contratação vencida não põe em atraso quem ainda está na demonstração.'
where i.code = 'RISK-FIN-R2';

insert into platform.project_items (code, kind, area, title, summary, impact, blocks, options, status, priority, related, source)
values ('DEC-FIN-F', 'decision', 'financeiro', 'Upgrade de quem já paga: esperar o próximo pagamento?',
 'Pela DEC-FIN-B, a troca de plano de um cliente que já paga só vale quando a fatura com o valor novo for paga. '
 || 'Num upgrade, o cliente pode esperar até o próximo vencimento (até um mês) para ter os recursos novos.',
 'Mudança pendente em billing.subscriptions (pending_*), webhook de pagamento e a tela de Assinatura.',
 null,
 '[{"key":"esperar","label":"Esperar o pagamento (como está)","description":"Mais seguro: nada é liberado sem pagamento. Upgrade pode demorar até o próximo vencimento.","recommended":false},
   {"key":"cobranca-avulsa","label":"Cobrar a diferença na hora","description":"Gera uma cobrança avulsa proporcional (pro rata) e libera quando ela for paga. Exige implementar a cobrança avulsa.","recommended":true},
   {"key":"liberar-upgrade","label":"Liberar upgrade de cliente em dia","description":"Cliente ativo e sem atraso recebe o upgrade na hora; a próxima fatura já vem com o valor novo. Downgrade continua esperando.","recommended":false}]',
 'open', 'medium', '{DEC-FIN-B,ADR-011}', 'Implementação da DEC-FIN-B');
