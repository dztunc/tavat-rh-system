# Plano · Central de documentação Tavat

Versão 0.1 · rascunho para aprovação

## 1. Objetivo

Um lugar único, bonito e completo para explicar tudo o que a Tavat faz, para cada tipo de pessoa, com uma IA que responde
sobre a documentação e diz com honestidade o que é e o que não é possível.

Públicos:

| Público | O que procura |
|---|---|
| RH e gerentes | Como importar pessoas, montar regras, gerar e publicar escalas, cobrir lacunas no marketplace |
| Colaboradores | Ver a própria escala, trocas, folgas, avisos |
| Profissionais Tavat | Cadastro por CPF, como as vagas chegam, aceite, check-in, pagamento, reputação |
| Quem está avaliando a Tavat | Planos, preços, segurança, LGPD, o que a IA faz |
| Desenvolvedores e integradores | API, autenticação, exemplos, webhooks (futuro) |
| Equipe Tavat | Backoffice, planos de demonstração, suporte |

## 2. Docusaurus ou não?

**Recomendação: não usar Docusaurus. Fazer a documentação dentro do Next.js que já temos.**

| | Docusaurus | Next.js (o nosso app) |
|---|---|---|
| Visual | Tema próprio do Docusaurus; dá para mudar, mas fica com cara de Docusaurus | O mesmo visual do app e da landing, sem retrabalho |
| Chat com IA | Plugin ou componente React colado; precisa falar com a nossa API de qualquer jeito | Componente nosso, ligado direto na API (mesmo login, mesmo backend) |
| Exemplos ao vivo | Possível com MDX, mas isolado do app | Podemos reaproveitar componentes reais (grade da escala, simulador 5x2) |
| Infra | Mais um build e um container | Zero serviço novo; só o domínio `docs.tavat.com.br` apontando para o mesmo web |
| Conteúdo | MDX | MDX também (o conteúdo é portátil se um dia quisermos trocar) |

Base técnica: **MDX no Next.js com o Fumadocs** (biblioteca de documentação feita para Next.js: menu, busca, sumário,
blocos de código). Primeiro passo é confirmar que ele roda no Next 16.5; se não rodar, fazemos o mesmo layout na mão,
que não é grande.

## 3. API: Scalar (já em andamento)

- **Scalar** passa a ser a referência oficial da API, em `/api/reference`. **Feito nesta rodada** (ver seção 9).
- **Swagger** continua em `/api/docs` para quem já usa. O esquema fica em `/api/openapi.json`.
- Na documentação, a seção "API" tem guias escritos (autenticação, primeiros passos, paginação, erros, limites) e cada
  guia linka para o endpoint certo no Scalar.
- Próximos passos da API: descrever cada endpoint e campo (resumo, exemplo de resposta, códigos de erro), porque
  o Scalar mostra exatamente o que estiver no OpenAPI.

## 4. Como a página vai ser

Layout em três colunas (igual ao padrão dos melhores sites de documentação, com o nosso visual):

```
┌─────────────┬────────────────────────────────────┬──────────────────┐
│ Menu        │ Conteúdo                           │ Nesta página     │
│ por público │  título, resumo, passos, imagens,  │ ──────────────── │
│ e por tema  │  exemplos ao vivo, avisos          │ Pergunte à IA    │
│             │                                    │ (chat da página) │
└─────────────┴────────────────────────────────────┴──────────────────┘
```

- **Página inicial:** busca grande no centro ("O que você quer fazer?"), cartões por público, "Começar em 5 minutos",
  novidades recentes e status dos serviços.
- **Busca (Ctrl+K):** resultados das páginas e, no topo, uma resposta curta da IA com links para as fontes.
- **Em cada página:** tempo de leitura, quem pode fazer aquilo (papel), plano necessário, passos numerados com imagem,
  "Isso ajudou?", "Copiar como Markdown" e "Perguntar à IA sobre esta página".
- **Exemplos ao vivo:** simulador de escala 5x2, calculadora de custo do marketplace (diária + 15% + destaque),
  testador de CSV de importação (valida o arquivo antes de subir, sem enviar dados).
- **Celular:** menu vira gaveta, chat vira botão flutuante.
- Claro e escuro.

## 5. O agente da documentação (IA primeiro)

**O que ele faz**

- Responde sobre a documentação, sempre citando as páginas usadas.
- Diz claramente quando algo **não existe ainda** ("Hoje não é possível; está previsto na etapa 2" ou "Não está no plano").
- Explica a API e gera exemplos de chamada (curl, JavaScript, Python) a partir do OpenAPI real.
- Sabe o contexto de quem pergunta: se a pessoa estiver logada, responde para o papel e o plano dela.
- Quando não sabe ou a resposta é "não dá", oferece registrar o pedido. Os pedidos aparecem no backoffice como
  **sugestões de produto**, agrupadas pela IA.

**Como funciona por dentro**

- Claude (`claude-opus-5-5`) pela nossa API (`POST /api/help/assistant`), no mesmo padrão dos outros assistentes.
- A documentação inteira cabe no contexto: vai no início da conversa com cache de prompt, então não precisa de banco
  vetorial. Se um dia crescer demais, trocamos por busca.
- Ferramentas do agente: `buscar_paginas`, `ler_pagina`, `listar_endpoints` e `ver_endpoint` (lidos do OpenAPI),
  `registrar_pedido`.
- Limites: só responde sobre a Tavat; nunca mostra dados de clientes; **só para usuários logados**, com limite de
  mensagens por dia por pessoa.
- Funciona sem chave também: sem a chave configurada, o chat some e a busca comum continua.

**Para outras IAs (também é IA primeiro)**

