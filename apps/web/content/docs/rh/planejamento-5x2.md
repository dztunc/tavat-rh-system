---
title: Planejamento 5x2
description: Simule a mudança para o 5x2 numa unidade, compare três cenários, valide a CLT e aplique.
order: 8
audience: RH e administradores
plan: Demonstração, POC, Essencial, Profissional e Rede
status: disponivel
updated: 2026-12-19
owner: time de Escalas
---

O Planejamento 5x2 responde à pergunta que vem antes da escala: **com as pessoas que tenho, consigo funcionar no
5x2? Quantos dias ficam descobertos e quanto custa cobrir?**

## Experimente a lógica

:::live escala-5x2
:::

## Os três cenários

Para cada equipe (função) da unidade, a Tavat calcula:

| Cenário | Como funciona |
|---|---|
| **Simples** | Todos folgam no mesmo dia, além dos dias em que a loja fecha. Fácil de entender, cobre pouco. |
| **Revezamento** | O motor espalha as folgas para cobrir mais dias. Você pode indicar dias preferidos para as lacunas. |
| **Custo de fechar a escala** | Quantos turnos ficam sem cobertura no revezamento e quanto custa fechá-los com a própria equipe: contratar, módulo intermitente ou hora extra. |

## Custo de fechar a escala

Com o salário mensal de cada função, a Tavat compara três formas de cobrir as pendências do mês:

| Forma | Como a Tavat estima |
|---|---|
| **Contratar** | Pessoas na 5x2 para a semana com mais pendências (turnos da semana ÷ 5), com salário mais encargos e benefícios (padrão 70%, você ajusta). |
| **Módulo intermitente** (CLT, art. 452-A) | Horas pendentes × salário-hora (salário ÷ 220), com 13º, férias + 1/3 e DSR proporcionais, mais INSS patronal e FGTS (28%). |
| **Hora extra** | Horas pendentes × salário-hora × 1,5, mais INSS patronal e FGTS. Avisa quando passa de 2 h extras por pessoa por dia e quando vira hora extra toda semana (habitual). |

Os valores são estimativas para comparar as formas, não cálculo de folha: confirme com o contador. Trabalho
pontual no marketplace não entra nessa conta, porque ele serve para o imprevisto, não para fechar o mês planejado.

## O que você informa

| Campo | Padrão |
|---|---|
| Mês | |
| Dias de funcionamento | segunda a sábado |
| Início do turno e horas por dia | 09:00, 8 h (até 12) |
| Intervalo | 60 min |
| Limite semanal | 44 h (até 60) |
| Horas semanais de hoje | 44 (para comparar com o 6x1) |
| Dia de folga no cenário simples | sábado |
| Dias preferidos para lacunas | nenhum |
| Pessoas necessárias por equipe e dia | todas da equipe |
| Salário mensal por equipe | opcional; sem ele, a função fica sem custo |
| Encargos e benefícios na contratação | 70% |

## Validação CLT

Cada cenário passa por 8 checagens:

| Checagem | Regra |
|---|---|
| 5x2 | duas folgas por semana |
| Jornada semanal | até o limite informado |
| Jornada diária | até 8 h |
| Intervalo | 60 min acima de 6 h; 15 min acima de 4 h |
| Interjornada | pelo menos 11 h entre jornadas |
| Dias seguidos | até o máximo da equipe |
| Domingos | só conta se a loja abre aos domingos |
| Ausências e loja fechada | ninguém escalado |

:::nota
A validação é uma ajuda para a decisão, não um parecer jurídico. Convenções coletivas podem ter regras próprias.
:::

## Aplicar

**Aplicar** transforma o cenário em escala real: cria **um rascunho por equipe** (nota "Planejamento
(revezamento)"). Para cada lacuna você escolhe:

- **Remanejamento interno**: alguém de outra equipe com a mesma função, que já trabalha naquele dia, cobre a
  lacuna, desde que a equipe de origem continue acima do mínimo.
- **Marketplace**: cria um rascunho de vaga com o serviço e o dia, por exemplo "Vendas e varejo · sábado 06/03" (precisa de
  área e diária na equipe e data futura). O rascunho só é publicado quando você revisa e publica em **Vagas**. Lacunas que se repetem toda semana pedem alguém na equipe: os
  [limites do marketplace](/docs/marketplace/regras) bloqueiam o mesmo profissional depois de algumas semanas.
- **Deixar em aberto**.

Nada é publicado automaticamente: revise os rascunhos em **Escalas**.

:::planejado
Ainda não é possível desfazer um remanejamento depois de aplicado. Simule de novo se precisar mudar.
:::

:::api planner POST /tenants/{tenant_id}/branches/{branch_id}/plans
Simula. Cada simulação fica salva; a lista traz as últimas 30.
:::
