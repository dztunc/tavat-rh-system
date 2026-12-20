-- Central do projeto (backoffice): onde a equipe Tavat consolida decisões pendentes, riscos, decisões registradas
-- (ADRs) e análises. Cada decisão mostra o que ela afeta no que já foi feito e quais caminhos existem.
-- É a fonte da verdade das decisões; docs/ no repositório guarda só os documentos técnicos longos.

create table platform.project_items (
  id               uuid primary key default gen_random_uuid(),
  code             text not null unique check (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  kind             text not null check (kind in ('decision', 'risk', 'adr', 'note')),
  area             text not null default 'geral' check (length(area) between 2 and 40),
  title            text not null check (length(title) between 3 and 200),
  summary          text check (length(summary) <= 800),
  body_md          text check (length(body_md) <= 60000),
  impact           text check (length(impact) <= 3000),        -- o que já foi feito e é afetado
  blocks           text check (length(blocks) <= 800),         -- o que fica parado enquanto não se decide
  options          jsonb not null default '[]' check (jsonb_typeof(options) = 'array'),   -- [{key,label,description,recommended}]
  status           text not null default 'open'
                   check (status in ('open', 'in_progress', 'decided', 'resolved', 'accepted', 'superseded', 'archived')),
  priority         text not null default 'medium' check (priority in ('critical', 'high', 'medium', 'low')),
  decision_option  text check (length(decision_option) <= 40),
  decision_md      text check (length(decision_md) <= 10000),
  decided_by       uuid references auth.users (id) on delete set null,
  decided_at       timestamptz,
  related          text[] not null default '{}',
  source           text check (length(source) <= 300),
  created_by       uuid references auth.users (id) on delete set null,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);
create index on platform.project_items (kind, status);

create table platform.project_comments (
  id          uuid primary key default gen_random_uuid(),
  item_id     uuid not null references platform.project_items (id) on delete cascade,
  author_id   uuid not null references auth.users (id),
  body        text not null check (length(body) between 1 and 5000),
  created_at  timestamptz not null default now()
);
create index on platform.project_comments (item_id, created_at);

-- Só a equipe Tavat. A API confere a permissão fina (app/staff.py); o banco é a última barreira.
grant select, insert, update on platform.project_items to authenticated;
grant select, insert on platform.project_comments to authenticated;
grant all on platform.project_items, platform.project_comments to service_role;
alter table platform.project_items enable row level security;
alter table platform.project_comments enable row level security;
create policy staff_read on platform.project_items for select to authenticated
  using ((select identity.is_platform_admin()));
create policy staff_insert on platform.project_items for insert to authenticated
  with check ((select identity.is_platform_admin(array['owner', 'it', 'finance'])));
create policy staff_update on platform.project_items for update to authenticated
  using ((select identity.is_platform_admin(array['owner', 'it', 'finance'])))
  with check ((select identity.is_platform_admin(array['owner', 'it', 'finance'])));
create policy staff_read on platform.project_comments for select to authenticated
  using ((select identity.is_platform_admin()));
create policy staff_insert on platform.project_comments for insert to authenticated
  with check ((select identity.is_platform_admin()) and author_id = (select auth.uid()));

create trigger audit_project_items after insert or update or delete on platform.project_items
  for each row execute function audit.capture();

-- ---------------------------------------------------------------- carga inicial: módulo financeiro (análise V3.1)
insert into platform.project_items (code, kind, area, title, summary, impact, blocks, options, status, priority, related, source, body_md) values

-- Decisões pendentes
('DEC-FIN-A', 'decision', 'financeiro', 'A produção já tem faturas ou assinaturas reais no Asaas?',
 'Define como migrar os valores de reais (numeric) para centavos (bigint).',
 'Tabelas billing.subscriptions, billing.invoices e billing.plans guardam reais com casas decimais e o Python usa float.',
 'Fase 2: migração para centavos e das colunas provider_* para referências externas.',
 '[{"key":"sem-dados","label":"Não há dados reais","description":"Migração em 2 entregas: expandir + converter + trocar; depois remover as colunas antigas.","recommended":false},
   {"key":"com-dados","label":"Já há clientes pagando","description":"Expand and contract completo em 7 etapas, com período de escrita dupla e validação.","recommended":false}]',
 'open', 'medium', '{ADR-005}', 'Análise V3.1, seção 8', null),

