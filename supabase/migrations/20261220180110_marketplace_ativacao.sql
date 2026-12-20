-- Prioridade 4 do estudo escala × marketplace (docs/estudo-escala-e-marketplace.md, 5.1): o marketplace é outro
-- produto. Sai da lista de recursos do plano de escala, é ativado à parte pela empresa com aceite de termos
-- próprios e funciona sem assinatura da escala (vaga aberta à mão).

-- ---------------------------------------------------------------- termos do marketplace para empresas
alter table platform.legal_documents drop constraint legal_documents_kind_check;
alter table platform.legal_documents add constraint legal_documents_kind_check
  check (kind in ('terms', 'privacy', 'marketplace'));

-- Minuta: a parte de intermediação vem dos termos de uso vigentes (seção 4), para os dois textos não divergirem.
do $$
declare
  terms text;
  section4 text;
begin
  select body_md into terms from platform.legal_documents
   where kind = 'terms' and published_at is not null order by published_at desc limit 1;
  section4 := coalesce(substring(terms from '(## 4\..*?)\n## 5\.'), '');
  insert into platform.legal_documents (kind, version, title, summary, published_at, body_md)
  values ('marketplace', '1.0', 'Termos do marketplace para empresas',
          'Primeira versão: o marketplace é ativado à parte, sem mensalidade, com comissão por trabalho.', now(),
$md$> **Minuta para revisão jurídica.** Este texto descreve como o marketplace funciona e precisa ser revisado por um advogado antes do lançamento.

## 1. O que você está ativando

O marketplace da Tavat é um produto **separado** do sistema de escalas. Ele aproxima a sua empresa de profissionais
autônomos para **trabalhos pontuais**. Ativar o marketplace não muda a sua assinatura de escalas, e a escala
continua funcionando se você nunca ativar ou se desativar o marketplace.

- Quem ativa é um administrador da empresa, em nome dela. A Tavat registra quem aceitou estes termos e quando.
- Para publicar vagas, a empresa também precisa estar **verificada** pela Tavat (CNPJ e sócios).
- A empresa pode desativar o marketplace quando quiser. Vagas abertas continuam valendo até serem concluídas ou
  canceladas pelas regras de cancelamento.

## 2. Preço

O marketplace **não tem mensalidade**. A Tavat cobra uma comissão de intermediação por trabalho realizado,
informada antes de você publicar cada vaga, e emite nota fiscal de **serviço de intermediação**. A Tavat nunca
fatura "fornecimento de mão de obra".

## 3. Lacunas da sua escala

Se a sua empresa também usa a escala, ela pode levar os dados de uma lacuna (dia, horário e serviço) ao marketplace
sem redigitar. É uma conveniência: cada vaga nasce como rascunho e só é publicada quando você revisa e confirma.
A falta que já nasce na escala planejada (lacuna estrutural) vai ao marketplace por no máximo 3 semanas seguidas no
mesmo dia da semana. Necessidade permanente se resolve com contratação.

$md$ || section4);
end $$;

-- Os termos de uso gerais continuam pedindo aceite no login; os do marketplace só na ativação (a API filtra
-- o tipo em platform.legal_current).

-- ---------------------------------------------------------------- ativação por empresa
create table marketplace.activations (
  tenant_id        uuid primary key references platform.tenants (id) on delete cascade,
  document_id      uuid not null references platform.legal_documents (id),   -- termos do marketplace aceitos
  activated_by     uuid references auth.users (id) on delete set null,
  activated_at     timestamptz not null default now(),
  deactivated_by   uuid references auth.users (id) on delete set null,
  deactivated_at   timestamptz
);
alter table marketplace.activations enable row level security;
-- Equipe da empresa lê; só o backend grava (o admin ativa pela API, que registra o aceite).
create policy staff_read on marketplace.activations for select to authenticated
  using ((select marketplace.is_company_staff(tenant_id)));
create policy tenant_active on marketplace.activations as restrictive for all to authenticated
  using ((select platform.tenant_active(tenant_id))) with check ((select platform.tenant_active(tenant_id)));
grant select on marketplace.activations to authenticated;
grant all on marketplace.activations to service_role;

create function marketplace.tenant_enabled(p_tenant uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from marketplace.activations where tenant_id = p_tenant and deactivated_at is null)
$$;
revoke all on function marketplace.tenant_enabled(uuid) from public, anon;
grant execute on function marketplace.tenant_enabled(uuid) to authenticated;

