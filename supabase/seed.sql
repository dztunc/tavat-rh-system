-- Dados fictícios só para desenvolvimento local (roda no `supabase db reset`).
-- Senha de todos os usuários: tavat123
--
-- Tenant A (exemplo-a):  Admin 15881399803 · RH 52601815906 · Gerente 08301661305 · Colaborador 18609139034
-- Tenant B (exemplo-b):  RH 99603082430
-- Profissional (marketplace): 54323194897 (também é funcionária do Tenant B: o CPF liga as duas coisas)
-- Equipe Tavat (backoffice):  75749118606
--
-- O login é por CPF; no Supabase Auth cada usuário tem um e-mail técnico <cpf>@login.tavat.com.br.

create or replace function pg_temp.seed_user(p_id uuid, p_cpf text, p_name text) returns void
language plpgsql as $$
begin
  insert into auth.users (instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
    confirmation_token, recovery_token, email_change_token_new, email_change, email_change_token_current,
    phone_change, phone_change_token, reauthentication_token)
  values ('00000000-0000-0000-0000-000000000000', p_id, 'authenticated', 'authenticated',
    p_cpf || '@login.tavat.com.br', extensions.crypt('tavat123', extensions.gen_salt('bf')), now(),
    '{"provider":"email","providers":["email"]}', jsonb_build_object('full_name', p_name), now(), now(),
    '', '', '', '', '', '', '', '');
  insert into auth.identities (id, user_id, provider_id, provider, identity_data, last_sign_in_at, created_at, updated_at)
  values (gen_random_uuid(), p_id, p_id::text, 'email',
    jsonb_build_object('sub', p_id::text, 'email', p_cpf || '@login.tavat.com.br', 'email_verified', true),
    now(), now(), now());
  insert into identity.user_profiles (user_id, cpf, full_name) values (p_id, p_cpf, p_name);
end $$;

select pg_temp.seed_user('a0000000-0000-0000-0000-00000000000a', '52601815906', 'Renata RH');
select pg_temp.seed_user('a0000000-0000-0000-0000-00000000000b', '08301661305', 'Gustavo Gerente');
select pg_temp.seed_user('a0000000-0000-0000-0000-00000000000c', '18609139034', 'Carla Colaboradora');
select pg_temp.seed_user('a0000000-0000-0000-0000-00000000000d', '15881399803', 'Alice Admin');
select pg_temp.seed_user('b0000000-0000-0000-0000-00000000000a', '99603082430', 'Bruno RH');
select pg_temp.seed_user('c0000000-0000-0000-0000-00000000000a', '54323194897', 'Paula Profissional');
select pg_temp.seed_user('d0000000-0000-0000-0000-00000000000a', '75749118606', 'Tânia Tavat');

insert into identity.platform_admins (user_id, role) values ('d0000000-0000-0000-0000-00000000000a', 'owner');

insert into platform.tenants (id, name, slug) values
  ('10000000-0000-0000-0000-000000000001', 'Grupo Exemplo A', 'exemplo-a'),
  ('20000000-0000-0000-0000-000000000002', 'Grupo Exemplo B', 'exemplo-b');

insert into identity.memberships (id, tenant_id, user_id, role) values
  ('11000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000001', 'a0000000-0000-0000-0000-00000000000a', 'hr'),
  ('11000000-0000-0000-0000-000000000002', '10000000-0000-0000-0000-000000000001', 'a0000000-0000-0000-0000-00000000000b', 'manager'),
  ('11000000-0000-0000-0000-000000000003', '10000000-0000-0000-0000-000000000001', 'a0000000-0000-0000-0000-00000000000c', 'employee'),
  ('11000000-0000-0000-0000-00000000000d', '10000000-0000-0000-0000-000000000001', 'a0000000-0000-0000-0000-00000000000d', 'tenant_admin'),
  ('21000000-0000-0000-0000-000000000001', '20000000-0000-0000-0000-000000000002', 'b0000000-0000-0000-0000-00000000000a', 'hr');

