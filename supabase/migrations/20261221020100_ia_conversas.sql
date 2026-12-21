-- Conversas com os assistentes de IA (docs/plano-ia-assistente-geral.md, fase 3). Guardadas por 90 dias, decisão de
-- 20/12/2026, e apagadas pelo worker (daily_cleanup). Servem para continuar a conversa sem perder o que as ferramentas
-- trouxeram e para auditar o que a IA respondeu.
--
-- O conteúdo fica como a API devolveu (texto, chamadas e resultados de ferramentas, blocos de raciocínio) e nunca é
-- editado: o modelo confere se o histórico reenviado é o mesmo que ele produziu.
--
-- Cada pessoa lê só as próprias conversas. A API grava pelo backend.

create table platform.ai_conversations (
  id          uuid primary key default gen_random_uuid(),
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  user_id     uuid not null references identity.user_profiles (user_id) on delete cascade,
  tenant_id   uuid references platform.tenants (id) on delete cascade,
  use         text not null check (use in ('assistant', 'admin_assistant', 'docs')),
  title       text not null check (length(title) between 1 and 120),
  turns       int not null default 0 check (turns >= 0)
);
create index ai_conversations_owner on platform.ai_conversations (user_id, use, updated_at desc);
create index ai_conversations_updated on platform.ai_conversations (updated_at);

create table platform.ai_messages (
  id               bigint generated always as identity primary key,
  conversation_id  uuid not null references platform.ai_conversations (id) on delete cascade,
  created_at       timestamptz not null default now(),
  role             text not null check (role in ('user', 'assistant')),
  content          jsonb not null
);
create index ai_messages_conversation on platform.ai_messages (conversation_id, id);

alter table platform.ai_conversations enable row level security;
alter table platform.ai_messages enable row level security;

create policy own_read on platform.ai_conversations for select to authenticated
  using (user_id = (select auth.uid()));
create policy own_read on platform.ai_messages for select to authenticated
  using (exists (select 1 from platform.ai_conversations c
                 where c.id = conversation_id and c.user_id = (select auth.uid())));
grant select on platform.ai_conversations, platform.ai_messages to authenticated;
grant all on platform.ai_conversations, platform.ai_messages to service_role;

-- Apaga as conversas sem atividade há mais de p_days dias. Só o worker chama.
create function platform.ai_purge_conversations(p_days int default 90) returns int
language plpgsql volatile security definer set search_path = '' as $$
declare n int;
begin
  delete from platform.ai_conversations where updated_at < now() - make_interval(days => greatest(p_days, 1));
  get diagnostics n = row_count;
  return n;
end $$;
revoke all on function platform.ai_purge_conversations(int) from public, anon, authenticated;
