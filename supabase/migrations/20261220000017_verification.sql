-- Fase 2: verificação dos dois lados do marketplace.
-- Empresa (KYB): CNPJ consultado na Receita (BrasilAPI), vínculo de quem cadastra com o quadro de sócios e documentos.
-- Profissional (KYC): documento com foto (frente e verso), selfie e comprovante de endereço. Análise manual no
-- backoffice por enquanto; o adaptador (app/kyc.py) deixa pronto ligar um fornecedor depois.
-- Arquivos ficam num bucket privado do Supabase Storage. Só o backend (service role) lê e grava: a tela recebe o
-- arquivo pela API, que confere quem pode ver. Imagens são apagadas depois do prazo de retenção (LGPD); o resultado fica.

create schema if not exists verification;
grant usage on schema verification to authenticated, service_role;

-- ---------------------------------------------------------------- tipos de documento (configuráveis no backoffice)
create table verification.document_types (
  id               text primary key check (id ~ '^[a-z0-9_]{3,40}$'),
  name             text not null,
  subject          text not null check (subject in ('company', 'professional')),
  area_id          smallint references professionals.areas (id),      -- só para profissionais dessa área
  required         boolean not null default true,
  validity_months  smallint check (validity_months between 1 and 120),
  formats          text[] not null default '{pdf,jpg,png}',
  capture          text not null default 'upload' check (capture in ('upload', 'camera_document', 'camera_selfie')),
  review           text not null default 'manual' check (review in ('manual', 'provider')),
  description      text,
  active           boolean not null default true,
  sort             smallint not null default 100,
  created_at       timestamptz not null default now()
);

insert into verification.document_types (id, name, subject, required, validity_months, formats, capture, description, sort) values
  ('contrato_social', 'Contrato social ou certificado MEI', 'company', true, null, '{pdf,jpg,png}', 'upload',
   'Última alteração do contrato social, ou o CCMEI para MEI.', 10),
  ('comprovante_endereco_pj', 'Comprovante de endereço da empresa', 'company', true, 12, '{pdf,jpg,png}', 'upload',
   'Conta de consumo ou extrato com até 90 dias, no nome da empresa.', 20),
  ('documento_responsavel', 'Documento do responsável legal', 'company', true, null, '{pdf,jpg,png}', 'upload',
   'RG ou CNH de quem assina pela empresa. Se não for sócio, junte a procuração.', 30),
  ('procuracao', 'Procuração ou carta do sócio', 'company', false, null, '{pdf}', 'upload',
   'Só se quem cadastra não está no quadro de sócios da Receita.', 40),
  ('doc_foto_frente', 'Documento com foto (frente)', 'professional', true, null, '{jpg,png}', 'camera_document',
   'RG ou CNH, frente, sem plástico e sem reflexo.', 10),
  ('doc_foto_verso', 'Documento com foto (verso)', 'professional', true, null, '{jpg,png}', 'camera_document',
   'Verso do mesmo documento.', 20),
  ('selfie', 'Selfie', 'professional', true, null, '{jpg,png}', 'camera_selfie',
   'Rosto inteiro, de frente, sem óculos escuros nem boné, com boa luz.', 30),
  ('comprovante_endereco_pf', 'Comprovante de endereço', 'professional', true, 12, '{pdf,jpg,png}', 'upload',
   'Conta de consumo com até 90 dias. Pode estar no nome de parente que mora com você.', 40);

-- CNH para quem trabalha com entrega de veículos (logística).
insert into verification.document_types (id, name, subject, area_id, required, validity_months, formats, capture, description, sort)
select 'cnh_logistica', 'CNH válida', 'professional', id, true, 60, '{jpg,png,pdf}', 'camera_document',
       'Obrigatória para vagas de logística e entrega de veículos.', 50
from professionals.areas where slug = 'logistica';

-- ---------------------------------------------------------------- casos (um por empresa ou por profissional)
-- Estados: none (não verificado), pending (em análise), verified, rejected (pendente de correção),
--          expired (documento vencido), suspended (bloqueio manual).
create table verification.cases (
  id            uuid primary key default gen_random_uuid(),
  subject       text not null check (subject in ('company', 'professional')),
  tenant_id     uuid unique references platform.tenants (id) on delete cascade,
  user_id       uuid unique references identity.user_profiles (user_id) on delete cascade,
  status        text not null default 'none'
                check (status in ('none', 'pending', 'verified', 'rejected', 'expired', 'suspended')),
  data          jsonb not null default '{}',     -- consulta do CNPJ, conferência de sócio, resultado do fornecedor
  submitted_at  timestamptz,
  decided_at    timestamptz,
  decided_by    uuid references auth.users (id) on delete set null,
  decision_note text,
  updated_at    timestamptz not null default now(),
  created_at    timestamptz not null default now(),
  check ((subject = 'company') = (tenant_id is not null) and (subject = 'professional') = (user_id is not null))
);
create index on verification.cases (status, submitted_at);

