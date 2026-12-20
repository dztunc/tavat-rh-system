-- Fase 2: notificações dentro do app (o sino), push no celular e no navegador (Web Push, sem fornecedor) e
-- preferências por pessoa. O envio continua no worker: a API grava aqui e enfileira; nada sai direto da requisição.

grant usage on schema notification to authenticated;   -- só as tabelas abaixo; a fila (outbox) segue fechada

-- ---------------------------------------------------------------- caixa de entrada (o sino)
create table notification.inbox (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references auth.users (id) on delete cascade,
  tenant_id   uuid references platform.tenants (id) on delete cascade,
  kind        text not null,                    -- ex.: application_new, engagement_reminder_2h, schedule_published
  title       text not null,
  body        text not null,
  path        text,                             -- para onde o toque leva, dentro do app
  data        jsonb not null default '{}',
  read_at     timestamptz,
  pushed_at   timestamptz,
  created_at  timestamptz not null default now()
);
create index on notification.inbox (user_id, created_at desc);
create index on notification.inbox (user_id) where read_at is null;

-- ---------------------------------------------------------------- aparelhos com push ligado
create table notification.push_subscriptions (
  id            uuid primary key default gen_random_uuid(),
  user_id       uuid not null references auth.users (id) on delete cascade,
  endpoint      text not null unique,
  p256dh        text not null,
  auth          text not null,
  user_agent    text,
  failures      smallint not null default 0,
  last_used_at  timestamptz,
  created_at    timestamptz not null default now()
);
create index on notification.push_subscriptions (user_id);

-- ---------------------------------------------------------------- preferências
-- Push e e-mail podem ser desligados. Avisos obrigatórios (segurança, cobrança, verificação) saem mesmo assim.
create table notification.preferences (
  user_id     uuid primary key references auth.users (id) on delete cascade,
  push        boolean not null default true,
  email       boolean not null default true,
  whatsapp    boolean not null default true,
  quiet_start time,                               -- sem push entre quiet_start e quiet_end (fica só no sino)
  quiet_end   time,
  updated_at  timestamptz not null default now()
);

-- Avisos que só podem sair uma vez (lembretes de 24 h e 2 h, por exemplo).
create table notification.sent_once (
  key         text primary key,
  created_at  timestamptz not null default now()
);

-- Cada pessoa lê e marca como lidas as suas; inserir é só pelo backend (para ninguém criar aviso para outra pessoa).
alter table notification.inbox enable row level security;
alter table notification.push_subscriptions enable row level security;
alter table notification.preferences enable row level security;
alter table notification.sent_once enable row level security;
grant select, update (read_at) on notification.inbox to authenticated;
grant select, delete on notification.push_subscriptions to authenticated;
grant select, insert, update on notification.preferences to authenticated;
grant all on notification.inbox, notification.push_subscriptions, notification.preferences, notification.sent_once
  to service_role;
create policy own_read on notification.inbox for select to authenticated using (user_id = (select auth.uid()));
create policy own_mark on notification.inbox for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy own_subs on notification.push_subscriptions for select to authenticated using (user_id = (select auth.uid()));
create policy own_subs_del on notification.push_subscriptions for delete to authenticated using (user_id = (select auth.uid()));
create policy own_prefs on notification.preferences for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));

-- Limpeza: avisos lidos com mais de 90 dias somem (o worker chama todo dia).
create function notification.prune() returns int
language sql security definer set search_path = '' as $$
  with d as (delete from notification.inbox where read_at is not null and created_at < now() - interval '90 days' returning 1)
  select count(*)::int from d
$$;
revoke all on function notification.prune() from public, anon, authenticated;