('DEC-FIN-B', 'decision', 'financeiro', 'Mudança de plano: o plano atual continua valendo até o pagamento confirmar?',
 'Hoje há uma única assinatura por empresa. Se a contratação deixar essa linha "pendente" e bloquear tudo, quem está em demonstração ou troca de plano perde o acesso até pagar.',
 'billing.entitlements(), activate_paid, índice one_current_subscription, tela de Assinatura e o botão "contratar".',
 'Fase 0.5, item 4 (assinatura ativa antes do pagamento).',
 '[{"key":"mantem-atual","label":"Plano atual vale até confirmar","description":"A mudança fica guardada como pendente e só é aplicada quando o pagamento confirma. Bloqueio total só para quem nunca teve plano.","recommended":true},
   {"key":"bloqueia","label":"Bloquear até pagar","description":"Qualquer contratação deixa a empresa sem acesso até o pagamento. Mais simples, mas corta demonstrações e trocas de plano.","recommended":false},
   {"key":"libera-primeira","label":"Liberar na contratação e cobrar depois","description":"Mantém o comportamento atual (risco de uso sem pagamento), com prazo curto.","recommended":false}]',
 'open', 'critical', '{RISK-FIN-R2,ADR-011}', 'Análise V3.1, seção 5 item 4', null),

('DEC-FIN-C', 'decision', 'financeiro', 'O schema billing está exposto na Data API do Supabase Cloud?',
 'Conferir em Supabase → Integrations → Data API → Exposed schemas. O frontend não lê o billing direto (só pela API).',
 'Grants de anon/authenticated em billing.plans, billing.subscriptions, billing.customers e billing.invoices.',
 'Fase 3: revisão de grants. Não revogar nada antes de responder.',
 '[{"key":"exposto","label":"Está exposto","description":"Retirar da lista (nenhum consumidor direto encontrado no código) e depois revisar grants.","recommended":true},
   {"key":"nao-exposto","label":"Não está exposto","description":"Grants atuais só valem pela API; revisar mesmo assim na Fase 3.","recommended":false},
   {"key":"desabilitada","label":"Data API desabilitada","description":"Sem exposição externa; seguir com a revisão de roles.","recommended":false}]',
 'open', 'high', '{ADR-003,RISK-FIN-R12}', 'Análise V3.1, seção 3.1', null),

('DEC-FIN-D', 'decision', 'financeiro', 'Que mecanismo de idempotência o Asaas oferece?',
 'Pesquisado na documentação oficial (dez/2026).',
 'Fluxo de criação de cliente e assinatura (activate_paid, _ensure_customer).',
 'Fase 0.5, item 2.',
 '[]', 'resolved', 'high', '{ADR-007}', 'docs.asaas.com',
 $md$**Resultado da pesquisa na documentação oficial do Asaas**

- Não existe header de idempotência (tipo Idempotency-Key) nos POST da API.
- Clientes, assinaturas e cobranças aceitam **externalReference** e podem ser listados com o filtro `externalReference` (GET /v3/customers, /v3/subscriptions, /v3/payments).
- Webhooks: entrega **pelo menos uma vez**; o mesmo evento pode chegar repetido com o mesmo `id`. A ordem só é garantida no envio "Sequencial". Eventos ficam guardados 14 dias; a fila para depois de 15 falhas seguidas.
- A documentação recomenda gravar o `id` do evento com restrição única, responder 200 só depois de gravar e processar de forma assíncrona.
- A documentação não diz se a primeira cobrança nasce na hora da criação da assinatura.

**Consequência:** a idempotência é nossa. Antes de repetir uma criação, consultar o Asaas pelo externalReference da operação.$md$),

('DEC-FIN-E', 'decision', 'marketplace', 'O Asaas permite segurar o repasse até o serviço ser concluído?',
 'Split, subcontas e repasse dependem de habilitação na conta e de avaliação regulatória. Split não é custódia.',
 'Desenho do marketplace financeiro (docs/asaas-sandbox.md seção 6) e o modelo de intermediação.',
 'Fase 5: marketplace.',
 '[{"key":"validar","label":"Validar com o Asaas","description":"Perguntar ao comercial do Asaas e testar no sandbox antes de desenhar o fluxo.","recommended":true}]',
 'open', 'medium', '{ADR-015}', 'Análise V3.1, seção 8', null),