-- Tenant A: 1 empresa, 1 unidade, 1 departamento, 2 equipes
insert into organization.companies (id, tenant_id, legal_name, trade_name, cnpj) values
  ('12000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000001', 'Exemplo A Comércio Ltda', 'Exemplo A', '11222333000181');
insert into organization.branches (id, tenant_id, company_id, name, city, state) values
  ('13000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000001', '12000000-0000-0000-0000-000000000001', 'Loja Goiânia', 'Goiânia', 'GO');
insert into organization.departments (id, tenant_id, branch_id, name) values
  ('14000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000001', '13000000-0000-0000-0000-000000000001', 'Comercial');
insert into organization.teams (id, tenant_id, department_id, name) values
  ('15000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000001', '14000000-0000-0000-0000-000000000001', 'Equipe 01'),
  ('15000000-0000-0000-0000-000000000002', '10000000-0000-0000-0000-000000000001', '14000000-0000-0000-0000-000000000001', 'Equipe 02');
insert into identity.management_scopes (tenant_id, membership_id, team_id) values
  ('10000000-0000-0000-0000-000000000001', '11000000-0000-0000-0000-000000000002', '15000000-0000-0000-0000-000000000001');

insert into workforce.employees (tenant_id, cpf, full_name, job_title, team_id, user_id) values
  ('10000000-0000-0000-0000-000000000001', '08301661305', 'Gustavo Gerente', 'Gerente', '15000000-0000-0000-0000-000000000001', 'a0000000-0000-0000-0000-00000000000b'),
  ('10000000-0000-0000-0000-000000000001', '18609139034', 'Carla Colaboradora', 'Vendedora', '15000000-0000-0000-0000-000000000001', 'a0000000-0000-0000-0000-00000000000c'),
  ('10000000-0000-0000-0000-000000000001', '62819482112', 'Diego Sem Acesso', 'Vendedor', '15000000-0000-0000-0000-000000000001', null),
  ('10000000-0000-0000-0000-000000000001', '99351819019', 'Elisa Equipe Dois', 'Caixa', '15000000-0000-0000-0000-000000000002', null);

-- Tenant B
insert into organization.companies (id, tenant_id, legal_name, cnpj) values
  ('22000000-0000-0000-0000-000000000001', '20000000-0000-0000-0000-000000000002', 'Exemplo B Serviços S.A.', '44555666000108');
insert into workforce.employees (tenant_id, cpf, full_name, job_title) values
  ('20000000-0000-0000-0000-000000000002', '93786579741', 'Fábio Tenant B', 'Atendente');
insert into workforce.employees (tenant_id, cpf, full_name, job_title, user_id) values
  ('20000000-0000-0000-0000-000000000002', '54323194897', 'Paula Profissional', 'Atendente', 'c0000000-0000-0000-0000-00000000000a');

-- Mais gente na Equipe 01 (9 ativos) e na Equipe 02, para a escala fazer sentido
insert into workforce.employees (tenant_id, cpf, full_name, job_title, team_id) values
  ('10000000-0000-0000-0000-000000000001', '25276018987', 'Hugo Almeida', 'Vendedor', '15000000-0000-0000-0000-000000000001'),
  ('10000000-0000-0000-0000-000000000001', '55597971115', 'Isabela Rocha', 'Vendedora', '15000000-0000-0000-0000-000000000001'),
  ('10000000-0000-0000-0000-000000000001', '47104974601', 'João Pedro Lima', 'Vendedor', '15000000-0000-0000-0000-000000000001'),
  ('10000000-0000-0000-0000-000000000001', '50752917080', 'Karen Souza', 'Caixa', '15000000-0000-0000-0000-000000000001'),
  ('10000000-0000-0000-0000-000000000001', '34236671255', 'Lucas Martins', 'Estoquista', '15000000-0000-0000-0000-000000000001'),
  ('10000000-0000-0000-0000-000000000001', '76842684650', 'Marina Costa', 'Vendedora', '15000000-0000-0000-0000-000000000001'),
  ('10000000-0000-0000-0000-000000000001', '56321223360', 'Nina Ferreira', 'Caixa', '15000000-0000-0000-0000-000000000002');

