-- Auditoria de tabelas sem empresa (equipe Tavat, por exemplo): grava no "tenant" zero,
-- o mesmo usado pelos eventos da plataforma (convites da equipe, termos, 2 etapas).
create or replace function audit.capture()
returns trigger
language plpgsql
security definer
set search_path to ''
as $$
declare
  rec_old jsonb := case when tg_op <> 'INSERT' then to_jsonb(old) end;
  rec_new jsonb := case when tg_op <> 'DELETE' then to_jsonb(new) end;
  rec jsonb := coalesce(rec_new, rec_old);
begin
  insert into audit.events (tenant_id, actor_id, action, entity, entity_id, old_data, new_data)
  values (
    coalesce((rec ->> 'tenant_id')::uuid, '00000000-0000-0000-0000-000000000000'::uuid),
    auth.uid(),
    tg_op,
    tg_table_schema || '.' || tg_table_name,
    coalesce((rec ->> 'id')::uuid, (rec ->> 'user_id')::uuid),
    rec_old,
    rec_new
  );
  return null;
end $$;
