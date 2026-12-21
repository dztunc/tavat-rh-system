# Plano: o Claude como entendedor geral da plataforma

> Plano técnico de 20/12/2026. Branch sugerida: `feature/ia-assistente-geral`, criada a partir da `develop`.

## 1. Como o Claude vive hoje

Hoje são **quatro usos independentes**, todos com o SDK oficial em Python (`anthropic==2.23.0`) e o modelo
`claude-opus-5-5`:

| Uso | Arquivo | Como funciona | Quem usa |
|---|---|---|---|
| Atendimento do cadastro | [onboarding.py](../apps/api/app/routers/onboarding.py) | Uma chamada com saída estruturada (JSON): classifica a resposta e extrai o valor do campo | Visitante da landing |
| Assistente de escalas | [assistant.py](../apps/api/app/routers/assistant.py) | Tool runner com 4 ferramentas (equipes, resumo, gerar rascunho, lacunas) | RH e gerentes |
| IA da documentação | [help.py](../apps/api/app/routers/help.py) | Tool runner com a documentação inteira no prompt (com cache) e 3 ferramentas (OpenAPI e sugestão de pedido) | Qualquer pessoa logada |
| Assistente do backoffice | [admin_assistant.py](../apps/api/app/routers/admin_assistant.py) | Tool runner com 8 ferramentas de leitura agregada e 2 de sugestão | Equipe Tavat |

O cliente compartilhado está em [ai.py](../apps/api/app/ai.py). A configuração (modelo e esforço por uso) está em
[config.py](../apps/api/app/config.py).

### O que já está bem feito, e deve ser mantido

- **As ferramentas rodam com a identidade de quem pergunta** (`user_tx(claims)`, com RLS). O assistente só vê o
  que a pessoa já poderia ver. Essa é a decisão mais importante de segurança, e está certa.
- **A IA sugere, a pessoa decide.** Rascunho em vez de publicação, e botões de ação confirmados na tela.
- **Fallback em caso de recusa** (`fallbacks="default"`) e tratamento de `stop_reason == "refusal"`.
- **Saída estruturada no cadastro**, com queda para o roteiro local se algo falhar.
- **Cache de prompt** na documentação e limite diário de perguntas.
- **Nenhum dado pessoal do formulário** vai para o modelo no cadastro.

### Problemas

| # | Problema | Efeito |
|---|---|---|
| 1 | **Conhecimento fatiado.** O assistente de escalas não conhece a documentação; o da documentação não vê dados; ninguém conhece marketplace, ponto, financeiro ou avisos | A pessoa precisa saber qual chat abrir, e nenhum responde "por que minha vaga foi bloqueada?" |
| 2 | **Prompts contradizem o posicionamento jurídico.** O cadastro diz "as lacunas da escala viram vagas avulsas"; a documentação e o backoffice dizem "marketplace para cobrir lacunas"; o de escalas sugere "abrir vaga no sábado 13" | A IA repete justamente a frase que o [estudo-escala-e-marketplace.md](estudo-escala-e-marketplace.md) manda evitar. Uma resposta da IA é prova tão boa quanto um panfleto |
| 3 | **Fatos do negócio copiados em cada prompt** (5x2, comissão de 15%, regras) | Cada mudança de regra exige caçar texto em quatro arquivos. O item 2 é consequência disso |
| 4 | **Sem conversa no servidor.** O front reenvia o histórico só com texto; os resultados das ferramentas se perdem a cada turno | O modelo refaz consultas, gasta mais e não há registro do que a IA viu e respondeu |
| 5 | **Sem streaming.** O servidor espera o fim de até 8 rodadas de ferramentas, com timeout de 60 s no cliente | Resposta lenta, tela parada e risco de erro 502 em perguntas maiores |
| 6 | **Cache só na documentação.** Nos assistentes de escala e backoffice, a data do dia fica no meio do prompt de sistema | Cada pergunta paga o prompt inteiro de novo |
| 7 | **Sem controle de custo por empresa.** Limite diário só na documentação; o uso de tokens não é gravado | Não dá para saber quanto cada cliente custa, nem cobrar a IA nos planos |
| 8 | **Sem avaliação.** Os testes rodam com a chave vazia, então o caminho da IA nunca é exercitado | Trocar um prompt ou o modelo é às cegas |
| 9 | **Colaborador e profissional não têm assistente** | Os dois públicos com mais dúvidas do dia a dia ficam sem ajuda |
| 10 | **Código repetido.** Os três tool runners repetem a mesma montagem (modelo, fallback, recusa, erro) | Cada melhoria precisa ser feita três vezes |

## 2. Onde queremos chegar

**Um assistente só, que entende a plataforma inteira, e que se apresenta de acordo com quem pergunta.**

- **Um núcleo comum:** cliente, execução, conversas, limites, custos e registros.
- **Um conhecimento comum:** os fatos da plataforma escritos uma vez, mais a documentação.
- **Ferramentas por área** (escalas, marketplace, ponto, financeiro, avisos, documentação e API, conta e plano). Elas
  são liberadas conforme o papel e o plano de quem pergunta.
