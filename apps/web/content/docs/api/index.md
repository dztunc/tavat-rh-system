---
title: Visão geral da API
description: REST + JSON, o mesmo login do app e as mesmas regras de acesso. Referência completa no Scalar.
order: 0
audience: Desenvolvedores e integradores
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Plataforma
---

Tudo o que o app faz passa pela mesma API. Se você consegue fazer na tela, consegue fazer pela API, com as
mesmas permissões.

| | |
|---|---|
| Endereço | `https://app.tavat.com.br/api` (local: `http://localhost:8090/api`) |
| Formato | JSON (importação de CSV em `multipart/form-data`) |
| Autenticação | `Authorization: Bearer <access_token>` |
| Referência | [Scalar](/api/reference) · [Swagger](/api/docs) · [OpenAPI](/api/openapi.json) |
| Versão | 0.1 (pode mudar sem aviso até a 1.0) |

## Seções

| Seção | O que tem |
|---|---|
| `auth` | Login, renovação de sessão e primeiro acesso |
| `tenants` | Você, a estrutura da empresa, colaboradores, importação e códigos de acesso |
| `escalas` | Turnos, regras, ausências, geração, versões, publicação e a escala do colaborador |
| `planner` | Planejamento 5x2 e situação do plano |
| `marketplace` | Vagas, candidaturas, trabalhos e o perfil do profissional |
| `onboarding` | Cadastro público pelo site |
| `assistant` | Assistente da empresa e conversas guardadas |
| `docs` | IA da documentação, pedidos e avaliação das páginas |

:::cartoes
- [Autenticação](/docs/api/autenticacao) — Login por CPF, tokens e renovação.
- [Escalas pela API](/docs/api/escalas) — Do turno à publicação, com exemplos.
- [Marketplace pela API](/docs/api/marketplace) — Vagas, candidaturas e trabalhos.
- [Erros e limites](/docs/api/erros) — Códigos de resposta e o que fazer.
:::

:::planejado
Ainda não há chaves de API por empresa (a integração usa o login de um usuário), webhooks nem SDKs oficiais.
:::
