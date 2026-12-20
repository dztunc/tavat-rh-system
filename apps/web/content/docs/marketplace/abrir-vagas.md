---
title: Abrir vagas e cobrir lacunas
description: Crie uma vaga à mão ou deixe a Tavat abrir uma vaga por dia com déficit na escala.
order: 1
audience: Administradores, RH e gerentes
plan: Marketplace ativado (sem mensalidade)
status: disponivel
updated: 2026-12-20
owner: time de Marketplace
---

## Vaga manual

| Campo | Regra |
|---|---|
| Título | 3 a 120 caracteres |
| O que precisa ser feito | opcional, descreve o serviço |
| Orientações do local | opcional, até 1.000 caracteres: onde se apresentar, regras de segurança, uniforme por exigência sanitária |
| Área | uma das 12 áreas (ex.: Vendas e varejo, Atendimento e recepção) |
| Data | hoje ou depois |
| Início e fim | horário do dia |
| Pessoas | 1 a 200 |
| Diária | maior que zero |
| Local | unidade ou cidade (obrigatório) |
| Equipe | opcional |

## Vagas a partir das lacunas

Na escala, **Levar lacunas ao marketplace** leva os dados das lacunas para o marketplace sem redigitar e cria
**um rascunho de vaga por dia futuro e por tipo de lacuna** (imprevista, pico ou estrutural). É uma facilitação
opcional: a escala e o marketplace são produtos separados. A lacuna estrutural, que já nasce na escala planejada,
vai ao marketplace por no máximo 3 semanas seguidas no mesmo dia da semana; depois disso ela se resolve dentro da
própria equipe da empresa. Veja [os tipos de lacuna](/docs/rh/gerar-escala#lacunas).

O rascunho **não é publicado** e ninguém é avisado. Em **Vagas**, abra cada um, confira o serviço, o valor da diária,
o horário e as orientações do local, e escolha **Publicar vaga** ou **Descartar**. Só ao publicar os profissionais
recebem a vaga. A Tavat registra quem publicou e quando.

- título com o serviço e o dia, por exemplo "Vendas e varejo · sábado 06/03" (nunca o nome da equipe: a vaga é uma
  demanda pontual, não um posto da equipe);
- número de pessoas igual ao que falta;
- horário do turno padrão (ou 09:00 às 18:00);
- área e diária sugeridas pelas [regras da equipe](/docs/rh/regras) (ou informadas na hora); o valor final é o
  que você decide no rascunho.

Sem área e diária, a Tavat pede: "Defina a área e o valor da diária (nas regras da equipe ou aqui)".

O [Planejamento 5x2](/docs/rh/planejamento-5x2) também cria rascunhos ao aplicar um cenário.

A vaga descreve o serviço e o local. Ela não leva metas, pausas impostas nem a quem a pessoa se reporta: o profissional
é autônomo. Veja as [regras do marketplace](/docs/marketplace/regras), inclusive o limite de trabalhos do mesmo
profissional com a sua empresa.

## Como preencher

Ao abrir a vaga, escolha:

| Modo | Como funciona | Quando usar |
|---|---|---|
| **Aceite imediato** (padrão) | A vaga vai primeiro aos 10 profissionais mais bem avaliados, com 2 minutos de exclusividade. Aos 2 minutos, vai a todos os compatíveis. Aos 10 minutos, fica aberta no feed. Quem aceitar primeiro leva. | Quase sempre. Costuma preencher em minutos. |
| **Escolher entre candidatos** | Os profissionais se candidatam e você escolhe. | Vagas em que você quer conhecer a pessoa antes. |

Você recebe um aviso quando alguém aceita. O profissional pode desistir nos primeiros 5 minutos: aí a vaga volta a
ficar aberta sozinha, e você também recebe o aviso. Vagas criadas a partir das lacunas da escala usam o aceite imediato.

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
