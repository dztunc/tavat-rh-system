---
title: Assistente de escalas
description: Peça rascunhos alternativos, entenda lacunas e conflitos e receba sugestões concretas.
order: 1
audience: Administradores, RH e gerentes
plan: Demonstração, POC, Profissional e Rede
status: disponivel
updated: 2026-12-19
owner: time de Escalas
---

O assistente fica na lateral do Painel do RH. Ele conversa em português e usa o **mesmo motor de escalas** do botão
Gerar, com as mesmas permissões que você tem.

## O que ele faz

| Ferramenta | O que faz |
|---|---|
| Listar equipes | Vê as equipes que você pode gerenciar |
| Visão da equipe | Regras, mínimos por dia, ausências e versões |
| Sugerir escala | Gera um **rascunho** (origem "assistente") para um mês |
| Lacunas | Mostra déficits por dia e conflitos de uma versão |

Exemplos de pedidos:

- "Gere uma escala de janeiro para os Caixas e me diga quais sábados ficam descobertos."
- "Por que a versão 3 tem conflito?"
- "Compare a v2 com a publicada: quem perdeu domingo de folga?"

O assistente responde com resumo de déficits, domingos de folga e conflitos, e mostra o botão **Abrir rascunho vN**.

## O que ele não faz

- Não publica escalas.
- Não abre vagas no marketplace.
- Não altera cadastros, regras ou ausências.

Se você pedir, ele explica como fazer na tela.

## Limites

- Conversas de até 30 mensagens (a tela envia as 20 mais recentes).
- Precisa do recurso **assistente de IA** no plano: o Essencial não inclui.
- Com o plano vencido, responde "O período do plano terminou".

:::api assistant POST /tenants/{tenant_id}/assistant
Envia a conversa e recebe a resposta e as ações (rascunhos criados).
:::
