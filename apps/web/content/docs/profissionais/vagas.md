---
title: Encontrar vagas e se candidatar
description: Quais vagas aparecem para você, em que ordem, e como se candidatar.
order: 1
audience: Profissionais
plan: Gratuito para profissionais
status: parcial
updated: 2026-12-19
owner: time de Marketplace
---

## Quais vagas você vê

Em **Renda extra → Vagas** aparecem até 100 vagas que:

- estão abertas, de hoje em diante;
- são de uma das suas áreas;
- ficam dentro do seu raio;
- não são da empresa em que você já trabalha com carteira.

A ordem é pela data da vaga e depois pela distância.

## Candidatar-se

## Aceite imediato

Vagas com o selo **ACEITE NA HORA** (ou **PARA VOCÊ**) são de quem aceitar primeiro. Toque em **Aceitar**: o
trabalho vai direto para Trabalhos, com o endereço completo.

- **PARA VOCÊ**: você está entre os 10 profissionais mais bem avaliados para a vaga. Por 2 minutos só vocês veem.
  O aviso chega no celular.
- Depois de 2 minutos, todos os compatíveis recebem a vaga. Depois de 10 minutos, ela fica aberta no feed.
- **Não posso**: a vaga some do seu feed e você não recebe mais aviso dela.
- **Desfazer**: até 5 minutos depois de aceitar, sem penalidade. Depois disso, vale a regra de cancelamento.
- Você não consegue aceitar dois trabalhos no mesmo horário.
- Com a mesma empresa há limites: 2 trabalhos por semana, 6 em 30 dias, 18 em 90 dias, 3 semanas seguidas e 3 vezes
  seguidas no mesmo dia e horário. Isso mantém o trabalho eventual; as vagas dela voltam quando a janela passa.

## Diária mínima

Em **Perfil**, informe a sua diária mínima e marque **Não me mostrar vagas abaixo da minha diária mínima**. Vagas
abaixo dela não aparecem e não chegam como aviso.

Recusar, ignorar ou desfazer em até 5 minutos nunca muda a sua posição nas próximas vagas. Veja as
[regras do marketplace](/docs/marketplace/regras).

## Vagas por candidatura

Toque na vaga, escreva uma mensagem opcional (até 500 caracteres) e envie. A empresa decide. Possíveis respostas:

| Mensagem | Motivo |
|---|---|
| Você já se candidatou a esta vaga | candidatura repetida |
| Você tem vínculo de emprego com esta empresa… | não é permitido fazer diária onde você é colaborador |
| Vaga não está aberta | a vaga foi preenchida ou cancelada |

:::planejado
- Ordem por "melhores vagas" (valor, distância, reputação da empresa).
- Botão para retirar a candidatura (hoje só pela API).
Veja [O que vem por aí](/docs/marketplace/proximas-regras).
:::

:::api marketplace GET /me/opportunities
As vagas do seu feed.
:::
