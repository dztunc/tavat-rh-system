Tirão, considerando que você já vai nascer com um cliente de **5 mil funcionários**, eu estruturaria esse projeto desde o início como um SaaS B2B corporativo, preparado para atender centenas de empresas e dezenas de milhares de colaboradores.

A boa notícia é que, pela natureza da aplicação, **atender 50 mil funcionários é perfeitamente plausível com uma infraestrutura relativamente barata**, desde que a arquitetura seja bem construída e validada com testes de carga.

O maior desafio será o isolamento dos dados, a disponibilidade e os picos de acesso quando as escalas forem publicadas.

# 1. Minha recomendação executiva

Eu escolheria uma terceira alternativa, híbrida, aproveitando inclusive sua experiência com Docker, Traefik, PostgreSQL e Supabase.

| Componente | Tecnologia recomendada |
|---|---|
| Infraestrutura | Hostinger VPS |
| Frontend | Next.js |
| Backend | NestJS ou FastAPI |
| Banco de dados | Supabase PostgreSQL gerenciado |
| Autenticação | Supabase Auth |
| Cache | Redis, conforme necessidade |
| Processamento assíncrono | Worker + fila |
| Proxy reverso | Traefik |
| Containers | Docker Compose inicialmente |
| CDN e proteção | Cloudflare |
| Armazenamento de arquivos | Supabase Storage |
| CI/CD | GitHub Actions |
| Monitoramento | Grafana + Prometheus ou serviço gerenciado |
| Arquitetura do SaaS | Multi-tenant com isolamento por empresa |
| Aplicativo mobile | PWA inicialmente |

**Eu dispensaria a Vercel inicialmente e manteria o PostgreSQL gerenciado fora da VPS.**

Assim você controla a camada de aplicação, reduz o custo operacional e deixa a administração da parte mais crítica da infraestrutura com um serviço especializado.

---

# 2. Entendendo o comportamento do seu SaaS

Antes de dimensionar a infraestrutura, precisamos entender como ela será utilizada.

Imagine a seguinte distribuição hipotética.

| Perfil | 5 mil funcionários | 50 mil funcionários |
|---|---:|---:|
| Colaboradores | 4.725 | 47.250 |
| Gerentes | 250 | 2.500 |
| RH e administradores | 25 | 250 |
| **Total** | **5.000** | **50.000** |

A aplicação terá uma característica muito favorável para escalabilidade.

A maior parte dos usuários irá apenas consultar informações.

### Colaborador

- Consultar escala semanal e mensal.
- Consultar horários de entrada e saída.
- Consultar folgas.
- Receber notificações.
- Solicitar troca de turno futuramente.
- Confirmar ciência da escala.

### Gerente

- Criar escalas.
- Distribuir folgas.
- Alterar horários.
- Administrar equipes.
- Validar conflitos.
- Publicar escalas.
- Simular cenários de cobertura.

### RH

- Administrar colaboradores.
- Configurar jornadas e regras.
- Acompanhar as unidades.
- Auditar alterações.
- Gerenciar exceções.
- Extrair relatórios.
- Aprovar escalas, caso a empresa exija.

### Administrador do SaaS

- Cadastrar empresas.
- Gerenciar assinaturas.
- Controlar funcionalidades contratadas.
- Monitorar consumo.
- Gerenciar faturamento.
- Administrar a plataforma.

O administrador do SaaS não deve ter acesso automático aos dados pessoais dos colaboradores.

## Estimativa de utilização

Para dimensionamento inicial, adotaria a seguinte hipótese de carga.

| Indicador | 5 mil usuários | 50 mil usuários |
|---|---:|---:|
| Usuários simultâneos normais, 2% | 100 | 1.000 |
| Usuários simultâneos em pico, 10% | 500 | 5.000 |
| Pico extraordinário, 20% | 1.000 | 10.000 |
| Consultas diárias, 3 por pessoa | 15.000 | 150.000 |
| Consultas mensais, 30 dias | 450.000 | 4.500.000 |

Esses números são premissas para testes de carga, ainda sem medições reais do produto.

Imagine que o RH publique uma escala e 10 mil pessoas acessem o sistema em cinco minutos.

- 33,3 acessos por segundo.
- Considerando cinco requisições de API por acesso.
- Aproximadamente 167 requisições por segundo.

Se essas mesmas pessoas acessarem em apenas um minuto, chegamos a **833 requisições por segundo**.

É para esse tipo de evento que eu prepararia a arquitetura.

---

# 3. Comparação dos cenários de infraestrutura

## Cenário 1 — Supabase + Vercel + VPS

```mermaid
flowchart TD
    A[Usuários] --> B[Vercel]
    B --> C[Frontend Next.js]
    C --> D[Supabase Auth]
    C --> E[Supabase PostgreSQL]
    C --> F[VPS Hostinger]
    F --> G[Motor de escalas]
    F --> H[Workers e integrações]
    G --> E
    H --> E
```

### Vantagens

- Implantação rápida.
- Excelente experiência para desenvolvimento.
- Deploy automático.
- Ambientes de preview.
- Banco gerenciado.
- Autenticação pronta.
- Escalabilidade independente dos componentes.

### Desvantagens

- Três fornecedores principais.
- Maior quantidade de componentes distribuídos.
- Custos variáveis conforme consumo.
- Possibilidade de duplicação de responsabilidades entre backend e funções serverless.
- Maior complexidade para investigar determinados problemas.