- `/llms.txt` e `/llms-full.txt` com a documentação em texto puro, para outras IAs lerem.
- Cada página tem a versão `.md` (ex.: `/escalas/gerar.md`).
- Depois: um servidor MCP da documentação e da API, para o cliente perguntar pelo próprio Claude.

## 6. Conteúdo (mapa inicial)

1. **Começar:** o que é a Tavat, primeiros passos por papel, glossário (escala, 5x2, lacuna, vaga, onda…)
2. **RH e gestão:** empresas e unidades, importar CSV, regras de trabalho (CLT, descanso, domingos), gerar escala, versões
   e publicação, planejamento 5x2, férias e ausências, relatórios
3. **Colaboradores:** primeiro acesso por CPF, ver escala, trocas e avisos
4. **Marketplace:** como funciona, as quatro formas de preencher vaga, ranking e destaque, check-in, cancelamentos,
   avaliações, pagamentos (vem de `docs/marketplace-regras.md`)
5. **Profissionais:** cadastro, perfil e currículo, como as vagas chegam, reputação, ganhos
6. **IA na Tavat:** o que cada assistente faz, o que ele não faz, como os dados são tratados
7. **Planos e preços:** planos, demonstração de 48 h, limites
8. **Segurança e LGPD:** isolamento por empresa (RLS), dados pessoais, retenção, auditoria
9. **API:** autenticação, primeiros passos, erros, limites, guias por tema, link para o Scalar
10. **Novidades (changelog)** e **status**

Cada página tem um "dono" no time e a data da última revisão.

## 7. Endereços

- `docs.tavat.com.br` → mesmo container web, roteado pelo `proxy.ts` (igual ao `app.`).
- Local: `http://localhost:8090/docs`.
- API: `/api/reference` (Scalar), `/api/docs` (Swagger).

## 8. Etapas

| Etapa | Entrega |
|---|---|
| 1 | Base: Fumadocs (ou layout próprio), layout de 3 colunas, tema, home, busca, 10 páginas principais |
| 2 | Agente: `/docs/assistant` com ferramentas, chat na lateral e na busca, registro de pedidos no backoffice |
| 3 | Conteúdo completo das seções 1–10, imagens das telas, exemplos ao vivo (simulador, calculadora, testador de CSV) |
| 4 | API rica: descrições e exemplos em todos os endpoints, guias, `llms.txt`, páginas `.md` |
| 5 | Depois: MCP da documentação, versões da API, webhooks |

Antes da etapa 1, faço o **design da página no Claude Design** (home, página de artigo com o chat e a busca com resposta
da IA), igual fizemos com o admin.

## 9. Já feito nesta rodada

- `GET /api/reference`: referência da API no Scalar (layout moderno, exemplos em JavaScript fetch, autenticação Bearer).
- Descrição da API e das seções (tags) em português no OpenAPI, que aparecem no Scalar e no Swagger.

## 10. Decisões (respondidas em 20/12/2026)

1. **Documentação pública**, menos a parte de backoffice (essa só para a equipe Tavat logada).
2. **Domínio `docs.tavat.com.br`** aprovado.
3. **Chat só para quem está logado.** Visitante lê e usa a busca comum; o chat mostra "Entre para perguntar à IA".
4. **Pedidos registrados pela IA vão para o backoffice e também para o ClickUp.** Precisa de: token de API do ClickUp
   (variável de ambiente, nunca no código) e a lista onde as tarefas caem. A criação no ClickUp roda no worker (arq),
   com nova tentativa se falhar; o backoffice guarda o link da tarefa criada.

## 11. Construído (19/12/2026): etapas 1 e 2

- **Sem Docusaurus e sem Fumadocs.** O Fumadocs exigiria Tailwind e o tema dele; o app usa CSS próprio. O layout foi
  feito na mão, seguindo o design aprovado.
- **Conteúdo:** 37 páginas em Markdown (`apps/web/content/docs/<seção>/<página>.md`), escritas a partir do que o
  código faz hoje. Cada página tem selo: Disponível, Parte ainda não existe ou Planejado. Avisos roxos marcam o que
  ainda não existe.
- **Blocos próprios no Markdown:** avisos (`:::nota`, `:::planejado`…), passos numerados, abas de código com link
  para o Scalar, cartão de endpoint, cartões de navegação e exemplos ao vivo.
- **Exemplos ao vivo:** calculadora de custo do marketplace, semana 5x2 com cobertura e testador de CSV com as
  mesmas regras da importação.
- **Busca Ctrl K:** guias e endpoints do OpenAPI. Para quem está logado, também a resposta da IA.
- **Mais recursos:** tema claro e escuro, versão para celular (menu em gaveta, chat flutuante), "Copiar como
  Markdown", avaliação "Esta página ajudou?", `llms.txt`, `llms-full.txt` e `.md` por página.
- **Endereços:** `localhost:8090/docs`, `app.*/docs` (o chat usa a sessão do app) e `docs.*` (reescrito pelo
  `proxy.ts`). O login aceita `?next=` para voltar à página da documentação.
- **API `/api/help`:**
  - `status`
  - `assistant`: só com login, com limite de 40 perguntas por dia; ferramentas `listar_endpoints`, `ver_endpoint` e
    `sugerir_pedido`; a documentação vai no prompt com cache.
  - `requests` e `feedback`
- **Banco:** migração 9 (`platform.product_requests` e `platform.docs_feedback`, acessadas só por funções).
- **Backoffice:** página "Pedidos e documentação" com status dos pedidos, link do ClickUp, nova tentativa e
  avaliação por página.
- **ClickUp:** tarefa criada pelo worker (`clickup_create_task`), com até 5 tentativas. Para ligar, configure
  `CLICKUP_API_TOKEN` e `CLICKUP_LIST_ID`.