-- Riscos encontrados no código
('RISK-FIN-R1', 'risk', 'financeiro', 'Modo simulado liga sozinho sem a chave do Asaas',
 'payments.provider() devolve "simulated" quando ASAAS_API_KEY está vazio. Em produção, a empresa contrata e nada é cobrado.',
 'apps/api/app/payments.py, docker-compose.prod.yml (padrão vazio).', null, '[]', 'open', 'critical', '{ADR-013}', 'Fase 0.5 item 1', null),
('RISK-FIN-R2', 'risk', 'financeiro', 'Assinatura fica ativa antes do pagamento',
 'activate_paid grava status active já na contratação.',
 'apps/api/app/routers/billing.py (activate_paid).', null, '[]', 'open', 'critical', '{DEC-FIN-B,ADR-011}', 'Fase 0.5 item 4', null),
('RISK-FIN-R3', 'risk', 'financeiro', 'Chamada ao Asaas dentro da transação, sem idempotência',
 'Se o Asaas cria a assinatura e o banco falha, fica uma assinatura órfã; tentar de novo cria outra. Assinatura duplicada = cobrança duplicada todo mês.',
 'activate_paid, _ensure_customer.', null, '[]', 'open', 'critical', '{ADR-007,DEC-FIN-D}', 'Fase 0.5 item 2', null),
('RISK-FIN-R4', 'risk', 'financeiro', 'Webhook fora de ordem volta o status para trás',
 'O on conflict de apply_payment_event sobrescreve o status sem regra de transição.',
 'apply_payment_event.', null, '[]', 'open', 'critical', '{ADR-010}', 'Fase 0.5 item 5', null),
('RISK-FIN-R5', 'risk', 'financeiro', 'Webhook chega antes do commit da contratação',
 'A fatura fica sem subscription_id e eventos "ignorados" nunca são reprocessados (a reentrega cai como repetida).',
 'activate_paid e apply_payment_event.', null, '[]', 'open', 'high', '{ADR-008}', 'Fase 0.5 itens 2 e 5', null),
('RISK-FIN-R6', 'risk', 'financeiro', 'Carência duplicada entre SQL e Python',
 '7 dias fixos em billing.entitlements() e billing_grace_days no Python (tela e avisos).',
 'billing.entitlements(), routers/billing.py, worker.py.', null, '[]', 'open', 'high', '{ADR-011}', 'Fase 0.5 item 6', null),
('RISK-FIN-R7', 'risk', 'financeiro', 'Configuração fiscal da assinatura pode falhar pela metade',
 'create_subscription e invoiceSettings são duas chamadas; se a segunda falha, a assinatura fica sem nota fiscal configurada.',
 'apps/api/app/payments.py.', null, '[]', 'open', 'medium', '{ADR-007}', 'Fase 0.5 item 3', null),
('RISK-FIN-R8', 'risk', 'plataforma', 'APP_ENV tem "development" como padrão',
 'Fora do compose de produção, recursos de desenvolvimento (como /billing/simulate) ficam ligados.',
 'apps/api/app/config.py.', null, '[]', 'open', 'medium', '{ADR-013}', 'Fase 0.5 item 1', null),
('RISK-FIN-R9', 'risk', 'plataforma', 'Jobs perdidos se o Redis falhar',
 'notification.outbox não tem cron de recuperação: se o enqueue falha, a linha fica pendente para sempre. Fica crítico para o financeiro quando a inbox virar assíncrona.',
 'apps/api/app/queue.py, worker.py.', null, '[]', 'open', 'high', '{ADR-009}', 'Fase 2', null),
('RISK-FIN-R10', 'risk', 'segurança', 'Backend conecta como postgres e o system_tx ignora o RLS',
 'Afeta o backend inteiro, não só o financeiro. Exige ADR, inventário e rollback.',
 'apps/api/app/db.py, DATABASE_URL.', null, '[]', 'open', 'high', '{ADR-004}', 'Fase 3', null),
('RISK-FIN-R11', 'risk', 'financeiro', 'Dinheiro em numeric no banco e float no Python',
 'Risco de arredondamento em cálculos financeiros.',
 'Todo o billing e engagements.agreed_rate.', null, '[]', 'open', 'medium', '{ADR-005,DEC-FIN-A}', 'Fase 2', null),
('RISK-FIN-R12', 'risk', 'segurança', 'authenticated pode inserir/alterar assinaturas e planos',
 'Protegido só por políticas de admin (migrations 006 e 007). Revisar junto com a exposição do billing.',
 'Grants do schema billing.', null, '[]', 'open', 'medium', '{DEC-FIN-C,ADR-003}', 'Fase 3', null),

