---
title: IA da documentação
description: Como a IA desta documentação responde, o que ela sabe e como os pedidos chegam à equipe Tavat.
order: 2
audience: Qualquer pessoa logada
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Produto
---

Na lateral de cada página e na busca (**Ctrl K**) há uma IA que responde com base **nesta documentação** e na
**referência real da API**.

## O que ela faz

- Responde citando as páginas que usou (os links aparecem como "fontes").
- Diz com clareza quando algo **ainda não é possível** ou **não existe**.
- Explica endpoints da API e monta exemplos em curl, JavaScript ou Python, conferindo métodos e campos no OpenAPI.
- Leva em conta o seu papel (RH, gerente, colaborador, profissional) e o plano da sua empresa.

## Registrar um pedido

Quando a resposta é "ainda não é possível", aparece **Registrar como sugestão**. Ao tocar:

1. O pedido vai para o **backoffice da Tavat**, como sugestão de produto.
2. Uma tarefa é criada no quadro de produto da Tavat.
3. A equipe classifica: novo, planejado, feito ou recusado.

O pedido leva o título, a descrição, a sua pergunta, a página e o seu papel. **Não leva** o seu nome, CPF ou contato.

## Limites

| Limite | Valor |
|---|---|
| Quem pode perguntar | só quem está logado |
| Perguntas por pessoa | 40 por dia |
| Pedidos registrados | 20 por dia |
| Assunto | só a Tavat |

A IA **não acessa dados** da sua empresa, escalas ou colaboradores e não executa nada no sistema.

:::dica Sem login
A leitura e a busca são abertas para todos. Para perguntar à IA, entre com seu CPF e senha.
:::

## Para outras IAs

A documentação inteira está em texto puro em [/docs/llms.txt](/docs/llms.txt) e
[/docs/llms-full.txt](/docs/llms-full.txt). Cada página também tem a versão `.md` (acrescente `.md` ao endereço).