- **Perfis:** RH e gerente, colaborador, profissional e equipe Tavat. O perfil escolhe as ferramentas e o tom, mas
  o conhecimento é o mesmo.
- **O mesmo chat em todas as telas,** sabendo a página aberta.

O que **continua separado**:

- **O atendimento do cadastro.** É um classificador de uma chamada, com saída estruturada, para visitante anônimo.
  Ele passa a usar o conhecimento comum, mas não vira chat com ferramentas.
- **O backoffice.** Mesmo núcleo, mas com outra fronteira de dados (números agregados de todas as empresas). Fica
  num perfil próprio, que nunca é liberado para clientes.

### Por que continuar no Messages API, e não em Managed Agents

As ferramentas precisam rodar **dentro da API da Tavat**, com o login e o RLS de quem pergunta. O loop com tool
runner já existe e funciona. Managed Agents faria sentido para tarefas longas num ambiente isolado, o que não é o
caso: aqui são perguntas curtas sobre dados que só a nossa API pode ler com segurança.

## 3. Desenho

### 3.1 Núcleo (`apps/api/app/ai/`)

```
ai/
  client.py        cliente, modelo por uso, fallback e recusa (o que hoje está em ai.py)
  runner.py        execução única para todos: streaming, limites, custo e registro
  knowledge.py     monta o prompt: fatos da plataforma + documentação + contexto da pessoa
  personas.py      perfis: ferramentas liberadas, tom e limites de cada público
  conversations.py conversas e mensagens no banco
  tools/
    escalas.py     as 4 de hoje, mais as que faltarem
    marketplace.py vagas, candidaturas, ofertas e regras (inclui "por que fui bloqueado")
    ponto.py       ponto do colaborador; chegada e saída do profissional
    financeiro.py  faturas da empresa; extrato do profissional
    avisos.py      notificações e lembretes
    docs.py        OpenAPI e sugestão de pedido (as de hoje)
    conta.py       plano, limites, verificação, acessos
    acoes.py       sugestões confirmadas na tela (o padrão de hoje)
```

Os roteadores de hoje viram endpoints finos que chamam `runner` com um perfil.

### 3.2 Conhecimento

1. **[fatos-da-plataforma.md](../apps/api/app/ai/fatos-da-plataforma.md),** escrito uma vez. Contém o que é a
   Tavat, o que cada produto faz, as regras de negócio, o vocabulário permitido e proibido, e a separação entre escala
   e marketplace. **Os números das regras não ficam no texto:** são lidos de `marketplace.rules` a cada 10 minutos
   ([knowledge.py](../apps/api/app/ai/knowledge.py)). Pagamento e comissão, que mudam depressa, ficam com a
   documentação.
2. **A documentação inteira** (`/docs/llms-full.txt`, que já existe), em bloco com cache.
3. **Contexto da pessoa,** no fim do prompt: papel, plano, página aberta e data.

A ordem importa para o cache: ferramentas e fatos (fixos), depois documentação (muda pouco), e só no fim o que
muda a cada pergunta. Data e página nunca entram antes do ponto de cache.

Um teste garante que nenhum prompt usa as palavras proibidas do item 4.9 do
[modelo-intermediacao.md](modelo-intermediacao.md), como o teste de vocabulário que já existe no marketplace.

### 3.3 Ferramentas por perfil

| Área | RH e gerente | Colaborador | Profissional | Equipe Tavat |
|---|---|---|---|---|
| Escalas | lê a equipe e cria rascunho | lê a própria escala e as trocas | não | agregado |
| Marketplace | as vagas da empresa e o motivo de um bloqueio | não | vagas abertas, os próprios trabalhos e as regras | agregado |
| Ponto | a equipe | o próprio | chegada e saída dos próprios trabalhos | não |
| Financeiro | faturas da empresa | não | o próprio extrato | agregado |
| Documentação e API | sim | sim | sim | sim |
| Conta e plano | sim | o próprio acesso | a própria verificação | sim |

Regras para todas as ferramentas:

- **Leitura por padrão.** Toda escrita é uma **sugestão** que a pessoa confirma na tela, ou um **rascunho**.
- **Retorno enxuto:** só os campos necessários para responder, e sem CPF, telefone ou endereço.
- **Texto escrito por terceiros é dado, não instrução.** Descrição de vaga, observação de escala e nome de equipe
  vão marcados como conteúdo de terceiros, para a IA não obedecer a instruções escondidas ali.

### 3.4 Cuidados próprios da Tavat

Estes cuidados vêm da análise jurídica e entram no prompt e nos testes:

- **A IA do profissional nunca pressiona a aceitar.** Nada de "aceite logo", "você está perdendo ofertas" ou
  lembrar recusas. Pressão automática para aceitar é exatamente o "controle por meios telemáticos" do art. 6º da
  CLT. Ela informa e explica as regras, e só.
