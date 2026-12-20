---
title: Turnos e regras da equipe
description: Turno padrão, cobertura mínima por dia, domingos de folga e o que o motor garante.
order: 4
audience: RH, administradores e gerentes
plan: Todos os planos
status: parcial
updated: 2026-12-19
owner: time de Escalas
---

Cada equipe tem as próprias regras. Elas valem para toda escala gerada a partir delas, inclusive as do assistente.

## Turnos

Turnos são da empresa inteira e podem ser usados por qualquer equipe.

| Campo | Regra |
|---|---|
| Nome | 2 a 60 caracteres, único na empresa |
| Início e fim | O fim precisa ser depois do início |
| Intervalo | 0 a 240 minutos (padrão 60) |

:::planejado
Turnos que passam da meia-noite ainda não são aceitos. Também não há edição nem exclusão de turnos.
:::

## Regras da equipe

| Regra | Padrão | Faixa | Na tela? |
|---|---|---|---|
| Turno padrão | o primeiro turno criado | | sim |
| Domingo de folga a cada N semanas | 3 | 1 a 7 | sim |
| Mínimo de pessoas por dia da semana | 0 | 0 a 1000 | sim |
| Área e diária das vagas do marketplace | vazio | diária ≥ 0 | sim |
| Dias de trabalho por semana | 5 | 1 a 6 | só pela API |
| Máximo de dias seguidos | 6 | 1 a 7 | só pela API |

## O que o motor garante

Toda escala gerada respeita, sem exceção:

1. **Ausências viram folga.** Ninguém é escalado de férias ou afastado.
2. **Dias por semana.** Em semanas completas (segunda a domingo), cada pessoa trabalha exatamente os dias da regra
   (5 no 5x2), descontadas as ausências.
3. **Dias seguidos.** Nunca mais que o máximo da equipe (6 por padrão), contando o fim da escala anterior.
4. **Domingos.** Pelo menos um domingo de folga a cada N domingos, também olhando o histórico publicado.

Depois disso, o motor busca, nesta ordem: cumprir a cobertura mínima, mudar pouco em relação à versão publicada,
dividir com justiça as folgas de fim de semana e juntar as duas folgas da semana.

:::atencao Quando não há solução
Se as regras e as ausências tornarem a escala impossível (por exemplo, mínimo de 8 pessoas numa equipe de 8 com
duas de férias), a geração mostra: "Não há escala possível com estas regras". Revise o mínimo por dia ou as ausências.
:::

:::planejado Descanso de 11 horas
O descanso mínimo de 11 horas entre jornadas é conferido no [Planejamento 5x2](/docs/rh/planejamento-5x2), mas ainda
não na escala da equipe, que usa um turno por dia.
:::

:::api escalas PUT /tenants/{tenant_id}/teams/{team_id}/settings
Grava todas as regras da equipe, inclusive `work_days_per_week` e `max_consecutive_days`.
:::
