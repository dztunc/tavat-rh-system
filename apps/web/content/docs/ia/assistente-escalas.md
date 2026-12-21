---
title: Assistente da empresa
description: Escalas, ponto, marketplace, faturas, conta e documentação num chat só, com as suas permissões.
order: 1
audience: Administradores, RH, gerentes, financeiro e compras
plan: Demonstração, POC, Profissional e Rede
status: disponivel
updated: 2026-12-21
owner: time de Escalas
---

O assistente fica na lateral do Painel do RH. Ele conversa em português, consulta os dados com **as mesmas
permissões que você tem** e responde também sobre como a Tavat funciona, com links para esta documentação.

## O que ele consulta

| Área | O que faz | Quem vê |
|---|---|---|
| Escalas | Lista as equipes que você gerencia, resume o mês, gera um **rascunho** e mostra lacunas e conflitos | Administrador, RH e gerente |
| Ponto | Resumo das marcações da equipe (horas, atrasos, faltas) e o que espera a sua decisão | Administrador, RH e gerente |
| Marketplace | Se a empresa pode publicar e, se não pode, por quê; trabalhos publicados, candidaturas e presença | Administrador, RH, gerente e compras |
| Faturas | Assinatura, próximos vencimentos e faturas em aberto, com o link de pagamento | Administrador e financeiro |
| Conta | Plano, recursos liberados, limite de pessoas e verificação da empresa | Todos acima |
| Documentação | Como fazer cada coisa na Tavat, com o link da página | Todos acima |

Exemplos de pedidos:

- "Gere uma escala de janeiro para os Caixas e me diga quais sábados ficam descobertos."
- "Como foi o ponto da equipe nesta semana? Alguém está faltando?"
- "Por que não consigo publicar trabalhos no marketplace?"
- "Tem fatura vencida?"

Ao gerar um rascunho, ele mostra o botão **Abrir rascunho vN**.

## O que ele não faz

- Não publica escalas nem trabalhos no marketplace.
- Não aprova nem recusa marcações de ponto.
- Não paga faturas, não troca de plano e não altera cadastros, regras ou ausências.
- Não mostra CPF, telefone, e-mail ou endereço, nem lista profissionais do marketplace por nome.

Se você pedir, ele explica como fazer na tela.

## Conversas

- A resposta aparece enquanto é escrita, com um aviso do que está sendo consultado.
- As conversas ficam guardadas por 90 dias e só você as vê. Você retoma uma conversa em **Conversas anteriores** e
  apaga com **Apagar conversa**. Veja [Como a IA trata os dados](/docs/ia/dados).

## Limites

- Precisa do recurso **assistente de IA** no plano: o Essencial não inclui.
- Há um limite de perguntas por pessoa por dia e por empresa por mês, que depende do plano. Ao chegar nele, o
  assistente avisa; respostas que falharam não contam.
- Com o plano vencido, responde "O período do plano terminou".

## Chave própria do Claude

O admin da empresa pode colocar a chave da empresa na Anthropic em **IA**, no menu da empresa. Com ela:

- o assistente da empresa usa a conta da empresa na Anthropic, e o custo das perguntas é cobrado nessa conta;
- os limites de perguntas do plano deixam de valer (o plano ainda precisa incluir o assistente).

A chave é testada na Anthropic antes de ser guardada e fica cifrada. Depois de salva, a tela mostra só os 4
últimos caracteres: para trocar, cole uma nova. Ao remover a chave, o assistente volta a usar a da Tavat, com os
limites do plano.

:::api assistant PUT /tenants/{tenant_id}/ai/key
Coloca ou troca a chave do Claude da empresa (só o admin). `GET` mostra o final da chave e qual está em uso;
`DELETE` remove.
:::

:::api assistant POST /tenants/{tenant_id}/assistant
Envia a pergunta e o id da conversa e recebe a resposta e as ações (rascunhos criados). Com
`Accept: text/event-stream`, a resposta chega em streaming.
:::
