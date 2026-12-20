-- Fase 1: cada empresa gerencia os próprios usuários.
--
-- Papéis da empresa (além de admin, RH, gerente e colaborador):
--   it      TI da empresa: usuários e auditoria. Não dá nem tira o papel de admin.
--   finance Financeiro da empresa: assinatura e faturas.
--   buyer   Comprador do marketplace: publica vagas e escolhe profissionais.
--   viewer  Leitura: vê a estrutura da empresa, sem alterar nada.
-- Alcance do gerente: por equipe (já existia) ou por unidade inteira (novo).

alter table identity.memberships drop constraint memberships_role_check;
alter table identity.memberships add constraint memberships_role_check
  check (role in ('tenant_admin', 'hr', 'manager', 'it', 'finance', 'buyer', 'viewer', 'employee'));
alter table identity.memberships
  add column invited_by uuid references auth.users (id) on delete set null,
  add column updated_at timestamptz not null default now();

create table identity.branch_scopes (
  tenant_id      uuid not null,
  membership_id  uuid not null,
  branch_id      uuid not null,
  primary key (tenant_id, membership_id, branch_id),
  foreign key (tenant_id, membership_id) references identity.memberships (tenant_id, id) on delete cascade,
  foreign key (tenant_id, branch_id) references organization.branches (tenant_id, id) on delete cascade
);
alter table identity.branch_scopes enable row level security;
grant select on identity.branch_scopes to authenticated;
create policy scopes_read on identity.branch_scopes for select to authenticated
  using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr', 'it']))
         or exists (select 1 from identity.memberships m
                    where m.tenant_id = branch_scopes.tenant_id and m.id = branch_scopes.membership_id
                      and m.user_id = (select auth.uid())));
create policy tenant_active on identity.branch_scopes as restrictive for all to authenticated
  using ((select platform.tenant_active(tenant_id))) with check ((select platform.tenant_active(tenant_id)));
create trigger audit_branch_scopes after insert or update or delete on identity.branch_scopes
  for each row execute function audit.capture();
create trigger audit_management_scopes after insert or update or delete on identity.management_scopes
  for each row execute function audit.capture();

-- Gerente cuida da equipe se ela está no alcance dele, direto ou pela unidade.
create or replace function identity.manages_team(p_tenant uuid, p_team uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from identity.memberships m
    join platform.tenants t on t.id = m.tenant_id and t.status = 'active'
    where m.tenant_id = p_tenant and m.user_id = (select auth.uid()) and m.active and m.role = 'manager'
      and (exists (select 1 from identity.management_scopes s
                   where s.tenant_id = p_tenant and s.membership_id = m.id and s.team_id = p_team)
           or exists (select 1 from identity.branch_scopes b
                      join organization.departments d on d.tenant_id = b.tenant_id and d.branch_id = b.branch_id
                      join organization.teams tm on tm.tenant_id = d.tenant_id and tm.department_id = d.id
                      where b.tenant_id = p_tenant and b.membership_id = m.id and tm.id = p_team))
  )
$$;

-- Comprador do marketplace também é "equipe da empresa" para vagas, candidatos e contratações.
create or replace function marketplace.is_company_staff(p_tenant uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select identity.has_role(p_tenant, array['tenant_admin', 'hr', 'manager', 'buyer'])
$$;

-- TI da empresa lê a auditoria e os vínculos (como admin e RH).
drop policy audit_admin_read on audit.events;
create policy audit_admin_read on audit.events
  for select to authenticated using ((select identity.has_role(tenant_id, array['tenant_admin', 'hr', 'it'])));
drop policy memberships_read on identity.memberships;
create policy memberships_read on identity.memberships
  for select to authenticated
  using (user_id = (select auth.uid()) or (select identity.has_role(tenant_id, array['tenant_admin', 'hr', 'it'])));

-- Lista de usuários da empresa com nome e último acesso (o CPF sai mascarado).
create function identity.tenant_members(p_tenant uuid)
returns table (membership_id uuid, user_id uuid, full_name text, cpf_masked text, email text, phone text, role text,
               active boolean, created_at timestamptz, last_sign_in_at timestamptz, team_ids uuid[], branch_ids uuid[])
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.has_role(p_tenant, array['tenant_admin', 'hr', 'it']) then
    raise exception 'Sem permissão' using errcode = 'insufficient_privilege';
  end if;
  return query
  select m.id, m.user_id, p.full_name, '***.' || substr(p.cpf, 4, 3) || '.' || substr(p.cpf, 7, 3) || '-**',
         p.email, p.phone, m.role, m.active, m.created_at, u.last_sign_in_at,
         coalesce((select array_agg(s.team_id) from identity.management_scopes s
                   where s.tenant_id = m.tenant_id and s.membership_id = m.id), '{}'),
         coalesce((select array_agg(b.branch_id) from identity.branch_scopes b
                   where b.tenant_id = m.tenant_id and b.membership_id = m.id), '{}')
  from identity.memberships m
  join identity.user_profiles p on p.user_id = m.user_id
  left join auth.users u on u.id = m.user_id
  where m.tenant_id = p_tenant
  order by m.active desc, case m.role when 'tenant_admin' then 0 when 'it' then 1 when 'hr' then 2 when 'manager' then 3
                                     when 'finance' then 4 when 'buyer' then 5 when 'viewer' then 6 else 7 end,
           p.full_name;
end $$;
revoke all on function identity.tenant_members(uuid) from public, anon;
grant execute on function identity.tenant_members(uuid) to authenticated;