-- Localização da loja (para o raio do marketplace)
update organization.branches set location = platform.city_location('Goiânia', 'GO')
 where id = '13000000-0000-0000-0000-000000000001';

-- Escalas: turno, regras e cobertura mínima (0 = domingo)
insert into scheduling.shift_templates (id, tenant_id, name, start_time, end_time) values
  ('16000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000001', 'Loja 10h-18h', '10:00', '18:00');
insert into scheduling.team_settings (tenant_id, team_id, default_shift_id, sunday_off_every_weeks, marketplace_area_id, marketplace_daily_rate)
select '10000000-0000-0000-0000-000000000001', t, '16000000-0000-0000-0000-000000000001', 3,
       (select id from professionals.areas where slug = 'varejo'), 160
from unnest(array['15000000-0000-0000-0000-000000000001', '15000000-0000-0000-0000-000000000002']::uuid[]) t;
insert into scheduling.coverage_requirements (tenant_id, team_id, weekday, min_staff)
select '10000000-0000-0000-0000-000000000001', '15000000-0000-0000-0000-000000000001', w, n
from (values (0, 5), (1, 5), (2, 5), (3, 6), (4, 6), (5, 7), (6, 9)) v(w, n);
insert into scheduling.coverage_requirements (tenant_id, team_id, weekday, min_staff)
select '10000000-0000-0000-0000-000000000001', '15000000-0000-0000-0000-000000000002', w, 1
from generate_series(0, 6) w;

-- Férias da Carla em janeiro
insert into workforce.absences (tenant_id, employee_id, kind, start_date, end_date, note)
select tenant_id, id, 'vacation', date '2027-01-11', date '2027-01-17', 'Férias'
from workforce.employees where cpf = '18609139034';

-- Profissional: perfil, área, disponibilidade e consentimento
insert into professionals.profiles (user_id, headline, city, state, location, max_distance_km, daily_rate, status)
values ('c0000000-0000-0000-0000-00000000000a', 'Vendedora com 5 anos de shopping', 'Goiânia', 'GO',
        platform.city_location('Goiânia', 'GO'), 20, 150, 'active');
insert into professionals.profile_areas (user_id, area_id)
select 'c0000000-0000-0000-0000-00000000000a', id from professionals.areas where slug in ('varejo', 'atendimento');
insert into availability.weekly_slots (user_id, weekday, start_time, end_time)
select 'c0000000-0000-0000-0000-00000000000a', w, '08:00', '20:00' from unnest(array[0, 5, 6]) w;
insert into availability.sharing_consents (user_id, shared_with_marketplace, consented_at)
values ('c0000000-0000-0000-0000-00000000000a', true, now());
-- Dados para receber (repasse por Pix na chave CPF)
insert into professionals.payout_profiles (user_id, birth_date, postal_code, street, address_number, district,
  address_city, address_state, monthly_income, pix_key_type, pix_confirmed_at)
values ('c0000000-0000-0000-0000-00000000000a', '1994-05-12', '74000000', 'Avenida Goiás', '100', 'Setor Central',
        'Goiânia', 'GO', 2500, 'cpf', now());

-- As duas empresas de exemplo já têm o marketplace ativado (termos do marketplace 1.0).
insert into marketplace.activations (tenant_id, document_id)
select t, (select id from platform.legal_documents where kind = 'marketplace' order by published_at desc limit 1)
from unnest(array['10000000-0000-0000-0000-000000000001', '20000000-0000-0000-0000-000000000002']::uuid[]) t;

-- Uma vaga aberta do Tenant A (aparece no feed da Paula) e uma do Tenant B (bloqueada para ela: é o empregador)
insert into organization.branches (id, tenant_id, company_id, name, city, state, location) values
  ('23000000-0000-0000-0000-000000000001', '20000000-0000-0000-0000-000000000002', '22000000-0000-0000-0000-000000000001',
   'Unidade Goiânia', 'Goiânia', 'GO', platform.city_location('Goiânia', 'GO'));
