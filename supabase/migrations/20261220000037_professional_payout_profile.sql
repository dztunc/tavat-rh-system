-- Dados para receber os repasses do marketplace (DEC-FIN-E): o necessário para o modelo 1 (Pix na chave CPF/CNPJ do
-- profissional) e para criar a subconta no modelo 2 (POST /v3/accounts do Asaas) sem pedir nada de novo depois.
-- Tabela separada do perfil: dado pessoal sensível, só o próprio profissional e a equipe Tavat (leitura) veem.
-- Empresas nunca leem esta tabela.

create table professionals.payout_profiles (
  user_id         uuid primary key references professionals.profiles (user_id) on delete cascade,
  birth_date      date not null check (birth_date > date '1900-01-01'),
  postal_code     char(8) not null check (postal_code ~ '^[0-9]{8}$'),
  street          text not null check (length(street) between 2 and 200),
  address_number  text not null check (length(address_number) between 1 and 20),     -- "S/N" é aceito
  complement      text check (length(complement) <= 100),
  district        text not null check (length(district) between 2 and 100),         -- bairro ("province" no Asaas)
  address_city    text not null check (length(address_city) between 2 and 100),
  address_state   char(2) not null check (address_state ~ '^[A-Z]{2}$'),
  monthly_income  numeric(12, 2) not null check (monthly_income > 0),               -- renda declarada ("incomeValue")
  mei_cnpj        char(14) check (mei_cnpj ~ '^[0-9]{14}$'),                         -- preenchido = é MEI
  pix_key_type    text not null default 'cpf' check (pix_key_type in ('cpf', 'cnpj')),
  pix_confirmed_at timestamptz not null,     -- a pessoa confirmou que o CPF (ou o CNPJ do MEI) é chave Pix dela
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  -- A chave Pix é sempre o documento do próprio titular: CNPJ só para MEI (titularidade garantida por construção).
  constraint payout_pix_cnpj_needs_mei check (pix_key_type = 'cpf' or mei_cnpj is not null)
);
comment on table professionals.payout_profiles is
  'Dados para repasse ao profissional (DEC-FIN-E). Chave Pix = CPF do cadastro ou CNPJ do MEI; nunca chave de terceiros.';

grant select, insert, update on professionals.payout_profiles to authenticated;
grant all on professionals.payout_profiles to service_role;
alter table professionals.payout_profiles enable row level security;

create policy owner_all on professionals.payout_profiles for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy staff_read on professionals.payout_profiles for select to authenticated
  using ((select identity.is_platform_admin(array['owner', 'finance', 'verification'])));

create trigger audit_payout_profiles after insert or update or delete on professionals.payout_profiles
  for each row execute function audit.capture();

-- ---------------------------------------------------------------- central do projeto
-- O produto chama de "profissional" (o Uber diz "motorista parceiro", o iFood "entregador parceiro"; ninguém diz freelancer).
update platform.project_items set updated_at = now(),
  title   = replace(replace(title, 'freelancers', 'profissionais'), 'freelancer', 'profissional'),
  summary = replace(replace(summary, 'freelancers', 'profissionais'), 'freelancer', 'profissional'),
  impact  = replace(replace(impact, 'freelancers', 'profissionais'), 'freelancer', 'profissional'),
  body_md = replace(replace(replace(body_md, 'freelancers', 'profissionais'), 'freelancer', 'profissional'), 'Freelancer', 'Profissional'),
  options = replace(replace(options::text, 'freelancers', 'profissionais'), 'freelancer', 'profissional')::jsonb
where code in ('DEC-FIN-E', 'RISK-FIN-R13', 'ADR-015');

update platform.project_items set updated_at = now(),
  body_md = body_md || $md$

## Cadastro preparado (20/12/2026)

A verificação do profissional agora pede **"Dados para receber"**, guardados em `professionals.payout_profiles`:
- data de nascimento (18 anos ou mais);
- endereço completo (CEP, rua, número, complemento, bairro, cidade, UF);
- renda mensal declarada;
- se é MEI (CNPJ validado);
- chave Pix: o próprio CPF, ou o CNPJ do MEI, confirmada pela pessoa.

São os campos que faltavam para o `POST /v3/accounts` do Asaas. Sem eles, a verificação não vai para análise, e sem verificação não há candidatura. A selfie do KYC do Asaas, no modelo 2, continua à parte.
$md$
where code = 'DEC-FIN-E';