create table verification.documents (
  id             uuid primary key default gen_random_uuid(),
  case_id        uuid not null references verification.cases (id) on delete cascade,
  type_id        text not null references verification.document_types (id),
  storage_path   text,                          -- null depois de apagado pela retenção
  mime           text not null,
  size_bytes     int not null,
  sha256         text not null,
  status         text not null default 'pending'
                 check (status in ('pending', 'approved', 'rejected', 'expired', 'replaced')),
  reject_reason  text,
  expires_at     date,
  uploaded_by    uuid references auth.users (id) on delete set null,
  uploaded_at    timestamptz not null default now(),
  decided_by     uuid references auth.users (id) on delete set null,
  decided_at     timestamptz,
  purged_at      timestamptz
);
create index on verification.documents (case_id, type_id) where status <> 'replaced';
create index on verification.documents (expires_at) where status = 'approved';

-- Motivos padrão de recusa (a análise escolhe um; texto livre opcional).
create table verification.reject_reasons (
  id    text primary key,
  text  text not null,
  sort  smallint not null default 100
);
insert into verification.reject_reasons (id, text, sort) values
  ('ilegivel', 'Imagem ilegível, cortada ou com reflexo', 10),
  ('nao_confere', 'Os dados não conferem com o cadastro', 20),
  ('vencido', 'Documento vencido', 30),
  ('tipo_errado', 'Não é o documento pedido', 40),
  ('selfie_nao_confere', 'A selfie não confere com a foto do documento', 50),
  ('endereco_antigo', 'Comprovante com mais de 90 dias', 60),
  ('sem_vinculo', 'Quem cadastrou não aparece como sócio e não há procuração', 70),
  ('cnpj_inativo', 'CNPJ com situação diferente de ativa na Receita', 80),
  ('outro', 'Outro motivo (veja a observação)', 99);

create trigger audit_verification_cases after insert or update or delete on verification.cases
  for each row execute function audit.capture();
create trigger audit_verification_documents after insert or update or delete on verification.documents
  for each row execute function audit.capture();
-- document_types tem código em texto (o gatilho de auditoria espera uuid): a API registra a mudança em audit.events.

-- Leitura: tipos e motivos são públicos para quem está logado; casos e documentos só pelo backend (sem políticas).
alter table verification.document_types enable row level security;
alter table verification.reject_reasons enable row level security;
alter table verification.cases enable row level security;
alter table verification.documents enable row level security;
grant select on verification.document_types, verification.reject_reasons to authenticated;
grant all on all tables in schema verification to service_role;
create policy read_all on verification.document_types for select to authenticated using (active);
create policy read_all on verification.reject_reasons for select to authenticated using (true);

-- ---------------------------------------------------------------- regras usadas no banco
create function verification.tenant_verified(p_tenant uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from verification.cases where tenant_id = p_tenant and status = 'verified')
$$;

create function verification.professional_verified(p_user uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from verification.cases where user_id = p_user and status = 'verified')
$$;

revoke all on function verification.tenant_verified(uuid), verification.professional_verified(uuid) from public, anon;
grant execute on function verification.tenant_verified(uuid), verification.professional_verified(uuid) to authenticated;

-- Vaga nova só de empresa verificada; candidatura só de profissional verificado.
create function marketplace.check_opportunity_verified() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if not verification.tenant_verified(new.tenant_id) then
    raise exception 'A empresa precisa estar verificada pela Tavat para publicar vagas no marketplace'
      using errcode = 'check_violation';
  end if;
  return new;
end $$;
create trigger opportunities_verified before insert on marketplace.opportunities
  for each row execute function marketplace.check_opportunity_verified();

create or replace function marketplace.check_application() returns trigger
language plpgsql security definer set search_path = '' as $$
declare o record;
begin
  select * into o from marketplace.opportunities where id = new.opportunity_id;
  if tg_op = 'INSERT' then
    if o.status <> 'open' or o.work_date < current_date then
      raise exception 'Vaga não está aberta' using errcode = 'check_violation';
    end if;
    if not platform.tenant_active(o.tenant_id) then
      raise exception 'Vaga não está aberta' using errcode = 'check_violation';
    end if;
    if not verification.professional_verified(new.professional_id) then
      raise exception 'Conclua a verificação da sua identidade para se candidatar' using errcode = 'check_violation';
    end if;
    if exists (select 1 from workforce.employees e
               join identity.user_profiles p on p.cpf = e.cpf
               where e.tenant_id = o.tenant_id and e.status <> 'terminated' and p.user_id = new.professional_id) then
      raise exception 'Você tem vínculo de emprego com esta empresa e não pode atuar como freela nela'
        using errcode = 'check_violation';
    end if;
  end if;
  return new;
