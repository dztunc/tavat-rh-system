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

Toque na vaga, escreva uma mensagem opcional (até 500 caracteres) e envie. A empresa decide. Possíveis respostas:

| Mensagem | Motivo |
|---|---|
| Você já se candidatou a esta vaga | candidatura repetida |
| Você tem vínculo de emprego com esta empresa… | não é permitido fazer diária onde você é colaborador |
| Vaga não está aberta | a vaga foi preenchida ou cancelada |

:::planejado
- Receber vagas na hora, com aviso no celular e aceite imediato (quem aceitar primeiro fica com a vaga).
- Ordem por "melhores vagas" (valor, distância, reputação da empresa).
- Botão para retirar a candidatura (hoje só pela API).
Veja [O que vem por aí](/docs/marketplace/proximas-regras).
:::

:::api marketplace GET /me/opportunities
As vagas do seu feed.
:::
