---
title: Erros e limites
description: Os códigos de resposta da API, o formato do erro e o que fazer em cada caso.
order: 4
audience: Desenvolvedores e integradores
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Plataforma
---

## Formato

Todo erro vem com `detail`, em português, pronto para mostrar ao usuário:

```json
{ "detail": "Somente rascunhos podem ser editados. Crie uma nova versão." }
```

Erros de validação de campos (422) trazem `detail` como lista, um item por campo.

## Códigos

| Código | Quando | O que fazer |
|---|---|---|
| 400 | Pedido inconsistente | Leia o `detail` |
| 401 | Sem token, token inválido ou expirado | Renove com `/auth/refresh` ou faça login |
| 402 | Plano vencido, recurso fora do plano ou limite de pessoas | Fale com a Tavat |
| 403 | Sem permissão (papel ou equipe errada) | Use um usuário com o papel certo |
| 404 | Não existe ou não é visível para você | Confira o `tenant_id` e o id |
| 409 | Conflito de estado (ex.: publicar com erros, editar versão publicada) | Resolva e tente de novo |
| 413 | Arquivo maior que 10 MB | Divida o arquivo |
| 422 | Campos inválidos ou escala impossível com as regras | Corrija os dados ou as regras |
| 429 | Muitas tentativas | Aguarde e tente de novo |
| 502 / 503 | IA ou serviço indisponível | Tente de novo; a IA pode estar desligada |

:::nota 404 em vez de 403
Por causa do isolamento no banco, um registro de outra empresa simplesmente não existe para você: a resposta é 404.
:::

## Limites

| Rota | Limite |
|---|---|
| Cadastro pelo site | 6 por hora por endereço |
| Conversa do cadastro | 40 a cada 10 minutos por endereço |
| IA da documentação | 40 perguntas por dia por pessoa |
| Avaliação de páginas | 30 por hora por endereço |
| Importação | 10 MB e 60.000 linhas |