end $$;

-- Feed: só vagas de empresas verificadas, com o selo para a tela; e o profissional vê se ele próprio está verificado.
drop function matching.feed(int);
create function matching.feed(p_limit int default 50)
returns table (opportunity_id uuid, company text, title text, description text, area text, work_date date,
               start_time time, end_time time, daily_rate numeric, city text, state char(2),
               distance_km numeric, slots_left int, application_status text, company_verified boolean)
language sql stable security definer set search_path = '' as $$
  select o.id, coalesce(c.trade_name, t.name), o.title, o.description, ar.name, o.work_date, o.start_time, o.end_time,
         o.daily_rate, o.city, o.state,
         round((extensions.st_distance(p.location, o.location) / 1000)::numeric, 1),
         o.slots - (select count(*)::int from engagements.engagements g
                    where g.opportunity_id = o.id and g.status <> 'cancelled'),
         (select a.status from marketplace.applications a where a.opportunity_id = o.id and a.professional_id = p.user_id),
         true
  from professionals.profiles p
  join marketplace.opportunities o on o.status = 'open' and o.work_date >= current_date
  join professionals.areas ar on ar.id = o.area_id
  join platform.tenants t on t.id = o.tenant_id and t.status = 'active'
  left join lateral (select trade_name from organization.companies c where c.tenant_id = o.tenant_id
                     order by created_at limit 1) c on true
  where p.user_id = (select auth.uid()) and p.status = 'active'
    and verification.tenant_verified(o.tenant_id)
    and not coalesce((select e.expired from billing.entitlements(o.tenant_id) e), false)
    and coalesce((select (e.features ->> 'marketplace')::boolean from billing.entitlements(o.tenant_id) e), true)
    and exists (select 1 from professionals.profile_areas pa where pa.user_id = p.user_id and pa.area_id = o.area_id)
    and (o.location is null or p.location is null
         or extensions.st_dwithin(p.location, o.location, coalesce(p.max_distance_km, 15) * 1000))
    and not marketplace.is_employee_of(o.tenant_id)
  order by o.work_date, 12 nulls last
  limit p_limit
$$;
revoke all on function matching.feed(int) from public, anon;
grant execute on function matching.feed(int) to authenticated;

-- Candidatos sugeridos à empresa: só profissionais verificados.
create or replace function matching.candidates(p_opportunity uuid, p_limit int default 50)
returns table (professional_id uuid, display_name text, headline text, daily_rate numeric,
               distance_km numeric, avg_rating numeric, jobs_done int, applied boolean)
language plpgsql stable security definer set search_path = '' as $$
declare o marketplace.opportunities;
begin
  select * into o from marketplace.opportunities where id = p_opportunity;
  if o.id is null or not marketplace.is_company_staff(o.tenant_id) then
    raise exception 'Sem permissão' using errcode = 'insufficient_privilege';
  end if;
  return query
  select p.user_id, matching.display_name(p.user_id), p.headline, p.daily_rate,
         round((extensions.st_distance(p.location, o.location) / 1000)::numeric, 1),
         r.avg_rating, r.jobs_done,
         exists (select 1 from marketplace.applications a where a.opportunity_id = o.id and a.professional_id = p.user_id)
  from professionals.profiles p
  join professionals.profile_areas pa on pa.user_id = p.user_id and pa.area_id = o.area_id
  cross join lateral matching.rating(p.user_id) r
  where p.status = 'active'
    and verification.professional_verified(p.user_id)
    and (o.location is null or p.location is null
         or extensions.st_dwithin(p.location, o.location, coalesce(p.max_distance_km, 15) * 1000))
    and matching.is_available(p.user_id, o.work_date, o.start_time, o.end_time)
    and not exists (select 1 from workforce.employees e join identity.user_profiles up on up.cpf = e.cpf
                    where e.tenant_id = o.tenant_id and e.status <> 'terminated' and up.user_id = p.user_id)
  order by 8 desc, r.avg_rating desc nulls last, 5 asc nulls last
  limit p_limit;
end $$;

-- ---------------------------------------------------------------- arquivos: bucket privado
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('verification', 'verification', false, 10485760, array['image/jpeg', 'image/png', 'image/webp', 'application/pdf'])
on conflict (id) do nothing;
-- Sem políticas em storage.objects para este bucket: usuários comuns não leem nem gravam direto.