-- Decisões registradas (ADRs)
('ADR-001', 'adr', 'financeiro', 'Manter a stack atual', 'Python, FastAPI, asyncpg, PostgreSQL/Supabase, schema billing, Redis, arq, worker.py e Docker Compose. Sem TypeScript no backend, sem trocar a fila, sem schema financial.', null, null, '[]', 'accepted', 'high', '{}', 'Consenso V3', null),
('ADR-002', 'adr', 'financeiro', 'Independência de gateway (Ports and Adapters)', 'O domínio financeiro não importa FastAPI, asyncpg, Redis, arq nem o cliente do Asaas. Contratos com typing.Protocol em apps/api/app/financial/.', null, null, '[]', 'accepted', 'high', '{}', 'Consenso V3', null),
('ADR-003', 'adr', 'segurança', 'Exposição do schema billing', 'Leituras do usuário seguem com user_tx e RLS. Preferência por retirar o billing da Data API. Escritas financeiras com privilégio operacional específico.', null, null, '[]', 'open', 'high', '{DEC-FIN-C}', 'Consenso V3', null),
('ADR-004', 'adr', 'segurança', 'Roles e privilégio mínimo', 'Fronteiras desejadas: tavat_migrator, tavat_api, tavat_financial, tavat_worker. A role de login precisa ser membro de authenticated (SET ROLE do user_tx); não pode ser dona das tabelas, então o RLS passa a valer no system_tx: login, primeiro acesso, cadastros e worker precisam de inventário antes. Sem troca global do DATABASE_URL antes de homologar.', null, null, '[]', 'open', 'high', '{RISK-FIN-R10}', 'Consenso V3', null),
('ADR-005', 'adr', 'financeiro', 'Dinheiro em centavos', 'BIGINT no banco, int no Python, percentuais em basis points (15% = 1500). Conversão para reais só na camada de apresentação, preservando o JSON do frontend. Migração com expand and contract.', null, null, '[]', 'accepted', 'high', '{DEC-FIN-A}', 'Consenso V3', null),
('ADR-006', 'adr', 'financeiro', 'Assinatura, fatura, pagamento e tentativa separados', 'Assinatura = contrato; fatura = obrigação; pagamento = movimentação; tentativa = execução em um gateway. Estados de fatura usados pelo frontend (pending, overdue, paid, refunded, cancelled) e o estado trial da assinatura não são renomeados.', null, null, '[]', 'accepted', 'high', '{}', 'Consenso V3', null),
('ADR-007', 'adr', 'financeiro', 'Idempotência e operações externas', 'Gravar a intenção (transação A), confirmar, chamar o gateway fora da transação, gravar o resultado (transação B). Timeout = resultado desconhecido; antes de repetir, consultar o Asaas pelo externalReference. Idempotência interna não é garantia no gateway.', null, null, '[]', 'accepted', 'critical', '{DEC-FIN-D,RISK-FIN-R3}', 'Consenso V3', null),
('ADR-008', 'adr', 'financeiro', 'Webhook Inbox e Transactional Outbox', 'Webhook grava e responde 200; o processamento é idempotente. Evento sem correspondência fica pendente para reprocessar. Outbox no banco antes do enqueue.', null, null, '[]', 'accepted', 'high', '{RISK-FIN-R5}', 'Consenso V3', null),
('ADR-009', 'adr', 'plataforma', 'Recuperação de jobs Redis/arq', 'PostgreSQL é a fonte da verdade; Redis só distribui. Mecanismo reutilizável: FOR UPDATE SKIP LOCKED, lease, backoff, limite de tentativas, dead-letter e alerta. Vale também para notification.outbox.', null, null, '[]', 'accepted', 'high', '{RISK-FIN-R9}', 'Consenso V3', null),
('ADR-010', 'adr', 'financeiro', 'Máquina de estados financeiros', 'Transições permitidas por estado. O payload do Asaas é a foto da cobrança no envio: transições duvidosas não decidem nada, registram o evento e consultam o estado atual no gateway. Estorno e chargeback são eventos legítimos.', null, null, '[]', 'accepted', 'critical', '{RISK-FIN-R4}', 'Consenso V3', null),
('ADR-011', 'adr', 'financeiro', 'Entitlements, carência e mudança de plano', 'Uma única fonte da carência: grace_until gravado na assinatura ao entrar em atraso; SQL e Python só leem essa data. Política versionada na Fase 4. Regra da mudança de plano depende de DEC-FIN-B.', null, null, '[]', 'open', 'high', '{DEC-FIN-B,RISK-FIN-R6}', 'Consenso V3', null),
('ADR-012', 'adr', 'financeiro', 'Ledger por partidas dobradas', 'Lançamentos imutáveis, correções por estorno contábil, débitos e créditos sempre fecham, cada lançamento com origem única.', null, null, '[]', 'accepted', 'high', '{}', 'Consenso V3', null),
('ADR-013', 'adr', 'financeiro', 'Isolamento do FakeGateway', 'Gateway e ambiente declarados explicitamente. Em produção, o boot falha com Fake, com sandbox, sem chave ou com gateway desconhecido. /billing/simulate não é registrada em produção.', null, null, '[]', 'accepted', 'critical', '{RISK-FIN-R1,RISK-FIN-R8}', 'Consenso V3', null),
('ADR-014', 'adr', 'financeiro', 'Migração entre fornecedores', 'Gradual e multi-gateway: novos clientes no novo gateway, antigos migrados com cuidado de não cobrar em dobro. Não implementar fornecedores futuros sem necessidade real.', null, null, '[]', 'accepted', 'low', '{}', 'Consenso V3', null),
('ADR-015', 'adr', 'marketplace', 'Split, repasses e limites de custódia', 'Split não é custódia. A Tavat não mantém dinheiro de terceiros sem estrutura jurídica. Implementar só após homologar subcontas e split.', null, null, '[]', 'open', 'medium', '{DEC-FIN-E}', 'Consenso V3', null),