A Vercel Pro custa a partir de US$ 20 mensais, com um assento de implantação e créditos de consumo incluídos. O plano Hobby é destinado a uso não comercial. [Vercel Knowledge Base](https://vercel.com/kb/guide/vercel-vs-northflank?utm_source=chatgpt.com)

**Minha avaliação — 8,5/10**

É uma excelente alternativa para colocar o produto no ar rapidamente, principalmente se o frontend já estiver desenvolvido e integrado à Vercel.

---

## Cenário 2 — Tudo dentro da VPS

```mermaid
flowchart TD
    A[Usuários] --> B[Cloudflare]
    B --> C[Traefik]

    subgraph VPS[Hostinger VPS]
        C --> D[Next.js]
        D --> E[API]
        E --> F[PostgreSQL]
        E --> G[Redis]
        G --> H[Workers]
        H --> F
        E --> I[Autenticação]
    end

    F --> J[Backup externo]
```

Nesse cenário, você administra toda a infraestrutura.

### Vantagens

- Menor custo direto inicial.
- Controle completo do ambiente.
- Liberdade para configurar o PostgreSQL.
- Comunicação local entre os containers.
- Sem cobrança de autenticação por usuário na infraestrutura própria.
- Facilidade para utilizar ferramentas open source.

### Desvantagens

Você assume integralmente:

- Backup e restauração.
- Atualizações do PostgreSQL.
- Segurança do sistema operacional.
- Gestão de vulnerabilidades.
- Autenticação e recuperação de senha.
- Replicação.
- Monitoramento de disco.
- Recuperação de desastre.
- Disponibilidade do banco.

O principal problema é que, se essa VPS ficar indisponível, **todas as empresas poderão perder simultaneamente o acesso às escalas**.

Mesmo com Docker Swarm, se existir apenas uma máquina física ou virtual, continuará existindo um ponto único de falha.

### Configuração que eu utilizaria

| Recurso | Configuração inicial |
|---|---|
| VPS | KVM 4 |
| CPU | 4 vCPU |
| Memória | 16 GB |
| Disco | 200 GB NVMe |
| Banco | PostgreSQL |
| Pool de conexões | PgBouncer |
| Backup | pgBackRest + armazenamento externo |
| Recuperação | WAL contínuo |
| Autenticação | Keycloak ou solução equivalente |
| Monitoramento | Prometheus + Grafana |

**Minha avaliação — 7/10**

Você tem conhecimento técnico suficiente para administrar essa arquitetura. Minha preocupação está no tempo que isso consumirá enquanto você também estiver desenvolvendo e comercializando o produto.

---

## Cenário 3 — VPS + Supabase gerenciado ⭐

Essa é a alternativa que eu utilizaria.

```mermaid
flowchart TD
    A[Colaboradores] --> D[Cloudflare]
    B[Gerentes] --> D
    C[RH] --> D

    D --> E[Traefik]

    subgraph VPS[Hostinger VPS Brasil]
        E --> F[Frontend Next.js]
        E --> G[API Backend]
        F --> G
        G --> H[Redis]
        H --> I[Workers]
        I --> J[Motor de escalas]
    end

    subgraph SUP[Supabase São Paulo]
        K[Auth]
        L[(PostgreSQL)]
        M[Storage]
        N[Backups]
        L --> N
    end

    F --> K
    G --> K
    G --> L
    G --> M
    J --> L
    I --> O[Notificações]
```

O Supabase disponibiliza a região de São Paulo, `sa-east-1`, e a Hostinger oferece VPS no Brasil. Eu escolheria as duas localizações brasileiras e mediria a latência entre elas antes da implantação definitiva. [Supabase](https://supabase.com/regions?utm_source=chatgpt.com)

### O que ficará na VPS

- Frontend.
- Backend.
- Regras de negócio.
- Motor de geração de escalas.
- Processamento de arquivos.
- Importação de colaboradores.
- Integrações com sistemas de RH.
- Filas.
- Cache.
- Notificações.
- Processamentos agendados.

### O que ficará no Supabase

- PostgreSQL.
- Autenticação.
- Controle de acesso por linha.
- Arquivos privados.
- Backups gerenciados do banco.
- Gestão de sessões.

### Por que essa é minha escolha?

Porque você consegue aumentar a capacidade da aplicação sem precisar migrar imediatamente o banco de dados.

Também consegue substituir a Hostinger futuramente por AWS, Hetzner, DigitalOcean ou outro fornecedor, mantendo o banco e a autenticação funcionando.

A VPS ainda será um ponto único de falha para a aplicação até a inclusão de uma segunda máquina.

**Minha avaliação — 9,5/10**

---

# 4. Quanto custa cada alternativa?

Consultei os preços disponibilizados pelos fornecedores.

## Hostinger VPS

| Plano | vCPU | RAM | NVMe | Promocional/mês | Renovação/mês |
|---|---:|---:|---:|---:|---:|
| KVM 1 | 1 | 4 GB | 50 GB | R$ 29,99 | R$ 59,99 |
| KVM 2 | 2 | 8 GB | 100 GB | R$ 43,99 | R$ 77,99 |
| **KVM 4** | **4** | **16 GB** | **200 GB** | **R$ 59,99** | **R$ 149,99** |

Os preços promocionais consultados consideram contratação de 24 meses. No KVM 4, o compromisso inicial é de R$ 1.439,76. [Hostinger](https://www.hostinger.com/br/ofertas-black-friday-vps?utm_source=chatgpt.com)

## Supabase

O plano Pro possui assinatura de US$ 25 mensais e inclui US$ 10 em créditos de processamento.

| Banco | Memória | Compute/mês | Total Pro estimado |
|---|---:|---:|---:|
| Micro | 1 GB | US$ 10 | US$ 25 |
| **Small** | **2 GB** | **US$ 15** | **US$ 30** |
| Medium | 4 GB | US$ 60 | US$ 75 |

O plano Pro também inclui:

- 100 mil usuários ativos mensais na autenticação convencional.
- 8 GB de disco de banco por projeto.
- 250 GB de transferência incluída.
- Backup diário com retenção de sete dias.

O consumo adicional é cobrado conforme as regras do plano. [Supabase](https://supabase.com/pricing?sid=64e5669c-ce53-472a-a7e5-7c6cf3b416b8\&utm_source=chatgpt.com)

Isso significa que você pode chegar aos **50 mil usuários ativos mensais sem ultrapassar a franquia padrão de autenticação**.

Isso não garante que a capacidade de processamento do banco Small seja suficiente para todos os padrões de acesso.

## Comparativo financeiro

Para facilitar o planejamento, vou utilizar um dólar hipotético de R$ 5,50.

| Arquitetura | Custo mensal inicial | Custo após renovação da VPS |
|---|---:|---:|
| Supabase Small + Vercel Pro + KVM 2 | R$ 318,99 | R$ 352,99 |
| Full VPS KVM 4 | R$ 59,99 | R$ 149,99 |
| Supabase Small + KVM 2 | R$ 208,99 | R$ 242,99 |
| **Supabase Small + KVM 4** | **R$ 224,99** | **R$ 314,99** |
| Supabase Medium + KVM 4 | R$ 472,49 | R$ 562,49 |
| Supabase Medium + 2 KVM 4 | R$ 532,48 | R$ 712,48 |

Valores de infraestrutura básica, sem impostos, IOF, domínio, serviços de e-mail, backups externos, balanceador adicional, monitoramento pago e excedentes.

Eu começaria com **R$ 224,99 mensais de infraestrutura básica**, reservando uma margem operacional para os demais serviços.

---

# 5. Agora a decisão mais importante — arquitetura multi-tenant

Essa decisão terá mais impacto no futuro do seu SaaS do que a escolha entre Vercel e Hostinger.

Existem quatro modelos principais.

## Modelo A — Banco compartilhado e tabelas compartilhadas

Também conhecido como **Shared Database, Shared Schema**.

```mermaid
flowchart TD
    A[Empresa A] --> D[API]
    B[Empresa B] --> D
    C[Empresa C] --> D

    D --> E[Autorização e RLS]

    subgraph DB[PostgreSQL compartilhado]
        E --> F[Funcionários]
        E --> G[Escalas]
        E --> H[Unidades]
        E --> I[Turnos]
    end
```

Todas as empresas utilizam as mesmas tabelas, com uma coluna identificando a empresa proprietária dos dados.

Exemplo simplificado da tabela de colaboradores.

| id | tenant_id | nome | unidade |
|---:|---|---|---|
| 1 | empresa_a | João | Goiânia |
| 2 | empresa_a | Maria | Brasília |
| 3 | empresa_b | Pedro | São Paulo |
| 4 | empresa_c | Ana | Curitiba |

Exemplo da tabela de escalas.

| tenant_id | employee_id | data | jornada |
|---|---:|---|---|
| empresa_a | 1 | 04/01/2027 | 08h–18h |
| empresa_a | 2 | 04/01/2027 | Folga |
| empresa_b | 3 | 04/01/2027 | 09h–19h |
| empresa_c | 4 | 04/01/2027 | 07h–17h |

### Vantagens

- Uma única estrutura de banco.
- Uma migration atende todas as empresas.
- Menor custo.
- Facilidade para cadastrar novos clientes.
- Facilidade para atualizar o sistema.
- Melhor aproveitamento dos recursos.
- Analytics centralizado com controles de acesso.

### Desvantagens

- Maior responsabilidade sobre o isolamento lógico.
- Uma empresa muito grande pode consumir recursos das demais.
- Restauração individual de uma empresa é mais trabalhosa.
- Uma falha de autorização pode atingir múltiplos clientes.

### Minha recomendação

**Esse deve ser o modelo inicial do seu SaaS.**

Utilizaria o PostgreSQL com Row Level Security (RLS), além das validações obrigatórias no backend.

---

## Modelo B — Um schema por empresa

```mermaid
flowchart TD
    A[Backend] --> B[(PostgreSQL)]
    B --> C[Schema empresa_a]
    B --> D[Schema empresa_b]
    B --> E[Schema empresa_c]

    C --> F[Escalas A]
    D --> G[Escalas B]
    E --> H[Escalas C]
```

Exemplo:

```sql
empresa_a.employees
empresa_a.schedules

empresa_b.employees
empresa_b.schedules

empresa_c.employees
empresa_c.schedules
```

É uma possibilidade, mas eu evitaria para esse produto.

Imagine que você tenha 500 empresas e 40 tabelas por empresa.

Você passaria a administrar 20 mil tabelas, além de precisar executar alterações estruturais em centenas de schemas.

E todas continuariam compartilhando os recursos do mesmo servidor PostgreSQL.

**Minha avaliação — 5/10.**

---

## Modelo C — Um banco de dados por empresa

```mermaid
flowchart TD
    A[Aplicação SaaS] --> B[Identificação da empresa]
    B --> C[Gerenciador de conexões]
    C --> D[(Banco Empresa A)]
    C --> E[(Banco Empresa B)]
    C --> F[(Banco Empresa C)]
    C --> G[(Banco Empresa D)]
```

Aqui existem duas possibilidades diferentes.

### C.1 — Vários bancos em um PostgreSQL na VPS

```text
PostgreSQL
├── saas_control
├── customer_001
├── customer_002
├── customer_003
└── customer_004
```

Você ganha separação lógica entre bancos, mas continua compartilhando CPU, memória, disco e disponibilidade do servidor.

### C.2 — Um projeto Supabase por empresa

Cada empresa possui seu próprio ambiente de banco, autenticação e armazenamento.

O problema passa a ser o custo e a administração.

Considerando uma organização Pro e projetos Micro adicionais de US$ 10 por mês, com os créditos de compute aplicados uma vez à organização, temos a seguinte estimativa. [Supabase](https://supabase.com/pricing?sid=64e5669c-ce53-472a-a7e5-7c6cf3b416b8\&utm_source=chatgpt.com)

| Empresas | Supabase mensal | Em reais |
|---:|---:|---:|
| 1 | US$ 25 | R$ 137,50 |
| 10 | US$ 115 | R$ 632,50 |
| 50 | US$ 515 | R$ 2.832,50 |
| 100 | US$ 1.015 | R$ 5.582,50 |
| 500 | US$ 5.015 | R$ 27.582,50 |
| 1.000 | US$ 10.015 | R$ 55.082,50 |

É uma projeção matemática, sujeita aos limites comerciais de projetos e ao consumo de cada ambiente.

Imagine cadastrar uma empresa com apenas 10 funcionários e assumir imediatamente um custo adicional de aproximadamente R$ 55 por mês somente pelo banco.

Isso pode comprometer bastante sua margem comercial.

**Eu reservaria esse modelo para clientes corporativos que paguem pelo isolamento dedicado.**

---

# 6. Modelo D — A arquitetura que eu construiria para o futuro

## Multi-tenant híbrido

Você começa compartilhando o banco e permite que determinados clientes tenham bancos dedicados quando isso fizer sentido.

```mermaid
flowchart TD
    A[Aplicação SaaS] --> B[Autenticação]
    B --> C[Identificação do tenant]
    C --> D[(Catálogo de empresas)]
    D --> E[Roteamento de dados]

    E --> F[(Banco compartilhado 01)]
    E --> G[(Banco compartilhado 02)]
    E --> H[(Banco dedicado)]

    F --> I[Empresas A, B e C]
    G --> J[Empresas D, E e F]
    H --> K[Empresa Enterprise]
```

Imagine a seguinte distribuição futura.

| Empresa | Funcionários | Infraestrutura |
|---|---:|---|
| Empresa A | 15 | Compartilhada |
| Empresa B | 150 | Compartilhada |
| Empresa C | 800 | Compartilhada |
| Empresa D | 5.000 | Compartilhada |
| Empresa E | 12.000 | Compartilhada ou dedicada |
| Empresa F | 30.000 | Dedicada, conforme contrato e carga |

O número de funcionários sozinho não deve determinar a mudança.

Eu utilizaria critérios como:

- Exigência contratual.
- Necessidade de recuperação individual.
- Consumo excessivo de recursos.
- Requisitos específicos de segurança.
- SLA contratado.
- Necessidade de integrações exclusivas.
- Rentabilidade do contrato.

### Isso também vira um produto comercial

| Funcionalidade | Starter | Business | Enterprise |
|---|:---:|:---:|:---:|
| Escala 5x2 | ✅ | ✅ | ✅ |
| Gestão de equipes | ✅ | ✅ | ✅ |
| Relatórios avançados | — | ✅ | ✅ |
| Integração via API | — | ✅ | ✅ |
| SSO corporativo | — | Opcional | ✅ |
| Banco dedicado | — | — | Opcional |
| Backup personalizado | — | — | ✅ |
| SLA personalizado | — | — | ✅ |

Você transforma uma decisão de infraestrutura em uma possibilidade de receita adicional.

Eu prepararia o código para esse modelo desde o início, mas implementaria efetivamente o roteamento entre bancos somente quando surgisse a necessidade.

---

# 7. Como eu estruturaria o banco de dados

Pensando na primeira empresa com 5 mil colaboradores, existe uma diferença importante entre cliente, empresa jurídica, unidade e departamento.

Um único cliente poderá possuir dezenas de CNPJs e centenas de unidades.

Você conhece bem esse cenário pela estrutura do Grupo Saga.

Portanto, eu utilizaria a seguinte hierarquia.

```mermaid
flowchart TD
    A[Tenant ou grupo empresarial] --> B[Empresa jurídica A]
    A --> C[Empresa jurídica B]

    B --> D[Unidade Goiânia]
    B --> E[Unidade Brasília]
    C --> F[Unidade São Paulo]

    D --> G[Departamento comercial]
    D --> H[Departamento administrativo]

    G --> I[Equipe 01]
    G --> J[Equipe 02]

    I --> K[Colaboradores]
    J --> L[Colaboradores]
```

O `tenant_id` representa o cliente contratante da plataforma. Um tenant pode possuir vários CNPJs.

## Estrutura de schemas

Organizaria os schemas por domínio de negócio.

| Schema | Responsabilidade |
|---|---|
| `platform` | Clientes, planos e configurações |
| `identity` | Usuários, vínculos e permissões |
| `organization` | Empresas, unidades e equipes |
| `workforce` | Colaboradores e contratos |
| `scheduling` | Escalas, jornadas e folgas |
| `compliance` | Regras e validações |
| `notification` | Comunicação e notificações |
| `audit` | Histórico de alterações |
| `billing` | Assinaturas e faturamento |
| `integration` | Integrações com sistemas externos |

## Principais tabelas

| Tabela | Finalidade |
|---|---|
| `platform.tenants` | Clientes do SaaS |
| `platform.plans` | Planos disponíveis |
| `platform.subscriptions` | Assinaturas |
| `identity.user_profiles` | Perfis de acesso |
| `identity.memberships` | Vínculos entre usuários e tenants |
| `identity.roles` | Papéis de acesso |
| `identity.permissions` | Permissões |
| `identity.management_scopes` | Equipes sob responsabilidade dos gerentes |
| `organization.companies` | Empresas e CNPJs |
| `organization.branches` | Unidades |
| `organization.departments` | Departamentos |
| `organization.teams` | Equipes |
| `workforce.employees` | Colaboradores |
| `workforce.contracts` | Contratos de trabalho |
| `workforce.absences` | Férias e afastamentos |
| `scheduling.shift_templates` | Modelos de turno |
| `scheduling.work_patterns` | Padrões de jornada |
| `scheduling.schedules` | Escalas |
| `scheduling.schedule_versions` | Versões das escalas |
| `scheduling.assignments` | Distribuição diária de jornadas |
| `scheduling.swap_requests` | Solicitações de troca |
| `scheduling.publications` | Publicações |
| `compliance.rules` | Regras configuráveis |
| `compliance.violations` | Conflitos identificados |
| `audit.events` | Auditoria |
| `notification.outbox` | Fila persistente de notificações |

Um detalhe fundamental é separar **usuário de colaborador**.

Um funcionário pode estar cadastrado no sistema sem nunca ter realizado login. Da mesma forma, um usuário do RH terceirizado poderá administrar mais de uma empresa.

---

# 8. Quanto espaço 50 mil funcionários ocuparão?

Vamos considerar uma modelagem que registra individualmente cada dia do colaborador, incluindo as folgas.

| Funcionários | Registros em 30 dias | Registros anuais | Registros em 5 anos |
|---:|---:|---:|---:|
| 5.000 | 150.000 | 1.825.000 | 9.125.000 |
| 10.000 | 300.000 | 3.650.000 | 18.250.000 |
| 25.000 | 750.000 | 9.125.000 | 45.625.000 |
| **50.000** | **1.500.000** | **18.250.000** | **91.250.000** |
| 100.000 | 3.000.000 | 36.500.000 | 182.500.000 |
| 1.000.000 | 30.000.000 | 365.000.000 | 1.825.000.000 |

Para o PostgreSQL, 18 milhões de registros anuais representam um volume administrável com uma modelagem adequada.

Considerando uma estimativa de 250 a 500 bytes por registro, incluindo índices básicos:

| Funcionários | Armazenamento anual estimado |
|---:|---:|
| 5.000 | 456 MB a 913 MB |
| 10.000 | 913 MB a 1,83 GB |
| 50.000 | 4,56 GB a 9,13 GB |
| 100.000 | 9,13 GB a 18,25 GB |
| 1.000.000 | 91,25 GB a 182,50 GB |

Essa estimativa contempla somente os registros diários de escala. Auditoria, versões, usuários, notificações e outras tabelas aumentarão o consumo.

Isso mostra que os 8 GB iniciais do Supabase poderão ser ultrapassados durante o crescimento. Não vejo isso como motivo para abandonar a plataforma.

### Índices fundamentais

Eu começaria com índices semelhantes a estes:

```sql
CREATE INDEX idx_assignment_employee_date
ON scheduling.assignments (
    tenant_id,
    employee_id,
    work_date
);

CREATE INDEX idx_assignment_team_date
ON scheduling.assignments (
    tenant_id,
    team_id,
    work_date
);

CREATE INDEX idx_assignment_schedule
ON scheduling.assignments (
    tenant_id,
    schedule_version_id
);
```

Também utilizaria chaves estrangeiras compostas com `tenant_id` para impedir que uma escala de uma empresa referencie acidentalmente um funcionário de outra.

O particionamento mensal por data poderá ser introduzido quando as medições demonstrarem necessidade, especialmente para retenção de histórico.

---

# 9. Segurança e isolamento das empresas

Essa é uma das partes em que eu seria mais rigoroso.

Imagine um gerente da empresa A tentando acessar uma escala pertencente à empresa B.

O sistema precisa impedir isso mesmo que exista um erro na interface.

## Camadas de proteção

```mermaid
flowchart TD
    A[Usuário autenticado] --> B[Validação do token]
    B --> C[Vínculo ativo com a empresa]
    C --> D[Permissão funcional]
    D --> E[Escopo de unidade ou equipe]
    E --> F[Políticas RLS]
    F --> G[(PostgreSQL)]
    G --> H[Auditoria]
```

### Matriz de permissões inicial

| Ação | Colaborador | Gerente | RH | Admin. da empresa |
|---|:---:|:---:|:---:|:---:|
| Ver própria escala | ✅ | ✅ | ✅ | ✅ |
| Ver escala da equipe | — | ✅ | ✅ | ✅ |
| Ver todas as unidades | — | — | ✅ | ✅ |
| Montar escala | — | ✅ | ✅ | Conforme perfil |
| Alterar escala | — | ✅ | ✅ | Conforme perfil |
| Publicar escala | — | ✅ | ✅ | Conforme perfil |
| Cadastrar funcionário | — | — | ✅ | ✅ |
| Configurar regras | — | — | ✅ | ✅ |
| Gerenciar permissões | — | — | Limitado | ✅ |
| Acessar outra empresa sem vínculo | — | — | — | — |

Aplicaria uma combinação de:

- **RBAC** — controle pelo papel do usuário.
- **Escopo organizacional** — controle por empresa, unidade, departamento e equipe.
- **RLS** — proteção diretamente no PostgreSQL.
- **Auditoria** — registro das alterações realizadas.

Um cuidado específico com Supabase é que a chave privilegiada `service_role` pode ignorar as políticas RLS. Portanto, evitaria utilizá-la como credencial padrão das requisições dos usuários. [Supabase Docs](https://supabase.com/docs/guides/database/postgres/row-level-security?utm_source=chatgpt.com)

O backend deve operar com credenciais restritas e contexto de identidade validado.

Também incluiria testes automatizados utilizando pelo menos duas empresas fictícias, verificando tentativas de leitura, alteração, exportação e exclusão entre elas.

---

# 10. O segredo para escalar a aplicação

Eu separaria o produto em dois comportamentos.

## 10.1. Escrita e processamento

Utilizado principalmente pelos gerentes e RH.

É a parte mais pesada computacionalmente.

- Construção das escalas.
- Validação de conflitos.
- Cálculo de cobertura.
- Distribuição de funcionários.
- Geração automática de folgas.
- Processamento de importações.
- Geração de relatórios.

## 10.2. Leitura e consulta

Utilizado pela maioria dos colaboradores.

Essa parte precisa ser extremamente rápida.

```mermaid
flowchart TD
    A[Gerente monta escala] --> B[Validação]
    B --> C[Publicação de versão]
    C --> D[(PostgreSQL)]
    C --> E[Fila de processamento]
    E --> F[Preparação das consultas]
    F --> G[(Redis)]

    H[Colaborador consulta] --> I[API autorizada]
    I --> J{Cache disponível?}
    J -->|Sim| G
    J -->|Não| D
```

Quando um gerente publicar uma escala, o sistema poderá preparar antecipadamente os dados de consulta dos colaboradores.

Exemplo de chave de cache:

```text
schedule:{tenant_id}:{employee_id}:{year_month}:{version}
```

Assim, quando milhares de funcionários abrirem a aplicação, parte significativa das consultas poderá ser atendida pelo Redis.

A autorização deve acontecer antes da leitura do cache, com invalidação das versões antigas e tratamento de desligamentos.

Eu implementaria primeiro as consultas eficientes no PostgreSQL e adicionaria esse cache conforme os resultados dos testes de carga.

## Versionamento de escalas

Considero isso obrigatório para o produto.

Uma escala deverá passar por estados como:

```mermaid
stateDiagram-v2
    [*] --> Rascunho
    Rascunho --> Validacao
    Validacao --> Rascunho: Conflitos
    Validacao --> Aprovada
    Aprovada --> Publicada
    Publicada --> Substituida: Nova versão
    Substituida --> Arquivada
```

Isso permitirá responder a perguntas importantes:

- Qual era a escala publicada originalmente?
- Quem alterou a folga?
- Quando ela foi alterada?
- Qual gerente realizou a alteração?
- O colaborador foi notificado?
- Qual versão estava vigente naquela data?

Esse histórico poderá ser um diferencial comercial importante.

---

# 11. O motor inteligente de escalas

Aqui existe uma oportunidade que vai muito além do cadastro manual de jornadas.

Eu prepararia o projeto para possuir um motor independente de otimização matemática.

Você pode começar com o **Google OR-Tools, utilizando CP-SAT**, executado em um worker Python.

A arquitetura ficaria assim:

```mermaid
flowchart TD
    A[Gerente solicita escala] --> B[API]
    B --> C[Fila de processamento]
    C --> D[Worker Python]
    D --> E[Motor OR-Tools]
    F[Regras de jornada] --> E
    G[Disponibilidade] --> E
    H[Cobertura mínima] --> E
    I[Preferências] --> E
    E --> J[Escala sugerida]
    J --> K[Revisão do gerente]
    K --> L[Publicação]
```

O motor poderia receber:

- Quantidade de colaboradores.
- Escala 5x2.
- Horários de funcionamento.
- Cobertura mínima por faixa horária.
- Competências necessárias.
- Férias.
- Afastamentos.
- Restrições individuais.
- Folgas anteriores.
- Preferências.
- Regras específicas da empresa.
- Regras trabalhistas previamente validadas.

E tentar encontrar uma distribuição que minimize:

- Horas extras.
- Falta de cobertura.
- Desigualdade na distribuição de folgas.
- Alterações em escalas já publicadas.
- Conflitos de disponibilidade.

Eu dividiria os problemas por unidade, equipe e período, evitando tentar resolver uma escala de 50 mil colaboradores em uma única operação matemática, salvo quando houver dependências que exijam coordenação entre equipes.

Esse processamento poderá consumir muito mais CPU que a própria aplicação web.

Por isso, o worker deve ser independente desde o início.

---

# 12. Dois custos escondidos que você precisa conhecer

## Autenticação corporativa

Como você já trabalha com Microsoft, OAuth e Supabase, provavelmente vai considerar oferecer login corporativo aos clientes.

O Supabase Pro inclui 100 mil usuários ativos mensais convencionais, porém o SSO empresarial SAML possui uma precificação distinta, com 50 usuários incluídos e US$ 0,015 por usuário ativo excedente. [Supabase Docs](https://supabase.com/docs/guides/platform/manage-your-usage/monthly-active-users-sso?utm_source=chatgpt.com)

| Usuários ativos via SAML | Custo adicional mensal aproximado |
|---:|---:|
| 500 | R$ 37,13 |
| 5.000 | R$ 408,38 |
| 10.000 | R$ 820,88 |
| 50.000 | R$ 4.120,88 |

Isso muda completamente a composição do custo.

Eu disponibilizaria autenticação convencional inicialmente e trataria SAML corporativo como funcionalidade adicional contratada.

Também configuraria um SMTP próprio desde o primeiro dia. O serviço de e-mail integrado ao Supabase Auth tem limite padrão de apenas dois e-mails por hora, insuficiente para a ativação de milhares de contas. [Supabase Docs](https://supabase.com/docs/guides/auth/rate-limits?utm_source=chatgpt.com)

É importante descobrir quantos funcionários do primeiro cliente possuem e-mail individual e definir um processo seguro de ativação para os demais.

## Recuperação de desastre

O backup diário do Supabase Pro pode representar a perda de até um dia de alterações em determinadas situações.

O recurso de recuperação para um ponto específico no tempo, chamado PITR, custa aproximadamente US$ 100 mensais adicionais para sete dias de retenção. [Supabase Docs](https://supabase.com/docs/guides/platform/backups?utm_source=chatgpt.com)

Isso representa aproximadamente R$ 550 mensais adicionais no nosso cenário cambial.

Para uma aplicação corporativa com 5 mil funcionários, eu avaliaria essa contratação antes de tornar a plataforma o único canal operacional de escalas.

Manteria também cópias independentes e criptografadas das escalas publicadas, backups dos arquivos e testes periódicos de restauração.

---

# 13. Como eu escalaria de 5 mil para 1 milhão de usuários

Os estágios abaixo são referências para planejamento. A mudança de infraestrutura deve ser orientada por métricas.

| Componente | 5 mil | 50 mil | 200 mil | 1 milhão |
|---|---|---|---|---|
| Aplicação | 1 VPS | 2 VPS | Cluster | Cluster escalável |
| Banco | Small | Medium ou superior | Dedicado | Múltiplos bancos |
| Redis | Opcional/local | Separado | Gerenciado | Distribuído conforme carga |
| Workers | 1 | 2–4 | Escaláveis | Escaláveis |
| Balanceador | Traefik | Externo | Gerenciado | Gerenciado |
| Banco por cliente | Compartilhado | Compartilhado | Híbrido | Híbrido |
| Particionamento | Avaliar | Avaliar | Provável | Provável |
| Alta disponibilidade | Limitada | Prioritária | Prioritária | Prioritária |

## Arquitetura para 50 mil funcionários

```mermaid
flowchart TD
    A[Usuários] --> B[Cloudflare]
    B --> C[Load Balancer]

    C --> D[VPS Aplicação 01]
    C --> E[VPS Aplicação 02]

    D --> F[(Redis compartilhado)]
    E --> F

    D --> G[Pool de conexões]
    E --> G

    G --> H[(Supabase PostgreSQL)]

    D --> I[Fila]
    E --> I

    I --> J[Workers]
    J --> G

    H --> K[Backup e PITR]
    J --> L[Notificações]
```

O Supabase Small possui limites padrão de 90 conexões diretas e 400 clientes pelo pooler. O Medium possui 120 conexões diretas e 600 clientes pelo pooler. [Supabase Knowledge Base](https://supabase.com/kb/troubleshooting/how-to-change-max-database-connections-_BQ8P5?utm_source=chatgpt.com)

Isso não significa que você está limitado a 400 ou 600 funcionários simultâneos.

Uma conexão pode atender várias requisições sucessivamente. O importante é controlar o pool, a duração das consultas e a quantidade de transações concorrentes.

## Métricas que determinariam o upgrade

Eu utilizaria inicialmente estes objetivos internos:

| Métrica | Objetivo |
|---|---:|
| Consulta de escala p95 | Abaixo de 300 ms |
| Operações administrativas p95 | Abaixo de 800 ms |
| CPU sustentada | Abaixo de 70% |
| Memória utilizada | Abaixo de 80% |
| Taxa de erros da API | Abaixo de 0,5% |
| Utilização do pool | Abaixo de 70% |
| Teste de pico para 50 mil pessoas | 1.000 req/s |
| Recuperação de desastre desejada | Até 2 horas |
| Perda máxima de dados desejada | Até 15 minutos |

Os dois últimos objetivos exigem uma estratégia de recuperação compatível e testes reais. Não são garantidos pela infraestrutura inicial.

---

# 14. Viabilidade financeira do SaaS

Vamos fazer uma simulação simples, exclusivamente para entender a proporção entre infraestrutura e receita.

Imagine diferentes preços mensais por funcionário.

| Funcionários | R$ 1,00 | R$ 2,50 | R$ 5,00 | R$ 10,00 |
|---:|---:|---:|---:|---:|
| 100 | R$ 100 | R$ 250 | R$ 500 | R$ 1.000 |
| 500 | R$ 500 | R$ 1.250 | R$ 2.500 | R$ 5.000 |
| 1.000 | R$ 1.000 | R$ 2.500 | R$ 5.000 | R$ 10.000 |
| **5.000** | **R$ 5.000** | **R$ 12.500** | **R$ 25.000** | **R$ 50.000** |
| 10.000 | R$ 10.000 | R$ 25.000 | R$ 50.000 | R$ 100.000 |
| **50.000** | **R$ 50.000** | **R$ 125.000** | **R$ 250.000** | **R$ 500.000** |

Considerando um preço hipotético de R$ 2,50 por funcionário e uma reserva de infraestrutura mais conservadora:

| Indicador | 5 mil funcionários | 50 mil funcionários |
|---|---:|---:|
| Receita mensal | R$ 12.500 | R$ 125.000 |
| Orçamento de infraestrutura | R$ 1.000 | R$ 3.000 |
| Infraestrutura por funcionário | R$ 0,20 | R$ 0,06 |
| Percentual da receita | 8% | 2,4% |

Essa é uma simulação, sem considerar folha de pagamento, desenvolvimento, aquisição de clientes, impostos, suporte, mensageria ou outros custos operacionais.

O que ela demonstra é que existe espaço financeiro para investir em uma infraestrutura confiável, mesmo com uma cobrança relativamente baixa por colaborador.

---

# 15. Plano para colocar no ar ainda em 2026

Hoje é **19 de dezembro de 2026**. Temos 12 dias até o encerramento do ano.

Como você mencionou que já possui um projeto, estou considerando que pelo menos parte da aplicação esteja desenvolvida. Ainda não analisei o código para confirmar o estágio atual.

Eu trabalharia com o objetivo de colocar um piloto funcional em produção até 31 de dezembro.

## Fase 1 — Infraestrutura

**19 a 21 de dezembro**

- Provisionar Hostinger KVM 4 no Brasil.
- Criar projeto Supabase Pro Small em São Paulo.
- Configurar domínio.
- Configurar Cloudflare.
- Instalar Docker.
- Configurar Traefik e HTTPS.
- Configurar firewall.
- Criar ambiente de homologação isolado.
- Configurar GitHub Actions.
- Configurar monitoramento básico.

## Fase 2 — Estrutura multi-tenant

**22 a 24 de dezembro**

- Cadastro de empresas.
- Cadastro de unidades.
- Cadastro de departamentos.
- Cadastro de colaboradores.
- Importação por CSV.
- Login.
- Permissões de RH, gerente e colaborador.
- RLS.
- Testes de isolamento.

## Fase 3 — Operação de escalas

**25 a 27 de dezembro**

- Configuração de jornadas.
- Montagem manual de escala 5x2.
- Distribuição de folgas.
- Validação de conflitos.
- Publicação de escala.
- Consulta pelo colaborador.
- Histórico de alterações.
- Exportação da escala.

## Fase 4 — Validação

**28 e 29 de dezembro**

- Gerar 50 mil funcionários fictícios.
- Gerar 18,25 milhões de registros diários de teste.
- Testar importação de 5 mil funcionários.
- Testar publicação simultânea.
- Executar testes com k6.
- Validar permissões entre empresas.
- Testar restauração de backup.
- Validar o processo de ativação das contas.
- Validar regras de jornada com o RH responsável.

## Fase 5 — Entrada em produção

**30 e 31 de dezembro**

- Cadastrar o primeiro cliente.
- Disponibilizar para uma unidade piloto.
- Liberar os primeiros gerentes.
- Liberar inicialmente entre 50 e 200 colaboradores.
- Acompanhar erros e desempenho.
- Expandir gradualmente para os 5 mil funcionários.

Se a aplicação ainda estiver em estágio inicial, restringiria o lançamento de dezembro ao piloto interno e utilizaria janeiro para a expansão.

---

# 16. O que eu deixaria para depois do lançamento

Para evitar que o projeto fique grande demais antes de começar a gerar receita:

| Funcionalidade | Prioridade |
|---|---|
| Multi-tenant | P0 |
| Segurança e isolamento | P0 |
| Cadastro de funcionários | P0 |
| Importação em massa | P0 |
| Gestão de equipes | P0 |
| Montagem manual 5x2 | P0 |
| Validação de conflitos | P0 |
| Publicação e versionamento | P0 |
| Consulta individual pelo celular | P0 |
| Auditoria | P0 |
| Backup e restauração | P0 |
| Troca de folgas | P1 |
| Notificações WhatsApp | P1 |
| Integração com ERP | P1 |
| Geração automática de escalas | P1 |
| Dashboards gerenciais | P1 |
| SSO corporativo | P1 |
| Banco dedicado por cliente | P2 |
| Aplicativo nativo | P2 |
| Previsão de demanda com IA | P2 |
| Múltiplas regiões de infraestrutura | P2 |

---

# 17. Minha decisão final se eu fosse o proprietário desse SaaS

Contrataria hoje a seguinte estrutura, sujeita à validação do projeto existente.

| Item | Escolha |
|---|---|
| VPS | **Hostinger KVM 4** |
| Região da VPS | Brasil |
| Sistema operacional | Ubuntu Server LTS |
| Orquestração inicial | Docker Compose |
| Proxy | Traefik |
| Banco | **Supabase Pro Small** |
| Região do banco | São Paulo |
| Autenticação | Supabase Auth |
| Arquitetura | Monólito modular |
| Isolamento | Multi-tenant compartilhado + RLS |
| Frontend | Next.js |
| Backend | FastAPI ou NestJS |
| Motor de otimização futuro | Python + OR-Tools |
| Cache | Redis conforme demanda |
| Mobile | PWA |
| Deploy | GitHub Actions |
| Vercel | Dispensada inicialmente |
| Kubernetes | Dispensado inicialmente |
| Custo básico promocional | **R$ 224,99/mês** |
| Orçamento operacional inicial sugerido | **R$ 500 a R$ 1.500/mês**, conforme recuperação e serviços contratados |

**E faria uma escolha arquitetural que considero fundamental para o futuro do negócio.**

Utilizaria o Supabase como fornecedor de PostgreSQL, autenticação e armazenamento, mantendo a lógica central do produto no meu próprio backend.

Regras de jornada, cálculos, geração de escalas, permissões funcionais, assinaturas e integrações permaneceriam sob seu controle.

Isso preserva a possibilidade de, futuramente, migrar o PostgreSQL para um RDS, um cluster próprio ou bancos dedicados, sem precisar reconstruir toda a aplicação.

Você consegue começar pequeno, atender o primeiro cliente de 5 mil funcionários e evoluir para 50 mil com uma arquitetura preparada para crescer, sem antecipar a complexidade operacional de uma plataforma de milhões de usuários.