-- Fase 1: central de notificações (WhatsApp pela Meta, e-mail pelo Resend) e termos versionados.

create schema if not exists notification;
grant usage on schema notification to service_role;

-- Fila de envio. O worker manda e registra o resultado. O conteúdo sensível (código) fica em `secret`
-- só até o envio: depois é apagado, e o registro guarda apenas canal, modelo, destino mascarado e status.
create table notification.outbox (
  id                   uuid primary key default gen_random_uuid(),
  created_at           timestamptz not null default now(),
  tenant_id            uuid references platform.tenants (id) on delete set null,
  user_id              uuid references auth.users (id) on delete set null,
  channel              text not null check (channel in ('whatsapp', 'email', 'simulated')),
  to_address           text not null,
  template             text not null,
  params               jsonb not null default '{}',
  secret               text,
  status               text not null default 'pending' check (status in ('pending', 'sent', 'failed')),
  attempts             int not null default 0,
  provider_message_id  text,
  error                text,
  sent_at              timestamptz
);
create index on notification.outbox (status, created_at) where status = 'pending';
create index on notification.outbox (user_id, created_at desc);
alter table notification.outbox enable row level security;      -- sem políticas: só o backend acessa
grant all on notification.outbox to service_role;

-- ---------------------------------------------------------------- termos e privacidade
create table platform.legal_documents (
  id            uuid primary key default gen_random_uuid(),
  kind          text not null check (kind in ('terms', 'privacy')),
  version       text not null,
  title         text not null,
  body_md       text not null,
  summary       text,                          -- o que mudou nesta versão (mostrado no aceite)
  published_at  timestamptz,
  created_by    uuid references auth.users (id) on delete set null,
  created_at    timestamptz not null default now(),
  unique (kind, version)
);
create table identity.legal_acceptances (
  user_id      uuid not null references auth.users (id) on delete cascade,
  document_id  uuid not null references platform.legal_documents (id),
  accepted_at  timestamptz not null default now(),
  ip           inet,
  user_agent   text check (length(user_agent) <= 300),
  primary key (user_id, document_id)
);
alter table platform.legal_documents enable row level security;
alter table identity.legal_acceptances enable row level security;
grant select on platform.legal_documents to anon, authenticated;
create policy published_read on platform.legal_documents for select to anon, authenticated using (published_at is not null);
grant select on identity.legal_acceptances to authenticated;
create policy own_read on identity.legal_acceptances for select to authenticated using (user_id = (select auth.uid()));

-- Versão vigente de cada documento.
create view platform.legal_current with (security_invoker = true) as
  select distinct on (kind) id, kind, version, title, summary, published_at
  from platform.legal_documents where published_at is not null
  order by kind, published_at desc;
grant select on platform.legal_current to anon, authenticated;

-- Versão 1: minutas para revisão jurídica (o texto deve ser validado por um advogado antes de ir ao ar).
insert into platform.legal_documents (kind, version, title, summary, published_at, body_md) values
('terms', '1.0', 'Termos de uso', 'Primeira versão.', now(), $md$
> **Minuta para revisão jurídica.** Este texto descreve como a plataforma funciona hoje e precisa ser revisado por um advogado antes do lançamento.

## 1. Quem somos

A Tavat oferece um sistema para montar escalas de trabalho (RH e gerentes), um espaço para colaboradores consultarem a própria escala e um marketplace que liga empresas a profissionais que querem renda extra.

## 2. Conta e acesso

- O acesso é pessoal, por CPF e senha. Não compartilhe sua senha.
- Você é responsável pelas ações feitas com a sua conta.
- A empresa que contrata a Tavat decide quem da equipe dela tem acesso e com qual papel.

## 3. Uso permitido

Use a Tavat apenas para organizar escalas, consultar a sua escala e, no marketplace, oferecer ou contratar diárias de forma lícita. É proibido tentar acessar dados de outras empresas ou pessoas, automatizar acessos sem autorização ou usar a plataforma para fraude.

## 4. Marketplace

- A Tavat aproxima empresas e profissionais. O combinado de cada diária (valor, horário, local e tarefa) é entre a empresa e o profissional.
- Os dois lados se avaliam depois de cada trabalho.
- Hoje o pagamento da diária é feito pela empresa diretamente ao profissional.

## 5. Planos e pagamento

Os planos, limites e preços aparecem na contratação. Demonstrações e POCs têm prazo e limite de pessoas. Assinaturas em atraso podem ter o acesso limitado.

## 6. Suspensão

A Tavat pode suspender contas ou empresas que violem estes termos ou a lei, avisando sempre que possível.

## 7. Alterações

Quando estes termos mudarem, você verá a nova versão e precisará aceitá-la para continuar.

## 8. Contato

Dúvidas: contato@tavat.com.br.
$md$),
('privacy', '1.0', 'Política de privacidade', 'Primeira versão.', now(), $md$
> **Minuta para revisão jurídica.** Este texto descreve como os dados são tratados hoje e precisa ser revisado por um advogado e pelo encarregado de dados (DPO) antes do lançamento.

## 1. Que dados tratamos

- **Conta:** CPF, nome, telefone e e-mail.
- **Colaboradores:** os dados que a empresa importa (matrícula, cargo, equipe, ausências) e a escala.
- **Profissionais do marketplace:** cidade, áreas, disponibilidade, valor da diária, trabalhos e avaliações.
- **Uso:** registros de acesso e de alterações (auditoria).

## 2. Para que usamos

Montar e mostrar escalas, ligar vagas a profissionais compatíveis, enviar códigos de acesso e avisos, cobrar as assinaturas e manter a plataforma segura.

## 3. Quem vê o quê

- Cada empresa vê apenas os próprios dados.
- A equipe Tavat não tem acesso automático aos dados pessoais dos colaboradores das empresas.
- A empresa só vê o nome completo e o telefone de um profissional depois de escolhê-lo para uma vaga.

## 4. Com quem compartilhamos

Com fornecedores necessários para operar o serviço: hospedagem e banco de dados, envio de WhatsApp (Meta) e de e-mail (Resend) e cobrança (Asaas). Não vendemos dados.

## 5. Seus direitos (LGPD)

Você pode pedir acesso, correção, portabilidade e exclusão dos seus dados, e revogar consentimentos, pelo contato abaixo.

## 6. Retenção

Guardamos os dados enquanto a conta estiver ativa e pelo prazo exigido por lei depois disso.

## 7. Contato do encarregado

privacidade@tavat.com.br.
$md$);

-- Quem cadastrou pela landing já aceitou: registra o aceite das versões vigentes para essas contas.
insert into identity.legal_acceptances (user_id, document_id, accepted_at)
select s.user_id, d.id, coalesce(s.activated_at, now())
from platform.signups s cross join platform.legal_current d
where s.status = 'activated' and s.user_id is not null
on conflict do nothing;