-- Quem já usava o marketplace (tem vaga) fica ativado: aceitou a intermediação nos termos de uso 2.x.
insert into marketplace.activations (tenant_id, document_id, activated_at)
select distinct o.tenant_id,
       (select id from platform.legal_documents where kind = 'marketplace' and version = '1.0'), now()
from marketplace.opportunities o
on conflict do nothing;

-- Vaga só vai ao ar (nasce aberta ou sai do rascunho) com o marketplace ativado. Vaga que volta a ficar aberta
-- porque alguém cancelou não passa por aqui: desativar não derruba o que já estava publicado.
create function marketplace.check_opportunity_enabled() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.status = 'open' and (tg_op = 'INSERT' or old.status = 'draft')
     and not marketplace.tenant_enabled(new.tenant_id) then
    raise exception 'Ative o marketplace da empresa para publicar vagas' using errcode = 'check_violation';
  end if;
  return new;
end $$;
create trigger opportunities_enabled before insert or update of status on marketplace.opportunities
  for each row execute function marketplace.check_opportunity_enabled();

-- ---------------------------------------------------------------- fora do plano de escala
update billing.plans set features = features - 'marketplace' where features ? 'marketplace';

-- Feed do profissional: vale a ativação do marketplace, não a assinatura da escala.
create or replace function matching.feed(p_limit int default 50)
returns table (opportunity_id uuid, company text, title text, description text, area text, work_date date,
               start_time time, end_time time, daily_rate numeric, city text, state char(2),
               distance_km numeric, slots_left int, application_status text, company_verified boolean,
               fill_mode text, offered boolean, exclusive_until timestamptz, site_notes text)
language sql stable security definer set search_path = '' as $$
  select o.id, coalesce(c.trade_name, t.name), o.title, o.description, ar.name, o.work_date, o.start_time, o.end_time,
         o.daily_rate, o.city, o.state,
         round((extensions.st_distance(p.location, o.location) / 1000)::numeric, 1),
         o.slots - (select count(*)::int from engagements.engagements g
                    where g.opportunity_id = o.id and g.status <> 'cancelled'),
         (select a.status from marketplace.applications a where a.opportunity_id = o.id and a.professional_id = p.user_id),
         true, o.fill_mode, f.professional_id is not null,
         case when o.fill_mode = 'instant' and f.wave = 1 and now() < o.published_at + interval '2 minutes'
              then o.published_at + interval '2 minutes' end,
         o.site_notes
  from professionals.profiles p
  join marketplace.opportunities o on o.status = 'open' and o.work_date >= current_date
  join professionals.areas ar on ar.id = o.area_id
  join platform.tenants t on t.id = o.tenant_id and t.status = 'active'
  left join marketplace.offers f on f.opportunity_id = o.id and f.professional_id = p.user_id
  left join lateral (select trade_name from organization.companies c where c.tenant_id = o.tenant_id
                     order by created_at limit 1) c on true
  where p.user_id = (select auth.uid()) and p.status = 'active'
    and verification.tenant_verified(o.tenant_id)
    and marketplace.tenant_enabled(o.tenant_id)
    and exists (select 1 from professionals.profile_areas pa where pa.user_id = p.user_id and pa.area_id = o.area_id)
    and (o.location is null or p.location is null
         or extensions.st_dwithin(p.location, o.location, coalesce(p.max_distance_km, 15) * 1000))
    and not marketplace.is_employee_of(o.tenant_id)
    -- aceite imediato: na exclusividade só quem recebeu a oferta vê; quem disse "não posso" não vê mais
    and (o.fill_mode = 'review'
         or (f.declined_at is null
             and (marketplace.current_wave(o.fill_mode, o.published_at) = 3
                  or (f.professional_id is not null and f.wave <= marketplace.current_wave(o.fill_mode, o.published_at)))))
    -- vaga imediata que a pessoa já pegou (ou desfez) sai do feed; na de candidatura o estado aparece no card
    and (o.fill_mode = 'review'
         or not exists (select 1 from engagements.engagements g where g.opportunity_id = o.id and g.professional_id = p.user_id))
    -- diária mínima escolhida pelo profissional
    and not (p.hide_below_rate and p.daily_rate is not null and o.daily_rate < p.daily_rate)
    -- limite de recorrência com a mesma empresa (vagas em que já há candidatura continuam visíveis)
    and (marketplace.recurrence_block(p.user_id, o.tenant_id, o.work_date, o.start_time) is null
         or exists (select 1 from marketplace.applications a where a.opportunity_id = o.id and a.professional_id = p.user_id))
  order by (f.professional_id is not null and f.declined_at is null) desc, o.work_date, 12 nulls last
  limit p_limit
$$;
