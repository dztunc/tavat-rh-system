---
title: Abrir vagas e cobrir lacunas
description: Crie uma vaga à mão ou deixe a Tavat abrir uma vaga por dia com déficit na escala.
order: 1
audience: Administradores, RH e gerentes
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Marketplace
---

## Vaga manual

| Campo | Regra |
|---|---|
| Título | 3 a 120 caracteres |
| Descrição | até 2.000 caracteres |
| Área | uma das 12 áreas (ex.: Vendas e varejo, Atendimento e recepção) |
| Data | hoje ou depois |
| Início e fim | horário do dia |
| Pessoas | 1 a 200 |
| Diária | maior que zero |
| Local | unidade ou cidade (obrigatório) |
| Equipe | opcional |

## Vagas a partir das lacunas

Na escala, **Abrir vagas para as lacunas** cria **uma vaga por dia futuro com déficit**:

- título "Cobertura · {equipe}";
- número de pessoas igual ao que falta;
- horário do turno padrão (ou 09:00 às 18:00);
- área e diária das [regras da equipe](/docs/rh/regras) (ou informadas na hora).

Sem área e diária, a Tavat pede: "Defina a área e o valor da diária (nas regras da equipe ou aqui)".

O [Planejamento 5x2](/docs/rh/planejamento-5x2) também abre vagas ao aplicar um cenário.

## Quem vê a sua vaga

Profissionais **ativos**, da **mesma área**, cuja cidade está dentro do raio que escolheram, e que não trabalham na
sua empresa. A lista de **candidatos compatíveis** que você vê também confere a disponibilidade de horário que o
profissional informou.

## Áreas

Eventos e produção · Atendimento e recepção · Vendas e varejo · Bares e restaurantes · Cozinha e alimentação ·
Beleza e estética · Comunicação e audiovisual · Logística e montagem · Limpeza e conservação · Segurança e portaria ·
Lazer e recreação · Som, iluminação e técnica.

## Cidades atendidas

Goiânia, Aparecida de Goiânia, Anápolis, Brasília, Belo Horizonte, São Paulo, Campinas, Ribeirão Preto,
Rio de Janeiro, Curitiba e Recife.

:::api marketplace POST /tenants/{tenant_id}/versions/{version_id}/opportunities
Publica vagas para cobrir os déficits de uma versão da escala.
:::

:::api marketplace POST /tenants/{tenant_id}/opportunities
Cria uma vaga manual.
:::