insert into marketplace.opportunities (tenant_id, branch_id, area_id, title, description, work_date, start_time, end_time,
                                       slots, daily_rate, city, state, location, created_by)
select '10000000-0000-0000-0000-000000000001', '13000000-0000-0000-0000-000000000001', a.id, 'Vendedora para sábado',
       'Reforço de vendas na Loja Goiânia.', current_date + 7 + (6 - extract(dow from current_date)::int), '10:00', '18:00',
       2, 180, 'Goiânia', 'GO', platform.city_location('Goiânia', 'GO'), 'a0000000-0000-0000-0000-00000000000a'
from professionals.areas a where a.slug = 'varejo';
insert into marketplace.opportunities (tenant_id, branch_id, area_id, title, work_date, start_time, end_time,
                                       slots, daily_rate, city, state, location, created_by)
select '20000000-0000-0000-0000-000000000002', '23000000-0000-0000-0000-000000000001', a.id, 'Atendente para domingo',
       current_date + 8, '09:00', '15:00', 1, 140, 'Goiânia', 'GO', platform.city_location('Goiânia', 'GO'),
       'b0000000-0000-0000-0000-00000000000a'
from professionals.areas a where a.slug = 'atendimento';

-- Assinaturas
insert into billing.subscriptions (tenant_id, plan_id, status, seats) values
  ('10000000-0000-0000-0000-000000000001', 'business', 'active', 11),
  ('20000000-0000-0000-0000-000000000002', 'starter', 'trial', 3);
update billing.subscriptions set trial_ends_at = current_date + 30 where status = 'trial';

-- =====================================================================================
-- Loja de demonstração do planejamento 5x2: Concessionária Goiânia (Grupo Exemplo A)
-- 37 vendedores, 2 caixas, 2 entregadores de veículos e 2 recepcionistas, atendendo de segunda a sábado.
-- =====================================================================================
create or replace function pg_temp.cpf(p_n int) returns text language plpgsql as $$
declare b text := lpad(((p_n * 7919 + 104729) % 999999999)::text, 9, '0'); s int; d1 int; d2 int;
begin
  s := 0; for i in 1..9 loop s := s + substr(b, i, 1)::int * (11 - i); end loop;
  d1 := (s * 10) % 11; if d1 = 10 then d1 := 0; end if;
  s := 0; for i in 1..9 loop s := s + substr(b, i, 1)::int * (12 - i); end loop; s := s + d1 * 2;
  d2 := (s * 10) % 11; if d2 = 10 then d2 := 0; end if;
  return b || d1 || d2;
end $$;

update organization.teams set job_role = 'vendas' where id = '15000000-0000-0000-0000-000000000001';

insert into organization.branches (id, tenant_id, company_id, name, city, state, location) values
  ('13000000-0000-0000-0000-000000000002', '10000000-0000-0000-0000-000000000001', '12000000-0000-0000-0000-000000000001',
   'Concessionária Goiânia', 'Goiânia', 'GO', platform.city_location('Goiânia', 'GO'));
insert into organization.departments (id, tenant_id, branch_id, name) values
  ('14000000-0000-0000-0000-000000000002', '10000000-0000-0000-0000-000000000001', '13000000-0000-0000-0000-000000000002', 'Loja');
insert into organization.teams (id, tenant_id, department_id, name, job_role) values
  ('15000000-0000-0000-0000-000000000011', '10000000-0000-0000-0000-000000000001', '14000000-0000-0000-0000-000000000002', 'Vendas', 'vendas'),
  ('15000000-0000-0000-0000-000000000012', '10000000-0000-0000-0000-000000000001', '14000000-0000-0000-0000-000000000002', 'Caixa', 'caixa'),
  ('15000000-0000-0000-0000-000000000013', '10000000-0000-0000-0000-000000000001', '14000000-0000-0000-0000-000000000002', 'Entrega de veículos', 'entrega'),
  ('15000000-0000-0000-0000-000000000014', '10000000-0000-0000-0000-000000000001', '14000000-0000-0000-0000-000000000002', 'Recepção', 'recepcao');

