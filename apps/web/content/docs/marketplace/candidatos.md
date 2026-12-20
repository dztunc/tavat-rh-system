---
title: Escolher candidatos e acompanhar o trabalho
description: Candidaturas, aceite, chegada, conclusão e avaliações, do lado da empresa.
order: 2
audience: Administradores, RH e gerentes
plan: Marketplace ativado (sem mensalidade)
status: parcial
updated: 2026-12-19
owner: time de Marketplace
---

## Candidaturas

Na vaga você vê quem se candidatou, com primeiro nome, nota média, trabalhos concluídos e a mensagem. Também vê
**candidatos compatíveis** que ainda não se candidataram.

| Status da candidatura | Significado |
|---|---|
| Candidatou-se | aguardando a sua decisão |
| Aceita | virou trabalho confirmado |
| Recusada | você recusou |
| Retirada | o profissional desistiu |

Ao aceitar, nasce o **trabalho** com a diária da vaga, e você passa a ver nome completo e telefone. Quando o número
de aceitos chega ao número de pessoas da vaga, ela fica **preenchida**.

## O trabalho

| Status | Como chega lá |
|---|---|
| Confirmado | você aceitou a candidatura |
| Chegou | o profissional tocou em **Cheguei** |
| Concluído | você tocou em **Concluir** |
| Não compareceu | você tocou em **Não veio** (a partir de confirmado) |
| Cancelado | cancelamento pela API; reabre a vaga se ela estava preenchida |

## Avaliações

Depois de concluído, você dá uma nota de 1 a 5 ao profissional, e ele avalia a sua empresa. A reputação do
profissional é a média das notas das empresas e o número de trabalhos concluídos.

:::planejado
- Check-in por localização ou código: hoje o **Cheguei** é um toque no app, sem conferência de local.
- Horas reais trabalhadas, contestação e regras de cancelamento com multa.
- Botão de cancelar o trabalho na tela (hoje só pela API).
:::

:::api marketplace POST /tenants/{tenant_id}/applications/{application_id}
Aceita ou recusa uma candidatura.
:::

:::api marketplace POST /tenants/{tenant_id}/engagements/{engagement_id}
Ações da empresa no trabalho: `complete`, `no_show`, `cancel` e `review`.
:::
