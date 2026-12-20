---
title: Como a IA trata os dados
description: O que cada assistente envia ao modelo, o que nunca envia e quem pode ver o quê.
order: 3
audience: Todos
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Segurança
---

## Princípios

- **Mesmas permissões que você.** As ferramentas da IA rodam com a sua identidade e passam pelo isolamento do banco
  (RLS). A IA nunca vê mais do que você veria na tela.
- **Só o necessário.** Cada assistente recebe só os dados da tarefa.
- **Humano no controle.** A IA cria rascunhos e sugestões; ações definitivas são suas.

## O que vai para o modelo

| Assistente | Envia | Não envia |
|---|---|---|
| Cadastro do site | as últimas 8 mensagens, até 300 caracteres cada | nada do banco |
| Escalas | nomes e dias da equipe consultada, regras, ausências da equipe | CPF, contatos, outras equipes |
| Documentação | sua pergunta, a documentação e o seu papel | nome, CPF, dados da empresa |
| Backoffice | números agregados das empresas | dados pessoais dos colaboradores |

## Fornecedor

Os modelos são do Claude (Anthropic), chamados pela API da Tavat. As conversas não ficam guardadas na Tavat, exceto
os pedidos que você registra de propósito.

Veja também [Segurança e LGPD](/docs/seguranca).
