---
title: Empresas, unidades e equipes
description: Como a estrutura da empresa é organizada na Tavat e como ela é criada hoje.
order: 1
audience: RH e administradores
plan: Todos os planos
status: parcial
updated: 2026-12-19
owner: time de Escalas
---

## A hierarquia

```text
Empresa (cliente Tavat)
└── CNPJ (uma ou mais empresas do grupo)
    └── Unidade (loja, filial: nome, cidade, UF)
        └── Departamento (ex.: Vendas)
            └── Equipe (ex.: Caixas)  ← a escala é sempre por equipe
```

A aba **Estrutura** do Painel do RH mostra essa árvore com o número de colaboradores ativos em cada nível.

## Como cada nível é criado hoje

| Nível | Como nasce |
|---|---|
| Empresa, CNPJ e primeira unidade | No cadastro pelo site ou pela equipe Tavat. A unidade recebe o endereço como nome (ou "Matriz"). |
| Unidades, departamentos e equipes | Na [importação por CSV](/docs/rh/importar-csv): as colunas `unidade`, `departamento` e `equipe` criam o que não existe e reaproveitam o que já existe (sem diferenciar maiúsculas). |

:::planejado Editar a estrutura pela tela
Ainda não dá para criar, renomear ou excluir unidades, departamentos e equipes manualmente, nem cadastrar um segundo
CNPJ pelo app. Por enquanto, use o CSV ou peça à equipe Tavat.
:::

## Colaboradores

A aba **Colaboradores** lista as pessoas com busca por nome, CPF ou matrícula e filtro por equipe. Os status são
**ativo**, **afastado** e **desligado**.

:::planejado
Não há edição individual nem desligamento pela tela. Para atualizar dados, reimporte o CSV com o mesmo CPF:
o registro é atualizado e campos vazios não apagam o valor antigo.
:::
