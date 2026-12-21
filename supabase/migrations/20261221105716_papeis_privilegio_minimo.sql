-- Papéis com privilégio mínimo (financeiro, Fase 3; ADR-003 e ADR-004).
--
-- Antes: a api e o worker entravam como `postgres` (dono das tabelas, pode alterar e apagar o esquema).
-- Agora:
--   tavat_app      login. Sozinho não acessa nada (NOINHERIT): só assume um dos papéis abaixo, por transação.
--   authenticated  requisição de usuário, com RLS (já existia; é o `user_tx`).
--   tavat_system   caminho privilegiado (`system_tx`): passa por cima do RLS, lê e grava dados, mas não cria,
--                  altera nem apaga tabelas, não altera faturas nem pagamentos e só acrescenta na auditoria.
--   tavat_billing  só a cobrança (`billing_tx`): tudo do tavat_system, mais gravar fatura, tentativa, pagamento,
--                  referências do gateway, operações e eventos do webhook. Pagamento só se insere.
-- As migrações continuam rodando como `postgres`. A senha do tavat_app não fica aqui: local, no supabase/seed.sql;
-- na nuvem, definida uma vez no painel (ver docs/operacao.md). Rollback: DATABASE_URL de volta ao postgres e
-- DB_LEAST_PRIVILEGE=false.

do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'tavat_system') then
    create role tavat_system nologin bypassrls;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'tavat_billing') then
    create role tavat_billing nologin bypassrls;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'tavat_app') then
    create role tavat_app login noinherit;
  end if;
end $$;

grant tavat_system to tavat_billing;
grant authenticated, tavat_system, tavat_billing to tavat_app;
-- O postgres também pode assumir os papéis: com o DATABASE_URL antigo o código continua funcionando.
grant tavat_system, tavat_billing to postgres;

-- Dados da aplicação: ler e gravar, sem TRUNCATE, REFERENCES nem TRIGGER, e sem ser dono de nada.
do $$
declare
  s text;
begin
  foreach s in array array['attendance', 'audit', 'availability', 'billing', 'engagements', 'identity', 'marketplace',
                           'matching', 'notification', 'organization', 'platform', 'professionals', 'reputation',
                           'scheduling', 'verification', 'workforce']
  loop
    execute format('grant usage on schema %I to tavat_system', s);
    execute format('grant select, insert, update, delete on all tables in schema %I to tavat_system', s);
    execute format('grant usage, select, update on all sequences in schema %I to tavat_system', s);
    execute format('grant execute on all functions in schema %I to tavat_system', s);
    -- Tabelas novas criadas pelas migrações já nascem acessíveis. Tabela de dinheiro nova precisa entrar
    -- na lista de restrição abaixo (o teste test_db_roles confere).
    execute format('alter default privileges for role postgres in schema %I '
                   'grant select, insert, update, delete on tables to tavat_system', s);
    execute format('alter default privileges for role postgres in schema %I '
                   'grant usage, select, update on sequences to tavat_system', s);
    execute format('alter default privileges for role postgres in schema %I '
                   'grant execute on functions to tavat_system', s);
  end loop;
end $$;

grant usage on schema extensions to tavat_system;

-- Auditoria: só acrescenta.
revoke update, delete on all tables in schema audit from tavat_system;

-- Dinheiro: só a cobrança grava. Nada aqui é apagado pela aplicação.
revoke insert, update, delete on billing.invoices, billing.payment_attempts, billing.payments,
  billing.external_references, billing.provider_operations, billing.customers, billing.webhook_events
  from tavat_system;
grant insert, update on billing.invoices, billing.payment_attempts, billing.external_references,
  billing.provider_operations, billing.customers, billing.webhook_events to tavat_billing;
grant insert on billing.payments to tavat_billing;

-- Autenticação (schema do GoTrue, do Supabase): o postgres não pode repassar acesso a ele. O que a api faz direto
-- no banco vira funções do postgres, e só elas: o fator da verificação em duas etapas e encerrar as sessões.
-- Sem p_factor: o primeiro fator TOTP verificado da conta. Com p_factor: ele mesmo, se for da conta.
create or replace function identity.mfa_factor(p_user uuid, p_factor uuid default null)
returns uuid language sql stable security definer set search_path = '' as $$
  select f.id from auth.mfa_factors f
  where f.user_id = p_user
    and case when p_factor is null then f.status = 'verified' and f.factor_type = 'totp' else f.id = p_factor end
  order by f.created_at limit 1
$$;

create or replace function identity.revoke_sessions(p_user uuid)
returns void language plpgsql security definer set search_path = '' as $$
begin
  delete from auth.refresh_tokens where user_id = p_user::text;
  delete from auth.sessions where user_id = p_user;
end $$;

revoke execute on function identity.mfa_factor(uuid, uuid), identity.revoke_sessions(uuid)
  from public, anon, authenticated;
grant execute on function identity.mfa_factor(uuid, uuid), identity.revoke_sessions(uuid) to tavat_system;
