-- Uso da IA (docs/plano-ia-assistente-geral.md, fase 1): uma linha por pergunta feita a um assistente, com tokens,
-- cache, duração e resultado. Nunca guarda o texto da conversa. A API grava pelo backend; a equipe Tavat lê só
-- agregado, pela função abaixo.

create table platform.ai_usage (
  id                  bigint generated always as identity primary key,
  created_at          timestamptz not null default now(),
  use                 text not null check (use in ('assistant', 'admin_assistant', 'docs', 'onboarding')),
  tenant_id           uuid references platform.tenants (id) on delete set null,
  user_id             uuid references identity.user_profiles (user_id) on delete set null,
  model               text,
  iterations          int not null default 0 check (iterations >= 0),
  input_tokens        int not null default 0 check (input_tokens >= 0),
  output_tokens       int not null default 0 check (output_tokens >= 0),
  cache_read_tokens   int not null default 0 check (cache_read_tokens >= 0),
  cache_write_tokens  int not null default 0 check (cache_write_tokens >= 0),
  duration_ms         int not null default 0 check (duration_ms >= 0),
  outcome             text not null check (outcome in ('ok', 'empty', 'refusal', 'error')),
  stop_reason         text
);
create index ai_usage_created on platform.ai_usage (created_at desc);
create index ai_usage_tenant on platform.ai_usage (tenant_id, created_at desc) where tenant_id is not null;
alter table platform.ai_usage enable row level security;   -- sem políticas: grava pelo backend, lê pela função

-- Resumo por empresa e assistente nos últimos p_days dias. cache_hit_pct é a parte da entrada lida do cache.
create function platform.admin_ai_usage(p_days int default 30)
returns table (tenant_id uuid, tenant_name text, use text, questions int, errors int, refusals int,
               input_tokens bigint, output_tokens bigint, cache_read_tokens bigint, cache_write_tokens bigint,
               cache_hit_pct numeric, avg_duration_ms int, last_at timestamptz)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select u.tenant_id, t.name, u.use, count(*)::int,
         (count(*) filter (where u.outcome = 'error'))::int,
         (count(*) filter (where u.outcome = 'refusal'))::int,
         sum(u.input_tokens)::bigint, sum(u.output_tokens)::bigint,
         sum(u.cache_read_tokens)::bigint, sum(u.cache_write_tokens)::bigint,
         round(100.0 * sum(u.cache_read_tokens)
               / nullif(sum(u.input_tokens + u.cache_read_tokens + u.cache_write_tokens), 0), 1),
         avg(u.duration_ms)::int, max(u.created_at)
  from platform.ai_usage u
  left join platform.tenants t on t.id = u.tenant_id
  where u.created_at > now() - make_interval(days => greatest(1, least(p_days, 366)))
  group by u.tenant_id, t.name, u.use
  order by sum(u.input_tokens + u.output_tokens) desc;
end $$;

revoke all on function platform.admin_ai_usage(int) from public, anon;
grant execute on function platform.admin_ai_usage(int) to authenticated;