insert into workforce.employees (tenant_id, cpf, full_name, job_title, team_id)
select '10000000-0000-0000-0000-000000000001', pg_temp.cpf(1000 + g),
       (array['Ana','Bruno','Camila','Daniel','Eduarda','Fernando','Gabriela','Henrique','Isadora','Júlio',
              'Larissa','Marcelo','Natália','Otávio','Patrícia','Rafael','Sabrina','Tiago','Vanessa','Wesley'])[1 + (g - 1) % 20]
       || ' ' ||
       (array['Silva','Santos','Oliveira','Souza','Lima','Pereira','Costa','Rodrigues','Almeida','Nascimento',
              'Carvalho','Araújo','Ribeiro','Gomes','Martins','Rocha','Barbosa','Moreira','Cardoso','Teixeira'])[1 + ((g - 1) * 7) % 20]
       || case when g > 20 then ' ' || chr(64 + (g / 20)) || '.' else '' end,
       t.title, t.team
from (values
  (1, 37, 'Vendedor(a)', '15000000-0000-0000-0000-000000000011'::uuid),
  (38, 39, 'Operador(a) de caixa', '15000000-0000-0000-0000-000000000012'::uuid),
  (40, 41, 'Entregador(a) de veículos', '15000000-0000-0000-0000-000000000013'::uuid),
  (42, 43, 'Recepcionista', '15000000-0000-0000-0000-000000000014'::uuid)
) t(first_n, last_n, title, team)
cross join lateral generate_series(t.first_n, t.last_n) g;

insert into scheduling.shift_templates (id, tenant_id, name, start_time, end_time, break_minutes) values
  ('16000000-0000-0000-0000-000000000002', '10000000-0000-0000-0000-000000000001', 'Concessionária 9h-18h', '09:00', '18:00', 60);
insert into scheduling.team_settings (tenant_id, team_id, default_shift_id, marketplace_area_id, marketplace_daily_rate)
select '10000000-0000-0000-0000-000000000001', t.team, '16000000-0000-0000-0000-000000000002',
       (select id from professionals.areas where slug = t.area), t.rate
from (values ('15000000-0000-0000-0000-000000000011'::uuid, 'varejo', 180),
             ('15000000-0000-0000-0000-000000000012'::uuid, 'varejo', 150),
             ('15000000-0000-0000-0000-000000000013'::uuid, 'logistica', 160),
             ('15000000-0000-0000-0000-000000000014'::uuid, 'atendimento', 140)) t(team, area, rate);
-- Cobertura: o mesmo atendimento da 6x1 (todos, de segunda a sábado; domingo fechado)
insert into scheduling.coverage_requirements (tenant_id, team_id, weekday, min_staff)
select '10000000-0000-0000-0000-000000000001', t.id, w,
       case when w = 0 then 0 else (select count(*) from workforce.employees e where e.team_id = t.id) end
from organization.teams t cross join generate_series(0, 6) w
where t.department_id = '14000000-0000-0000-0000-000000000002';

-- Verificação (fase 2): as empresas de exemplo e a profissional de teste já começam verificadas,
-- para o marketplace funcionar na demonstração. Contas novas começam como "não verificado".
insert into verification.cases (subject, tenant_id, status, submitted_at, decided_at, decision_note) values
  ('company', '10000000-0000-0000-0000-000000000001', 'verified', now(), now(), 'Dados de exemplo'),
  ('company', '20000000-0000-0000-0000-000000000002', 'verified', now(), now(), 'Dados de exemplo');
insert into verification.cases (subject, user_id, status, submitted_at, decided_at, decision_note) values
  ('professional', 'c0000000-0000-0000-0000-00000000000a', 'verified', now(), now(), 'Dados de exemplo');

-- Senha local do tavat_app (a api e o worker entram com ele; ver a migração papeis_privilegio_minimo).
-- Só no ambiente local: na nuvem a senha é definida uma vez no painel (docs/operacao.md).
alter role tavat_app password 'tavat_app_local';
