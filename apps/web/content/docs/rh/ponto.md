---
title: Ponto dos colaboradores
description: Ligar o ponto, acompanhar o realizado contra a escala, aprovar pendências e exportar o mês.
order: 9
audience: RH, administradores e gerentes
plan: Todos os planos (piloto, sem custo extra por enquanto)
status: disponivel
updated: 2026-12-20
owner: time de Escalas
---

O ponto compara o que cada colaborador marcou no app com a escala publicada. Ele aparece no menu em
**Equipe › Ponto**.

:::atencao Não é ponto oficial
É um controle de presença. A Tavat não é um REP-P (Portaria MTP 671/2021): a empresa continua com o registro de
ponto oficial dela.
:::

## Ligar

O administrador ou o RH toca em **Ligar o ponto** e define:

| Ajuste | Padrão | O que faz |
|---|---|---|
| Raio da unidade | 200 m | Dentro dele, a marcação vale na hora. Fora, fica para o gerente aprovar |
| Tolerância por marcação | 5 min | Até esse tempo não conta como atraso, saída antecipada nem tempo a mais (CLT, art. 58, § 1º) |

Unidades sem endereço no mapa aceitam a marcação sem conferir a distância. Para conferir, cadastre a localização
da unidade em **Estrutura**.

## Acompanhar

Escolha **Hoje**, **Ontem** ou **Últimos 7 dias** e, se quiser, uma equipe. Cada pessoa aparece com a escala, a
entrada, a saída, o tempo realizado e a situação:

| Situação | Quando |
|---|---|
| No horário | Marcou dentro da tolerância |
| Atraso | Entrada depois do início da escala, além da tolerância |
| Saída antecipada | Saída antes do fim da escala, além da tolerância |
| Tempo a mais | Realizado maior que o previsto, além da tolerância |
| Sem marcação ainda | Hoje, passou do início e não marcou |
| Sem saída | Marcou a entrada e não a saída |
| Falta sem marcação | Dia de trabalho passado sem nenhuma marcação |
| Marcou fora da escala | Marcou em dia de folga ou sem escala |

Gerentes veem só as equipes deles. **Dias** mostra cada dia com as marcações; **Espelho** mostra o mês e se a
pessoa já assinou.

## Aprovar

Em **Para aprovar** ficam as marcações fora do raio ou sem localização e os pedidos de correção. Aprovado, o
ajuste entra ao lado da marcação original, que nunca é apagada. Ninguém aprova o próprio ponto.

## Falta sem marcação

O relatório sugere a falta; o RH confirma em **Dias › Registrar ausência**. A ausência entra em
[Ausências](/docs/rh/ausencias).

## Exportar para a folha

O administrador ou o RH escolhe o mês e toca em **Exportar para a folha**. O arquivo CSV (separado por `;`, abre
no Excel) traz uma linha por pessoa e dia, com escala, entrada, saída, intervalo, tempo realizado, atraso, saída
antecipada, tempo a mais, situação e a data da assinatura do espelho. Cada exportação fica na auditoria.

:::planejado
- Selfie opcional na marcação, ligada pela empresa.
- Preço do ponto (decisão DEC-PONTO-A na Central do projeto).
:::
