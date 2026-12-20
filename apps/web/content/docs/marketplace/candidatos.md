---
title: Escolher candidatos e acompanhar o trabalho
description: Candidaturas, aceite, chegada, conclusão e avaliações, do lado da empresa.
order: 2
audience: Administradores, RH e gerentes
plan: Marketplace ativado (sem mensalidade)
status: parcial
updated: 2026-12-20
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
| Confirmado | você aceitou a candidatura, ou o profissional aceitou na hora |
| Em trabalho | o profissional registrou a chegada, ou você tocou em **Confirmar chegada** |
| Concluído | você tocou em **Concluir** (o tempo no local fica registrado) |
| Não compareceu | 60 min depois do início sem chegada: o sistema marca sozinho, ou você toca em **Não veio** |
| Cancelado | você ou o profissional cancelou, ou você dispensou a pessoa depois da chegada |

## Chegada

A vaga mostra um **código de chegada** de 4 dígitos. O profissional registra a chegada a até 200 m da unidade pela
localização, ou digitando o código que você mostra. A chegada abre 15 min antes do início; depois de 15 min do
início fica marcada como atraso, só como registro.

## Cancelar e dispensar

| Situação | Custo para a empresa |
|---|---|
| Cancelar mais de 24 h antes | Nenhum |
| Cancelar menos de 24 h antes | 50% da diária ao profissional |
| Dispensar depois da chegada | 100% da diária |

A tela avisa o custo antes de confirmar. Ao cancelar, a vaga aciona um profissional de reserva, se houver, ou volta
a ser oferecida.

## Profissionais de reserva

Ao abrir a vaga, informe quantos **profissionais de reserva** quer. Cada reserva custa um percentual da diária
(20% por padrão, combinado com a Tavat), pago mesmo sem acionamento. A reserva é acionada sozinha quando alguém
cancela ou falta; use **Acionar reserva** quando alguém avisar por fora que não vem. A pessoa tem 30 min para
responder; se não puder, a próxima reserva é acionada.

## Avaliações

Depois de concluído, você dá uma nota de 1 a 5 ao profissional, e ele avalia a sua empresa. A reputação do
profissional é a média das notas das empresas e o número de trabalhos concluídos.

:::planejado
- Contestação e hora extra combinada pelos dois lados.
- Cobrança das multas e das reservas pela Tavat (hoje o valor fica registrado no trabalho).
:::

:::api marketplace POST /tenants/{tenant_id}/applications/{application_id}
Aceita ou recusa uma candidatura.
:::

:::api marketplace POST /tenants/{tenant_id}/engagements/{engagement_id}
Ações da empresa no trabalho: `check_in`, `complete`, `no_show`, `cancel`, `dismiss` e `review`. A resposta traz `company_owes`.
:::

:::api marketplace POST /tenants/{tenant_id}/opportunities/{opportunity_id}/reserves/activate
Aciona o próximo profissional de reserva da vaga.
:::
