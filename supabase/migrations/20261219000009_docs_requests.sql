-- Central de documentação: pedidos registrados pela IA ("ainda não é possível") e avaliação das páginas.
-- Os pedidos aparecem no backoffice como sugestões de produto e, se configurado, viram tarefa no ClickUp
-- (o worker preenche clickup_*). Mesma regra do backoffice: a equipe Tavat vê a empresa e o papel de quem
-- pediu, nunca nome, CPF ou contato.

create table platform.product_requests (
  id              uuid primary key default gen_random_uuid(),
  created_at      timestamptz not null default now(),
  user_id         uuid references identity.user_profiles (user_id) on delete set null,
  tenant_id       uuid references platform.tenants (id) on delete set null,
  requester_kind  text not null,          -- papel na empresa, 'profissional', 'equipe_tavat' ou 'usuario'
  source          text not null default 'docs_ai' check (source in ('docs_ai', 'docs_form')),
  title           text not null check (length(title) between 3 and 160),
  description     text not null check (length(description) between 3 and 2000),
  question        text check (length(question) <= 2000),
  page            text check (length(page) <= 200),
  status          text not null default 'new' check (status in ('new', 'planned', 'done', 'declined')),
  clickup_status  text not null default 'disabled' check (clickup_status in ('disabled', 'pending', 'created', 'failed')),
  clickup_task_id text,
  clickup_url     text,
  clickup_error   text
);
create index product_requests_created on platform.product_requests (created_at desc);
alter table platform.product_requests enable row level security;   -- sem políticas: só pelas funções abaixo

create table platform.docs_feedback (
  id          bigint generated always as identity primary key,
  created_at  timestamptz not null default now(),
  page        text not null check (length(page) between 1 and 200),
  helpful     boolean not null,
  comment     text check (length(comment) <= 1000)
);
create index docs_feedback_page on platform.docs_feedback (page);
alter table platform.docs_feedback enable row level security;

-- Quem está logado registra um pedido. A empresa só é gravada se a pessoa for membro dela.
create function platform.create_product_request(p_title text, p_description text, p_question text,
                                                p_page text, p_tenant uuid default null,
                                                p_source text default 'docs_ai')
returns uuid
language plpgsql volatile security definer set search_path = '' as $$
declare
  v_uid uuid := (select auth.uid());
  v_tenant uuid;
  v_kind text;
  v_id uuid;
begin
  if v_uid is null then
    raise exception 'Entre para registrar um pedido' using errcode = 'insufficient_privilege';
  end if;
  if (select count(*) from platform.product_requests
      where user_id = v_uid and created_at > now() - interval '1 day') >= 20 then
    raise exception 'Limite de pedidos por dia atingido' using errcode = 'check_violation';
  end if;
  select m.tenant_id, m.role into v_tenant, v_kind
  from identity.memberships m
  where m.user_id = v_uid and m.active and (p_tenant is null or m.tenant_id = p_tenant)
  order by (m.tenant_id = p_tenant) desc nulls last, m.created_at
  limit 1;
  if v_kind is null then
    v_kind := case
      when identity.is_platform_admin() then 'equipe_tavat'
      when exists (select 1 from professionals.profiles where user_id = v_uid) then 'profissional'
      else 'usuario' end;
  end if;
  insert into platform.product_requests (user_id, tenant_id, requester_kind, source, title, description, question, page)
  values (v_uid, v_tenant, v_kind, p_source, left(p_title, 160), left(p_description, 2000),
          left(p_question, 2000), left(p_page, 200))
  returning id into v_id;
  return v_id;
end $$;

create function platform.admin_product_requests(p_status text default null)
returns table (id uuid, created_at timestamptz, tenant_id uuid, tenant_name text, requester_kind text,
               source text, title text, description text, question text, page text, status text,
               clickup_status text, clickup_url text, clickup_error text)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select r.id, r.created_at, r.tenant_id, t.name, r.requester_kind, r.source, r.title, r.description,
         r.question, r.page, r.status, r.clickup_status, r.clickup_url, r.clickup_error
  from platform.product_requests r
  left join platform.tenants t on t.id = r.tenant_id
  where p_status is null or r.status = p_status
  order by r.created_at desc
  limit 500;
end $$;

create function platform.admin_set_request_status(p_id uuid, p_status text) returns void
language plpgsql volatile security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin(array['owner', 'support']) then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  update platform.product_requests set status = p_status where id = p_id;
  if not found then
    raise exception 'Pedido não encontrado' using errcode = 'no_data_found';
  end if;
end $$;

create function platform.admin_docs_feedback()
returns table (page text, helpful int, not_helpful int, last_at timestamptz, last_comment text)
language plpgsql stable security definer set search_path = '' as $$
begin
  if not identity.is_platform_admin() then
    raise exception 'Somente a equipe Tavat' using errcode = 'insufficient_privilege';
  end if;
  return query
  select f.page, (count(*) filter (where f.helpful))::int, (count(*) filter (where not f.helpful))::int,
         max(f.created_at),
         (array_agg(f.comment order by f.created_at desc) filter (where f.comment is not null))[1]
  from platform.docs_feedback f
  where f.created_at > now() - interval '180 days'
  group by f.page
  order by count(*) filter (where not f.helpful) desc, max(f.created_at) desc;
end $$;

revoke all on function platform.create_product_request(text, text, text, text, uuid, text),
  platform.admin_product_requests(text), platform.admin_set_request_status(uuid, text),
  platform.admin_docs_feedback() from public, anon;
grant execute on function platform.create_product_request(text, text, text, text, uuid, text),
  platform.admin_product_requests(text), platform.admin_set_request_status(uuid, text),
  platform.admin_docs_feedback() to authenticated;
