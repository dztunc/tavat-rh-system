-- Chaves do Claude (Anthropic) configuradas pela tela: a da plataforma (tenant_id nulo), posta no backoffice, e a
-- de cada empresa, posta pelo admin dela. A chave fica cifrada pela API (AI_KEYS_SECRET); o banco guarda só o texto
-- cifrado e os 4 últimos caracteres, para a tela mostrar qual está em uso. Só o backend lê e grava.

create table platform.ai_keys (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid references platform.tenants (id) on delete cascade,   -- nulo = chave da plataforma
  ciphertext  text not null,
  last4       text not null check (char_length(last4) between 1 and 8),
  updated_at  timestamptz not null default now(),
  updated_by  uuid references identity.user_profiles (user_id) on delete set null
);
-- Uma chave por empresa e uma da plataforma.
create unique index ai_keys_one_per_scope
  on platform.ai_keys ((coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)));
alter table platform.ai_keys enable row level security;   -- sem políticas: só o backend
revoke all on platform.ai_keys from public, anon, authenticated;

-- Uso com a chave da própria empresa: o custo é dela, então não entra no limite do plano nem no custo da Tavat.
alter table platform.ai_usage add column own_key boolean not null default false;

drop function platform.admin_ai_usage(int);
create function platform.admin_ai_usage(p_days int default 30)
returns table (tenant_id uuid, tenant_name text, use text, own_key boolean, questions int, errors int, refusals int,
               input_tokens bigint, output_tokens bigint, cache_read_tokens bigint, cache_write_tokens bigint,
               cache_hit_pct numeric, avg_duration_ms int, last_at timestamptz)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select u.tenant_id, t.name, u.use, u.own_key, count(*)::int,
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
  group by u.tenant_id, t.name, u.use, u.own_key
  order by sum(u.input_tokens + u.output_tokens) desc;
end $$;

revoke all on function platform.admin_ai_usage(int) from public, anon;
grant execute on function platform.admin_ai_usage(int) to authenticated;