-- Consolidação
('NOTE-FIN-V31', 'note', 'financeiro', 'Módulo financeiro: análise consolidada V3.1',
 'Onde estamos, o que já está decidido, o roteiro e as correções críticas. Documentos técnicos em docs/financial/.',
 null, null, '[]', 'open', 'high', '{}', 'docs/financial/README.md',
 $md$## Onde estamos

Hoje existe uma integração com o Asaas bem feita, mas ainda não uma infraestrutura financeira. A stack atual é adequada e será mantida. Os percentuais são estimativas pela leitura do código, não progresso homologado.

| Área | Maturidade |
| --- | --- |
| Inventário | ~80% |
| Desacoplamento | ~10% |
| Consistência | ~20% |
| Segurança e governança | ~30% |
| Evolução comercial | ~35% |
| Marketplace | ~5% |
| Multi-gateway | 0% |

## Roteiro

| Fase | Conteúdo |
| --- | --- |
| 0. Documentação | AS-IS, TO-BE, matriz de aproveitamento e decisões nesta central |
| 0.5. Correções críticas | Modo simulado bloqueado em produção, intenção antes da chamada ao Asaas, plano pendente, máquina de estados no webhook, carência única |
| 1. Desacoplamento | Contratos (Protocol), AsaasAdapter, FakeGateway, Registry e Router, sem mudar URLs nem JSON |
| 2. Consistência | Fatura, pagamento e tentativa separados, referências externas, centavos, inbox e outbox com recuperação |
| 3. Segurança e governança | Roles com privilégio mínimo, grants, ledger, conciliação, estornos e disputas, homologação no sandbox |
| 4. Evolução comercial | Preços e políticas versionados, portal financeiro, nota fiscal, Pix Automático |
| 5. Marketplace | Subcontas, split e repasse homologados |
| 6. Multi-gateway | Segundo gateway quando houver necessidade real |

## Correções críticas (Fase 0.5)

1. Gateway e ambiente explícitos, com boot bloqueado em produção sem chave, com Fake ou com sandbox.
2. Tabela de operações no gateway: grava a intenção, chama o Asaas fora da transação, grava o resultado. Timeout vira "desconhecido" e é conciliado pelo externalReference.
3. Criação da assinatura e configuração fiscal no mesmo fluxo.
4. Mudança de plano pendente (depende de DEC-FIN-B).
5. Webhook com transições permitidas; eventos sem correspondência ficam pendentes.
6. Carência numa única data (grace_until).

## Onde ficam as coisas

- **Decisões, riscos e ADRs:** nesta central. Discuta nos comentários de cada item.
- **Documentos técnicos (AS-IS, TO-BE, matriz):** docs/financial/ no repositório.$md$);