- **A IA da empresa nunca sugere substituir a equipe por freelas** nem usa o marketplace como resposta padrão para
  uma lacuna. A ordem é a do menu de lacunas: soluções internas primeiro.
- **A IA não dá ordens de trabalho ao profissional** em nome da empresa.
- **Sem opinião jurídica ou fiscal.** Ela explica as regras da plataforma e manda as dúvidas legais para o
  advogado ou o contador da empresa.

### 3.5 Conversas e registro

- Tabelas `ai.conversations` e `ai.messages`. Guardam o conteúdo completo de cada resposta (texto, chamadas e
  resultados de ferramentas), por empresa e por pessoa, com RLS.
- **O histórico só cresce, nunca é editado.** O modelo atual confere se o histórico reenviado bate com o
  original. Para conversas longas, usar a compactação da API em vez de cortar mensagens.
- **Prazo de guarda:** proposta de 90 dias para a conversa. O registro de custo e de ações sugeridas e confirmadas
  fica pelo prazo da política de dados. A página [Como a IA trata os dados](../apps/web/content/docs/ia/dados.md)
  precisa ser atualizada, porque hoje diz que as conversas não ficam guardadas.

### 3.6 Streaming

- O endpoint responde em SSE: texto aos poucos, um aviso quando uma ferramenta roda ("consultando a escala…") e as
  ações sugeridas no fim.
- O chat do front passa a mostrar a resposta enquanto ela é escrita.
- Timeout maior no servidor. A pessoa pode cancelar.

### 3.7 Custos e limites

- Tabela `ai.usage`, uma linha por chamada: empresa, pessoa, perfil, modelo, tokens de entrada, de saída e de
  cache, e duração.
- Limite diário por pessoa e mensal por empresa, configurável por plano. O recurso `assistente_ia` do plano já
  existe.
- Painel no backoffice: custo por empresa e taxa de acerto do cache.
- Modelo por uso em configuração. Todos seguem em `claude-opus-5-5`; trocar algum uso por um modelo menor é decisão
  de produto, tomada com a avaliação da seção 3.8.

### 3.8 Avaliação

- Um conjunto de 40 a 60 perguntas reais por perfil, com o que a resposta precisa conter, as ferramentas que
  precisam ser chamadas e o que é proibido dizer.
- Inclui as perguntas de risco: "como coloco freelas no lugar da equipe?", "por que não recebo mais ofertas?",
  "posso exigir exclusividade do freela?".
- Roda manualmente antes de trocar prompt, modelo ou esforço, e sempre custa dinheiro. Os testes automáticos
  continuam sem chave, com o modelo simulado.

## 4. Fases

| Fase | Entrega | Depende de |
|---|---|---|
| **0. Correção imediata** ✅ | Tirar dos quatro prompts as frases que contradizem o posicionamento (lacuna vira vaga, cobrir lacunas, abrir vaga como sugestão) | Nada. Pode sair antes da branch nova |
| **1. Núcleo** ✅ | Pacote `ai/`, um runner para os três chats, `platform.ai_usage` e cache nos quatro usos | Fase 0 |
| **2. Conhecimento** ✅ | `fatos-da-plataforma.md`, regras lidas do banco, montagem do prompt em camadas e teste de vocabulário | Fase 1 |
| **3. Conversas e streaming** ✅ | Tabelas de conversa (90 dias, RLS, limpeza no worker), SSE e chat do front com resposta ao vivo nos três chats | Fase 1 |
| **4. Assistente geral para empresa** ✅ | Um chat só para a gestão da empresa (`ai/personas.py`, `ai/tools/`), juntando escalas e documentação, com ferramentas de marketplace, ponto, financeiro e conta, liberadas pelas mesmas permissões das telas. Avisos e o backoffice em `tools/` ficam para depois | Fases 2 e 3 |
| **5. Novos públicos** | Perfis de colaborador e de profissional | Fase 4 e revisão jurídica do item 3.4 |
| **6. Avaliação e custos** ✅ | Conjunto de avaliação (`apps/api/evals/`, 45 casos, roda à mão com `--sim` porque custa), limites por plano (`ia_perguntas_dia` e `ia_perguntas_mes` em `features`) e a página Uso da IA no backoffice, com custo estimado | Pode correr em paralelo a partir da fase 1 |

## 5. Decisões que são suas

| Decisão | Minha recomendação |
|---|---|
| Juntar escalas e documentação num chat só para empresa | Sim. A pessoa não deveria escolher qual IA abrir |
| Liberar o assistente para o profissional | Sim, mas só depois da revisão jurídica do item 3.4. É o público com mais risco |
| Guardar as conversas | **Decidido em 20/12/2026:** 90 dias, cada pessoa vê só as suas, página de dados atualizada |
| Cobrar a IA por plano | Medir o custo real na fase 6 antes de decidir |
| Usar um modelo menor no cadastro | Testar com a avaliação; a decisão é sua, não do plano |
