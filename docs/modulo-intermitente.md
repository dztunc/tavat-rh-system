# Módulo Intermitente: desenho

> Desenho de produto de 20/12/2026 para o ponto 4.15 de [modelo-intermediacao.md](modelo-intermediacao.md). Os
> pontos ⚖️ precisam de validação de um advogado trabalhista e os 🧾 de um contador antes de ir ao ar.

## O que é

Um módulo pago da plataforma de escalas para a empresa **contratar pela CLT, no regime intermitente**
(art. 452-A), as pessoas que chama de vez em quando, e **convocá-las pela Tavat**.

| | Marketplace (freela) | Módulo Intermitente |
|---|---|---|
| Quem emprega | Ninguém: serviço autônomo eventual | **A empresa cliente**, com carteira assinada |
| Papel da Tavat | Intermediadora | Software (como na escala) |
| Recorrência | Limitada (8 por mês, 3 semanas seguidas) | Sem limite: é empregado |
| Recusa | Livre, sem consequência | Livre por lei; silêncio é recusa |
| Pagamento | Diária, pela plataforma | Horas, férias e 13º proporcionais, DSR, FGTS e INSS, na folha da empresa |
| Para quem | Picos e faltas pontuais | Quem a empresa chama sempre: a resposta quando bate o limite de recorrência |

Por que vender:

1. **Plano B regulatório.** Se o STF ou o Congresso endurecerem com as plataformas, a empresa já tem como manter as
   mesmas pessoas com carteira.
2. **Continuação natural do limite de recorrência.** Quando um freela chega no limite com a empresa, a Tavat sugere
   "Contrate como intermitente" e leva o cliente para o módulo.
3. **Receita recorrente**, que não depende do volume de diárias.

## Regras da lei que o produto aplica ⚖️

| Regra (CLT, art. 452-A) | No produto |
|---|---|
| Contrato escrito, com o valor da hora, que não pode ser menor que o salário mínimo por hora nem que o de quem faz a mesma função | Cadastro do contrato com o valor da hora e a validação do mínimo; modelo de contrato gerado em PDF |
| Convocação com pelo menos **3 dias corridos** de antecedência, informando a jornada | Não é possível convocar com menos de 3 dias; a convocação traz a data, o horário e o local |
| **1 dia útil** para responder; o silêncio vale como recusa | Prazo calculado com feriados; vencido o prazo, a convocação vira "recusada (sem resposta)" |
| A recusa não descaracteriza a subordinação | Recusar não tem consequência no app |
| Quem descumprir uma convocação aceita sem justo motivo paga à outra parte **50%** da remuneração devida, em 30 dias | Registro do descumprimento dos dois lados e cálculo da multa. Conferir com o advogado se a regra está em vigor e como aplicar ⚖️ |
| No fim de cada período, o pagamento imediato de remuneração, férias proporcionais com 1/3, 13º proporcional, DSR e adicionais legais, com recibo discriminado | Apuração do período e recibo com cada parcela |
| FGTS e INSS sobre os valores pagos 🧾 | Valores calculados para conferência, exportados para a folha |
| Tempo sem convocação não é tempo à disposição | Fora da convocação, a pessoa não aparece na escala nem recebe avisos de trabalho |

**eSocial** 🧾: admissão com a categoria 111 (intermitente), um evento para cada convocação e a remuneração no
evento de folha. Na primeira versão, a Tavat **gera os dados e exporta** para o sistema de folha da empresa. Enviar
direto ao eSocial fica para depois.

## Como funciona na prática

1. **Contratar.** O RH cadastra a pessoa como colaborador com o vínculo "intermitente", a função, o valor da hora e
   o local. A Tavat gera o contrato para assinatura.
2. **Convocar.** Na escala, **Cobrir lacunas** passa a ter uma ordem:
   1. convocar os intermitentes disponíveis (se faltarem 3 dias ou mais);
   2. abrir vagas no marketplace para o que sobrar, ou para quando faltam menos de 3 dias.
3. **Responder.** O intermitente recebe a convocação (aviso no celular, e-mail ou WhatsApp) e aceita ou recusa no
   app. Cada resposta fica registrada com data e hora, como prova.
4. **Trabalhar.** O intermitente aparece na escala daquele dia e registra presença no **Ponto**, o módulo da fase 2.
5. **Fechar o período.** A Tavat apura as horas do ponto e calcula as verbas. O RH confere e exporta para a folha;
   o colaborador vê o recibo no app.

## Modelo de dados (primeira versão)

- `workforce.employees`: novos campos `contract_type` (`clt` ou `intermitente`) e `hourly_rate`.
- `intermittent.calls`, a convocação:
  - quem, data, horário e local;
  - enviada em, prazo de resposta e respondida em;
  - status: enviada, aceita, recusada, sem resposta, cumprida ou descumprida;
  - quem descumpriu.
- `intermittent.periods`, o fechamento:
  - horas, remuneração, DSR, férias proporcionais com 1/3, 13º proporcional e adicionais;
  - FGTS e INSS para conferência;
  - status (aberto, conferido, exportado).
- Calendário de feriados por município, para o prazo de 1 dia útil (a escala já pode precisar dele).

A trava que já existe (`is_employee_of`) impede o intermitente de pegar diária como freela na mesma empresa. Isso é
o correto: com a empresa onde tem carteira, ele trabalha por convocação.

## Como vender

Proposta para validar com o comercial: um **módulo adicional** ao plano de escalas, com preço **por intermitente
ativo por mês**. Ativo é quem teve ao menos uma convocação no mês. Faixa a testar: R$ 9,90 a R$ 19,90 por pessoa.
A demonstração inclui o módulo, com limite de pessoas como nos outros.

## Fases

| Fase | Entrega | Depende de |
|---|---|---|
| I-1 | Contrato intermitente no cadastro, convocação com prazos, resposta no app, prova do aceite | Escala |
| I-2 | Apuração do período, recibo e exportação para a folha | **Ponto** (fase 2, item 4) |
| I-3 | Multa por descumprimento, sugestão automática quando um freela chega no limite de recorrência, venda como módulo no plano | Planos |
| I-4 | Envio direto ao eSocial | Certificado digital da empresa |

Lugar sugerido no plano: **depois do Ponto**, porque a apuração usa as horas registradas.

## Perguntas para o advogado e o contador

1. ⚖️ A multa de 50% por descumprimento está em vigor? Como registrar e cobrar?
2. ⚖️ Qual o período de apuração recomendado: por convocação ou mensal, quando há várias convocações?
3. ⚖️ O ponto "só controle de presença" serve para pagar intermitente, ou a empresa precisa do ponto oficial
   (REP-P, Portaria 671)?
4. 🧾 Quais layouts de exportação priorizar (folha própria ou sistemas como Domínio e Senior)?
5. 🧾 O valor da hora deve ser comparado com o de quem tem a mesma função na empresa: de onde vem esse dado?

## Fontes

- [CLT, art. 452-A (texto anotado)](https://modeloinicial.com.br/lei/CLT/array-0x55e12e5ad630/art-452a)
- [Aurum: trabalho intermitente](https://www.aurum.com.br/blog/trabalho-intermitente/)
- [Jornal Contábil: eSocial e convocação de intermitente](https://jornalcontabil.com.br/noticia/esocial-convocacao-de-intermitente-saiba-o-que-muda-e-como-informar/)
- [Contábeis: intermitente pode ganhar força com a escala 5x2](https://www.contabeis.com.br/noticias/77970/trabalho-intermitente-pode-ganhar-forca-com-a-escala-5x2/)
