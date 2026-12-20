# Seguro de acidentes por trabalho: qual solução e qual taxa embutir

> Pesquisa de 20/12/2026 para o ponto 4.11 de [modelo-intermediacao.md](modelo-intermediacao.md). Os preços são
> **referências públicas e estimativas**. O número final sai de uma cotação com a seguradora e um corretor.

## Recomendação em uma linha

A Tavat contrata uma **apólice coletiva de acidentes pessoais (APC)** como estipulante, com **inclusão por
trabalho via API**: cada trabalho confirmado inclui o profissional na apólice só pelo horário do trabalho. A empresa
paga uma **taxa de proteção de R$ 3,90 por trabalho**, cobrada junto com a diária.

## Por que esse formato

- **É o que os apps fazem.** iFood, Uber e 99 dão aos entregadores um seguro de acidentes pessoais gratuito e
  automático, que vale só durante a atividade. A Uber faz isso com a Chubb.
- **A Tavat não vende seguro.** Como estipulante de uma apólice coletiva, ela protege quem trabalha pela plataforma.
  O profissional não compra nada e não paga nada. Vender seguro exigiria ser corretora ou representante registrada
  na SUSEP ⚖️.
- **Cobrar por trabalho acompanha o modelo.** Não há "funcionário" coberto o mês todo, só a pessoa no horário do
  serviço que aceitou. Isso reforça o caráter eventual.

## Coberturas propostas

| Cobertura | Proposta inicial | Referência |
|---|---|---|
| Morte acidental | R$ 50.000 | Os apps falam em até R$ 100.000 |
| Invalidez permanente por acidente | R$ 50.000 | |
| Despesas médicas, hospitalares e odontológicas | R$ 10.000 | O iFood cobre até R$ 15.000 |
| Diária por incapacidade temporária | R$ 80 por dia, até 30 dias | Em 2026 o iFood subiu o teto para R$ 3.000, com diária mínima de R$ 50 |

Vigência de cada inclusão: da chegada (check-in) até a saída, com uma folga de 1 h antes e depois para o trajeto.
Isso é para negociar com a seguradora.

## Quem procurar

| Opção | O que é | Por que olhar |
|---|---|---|
| **88i Seguradora Digital** | Seguradora digital B2B2C, já integrada a apps de entrega, logística e mobilidade | Tem acidentes pessoais, invalidez, despesas médicas e diária por incapacidade, contratados por API. **Primeira conversa recomendada.** |
| **BIBlue** | Plataforma de seguros embarcados | Oferece acidentes pessoais por API, em microsseguros de baixo custo |
| **Chubb** (via corretor) | Seguradora tradicional | Parceira da Uber em acidentes pessoais; apólice coletiva com inclusão por arquivo ou API |
| **InsureMO** | Plataforma de APIs de seguro | Só se as duas primeiras não servirem: precisa de uma seguradora por trás |

Sugestão: pedir cotação de APC com inclusão por evento à 88i e, por meio de um corretor, à Chubb, com estes números:

- volume esperado de trabalhos por mês;
- duração média de 8 h;
- áreas: varejo, atendimento, eventos, cozinha e limpeza;
- as coberturas da tabela acima.

## Quanto custa e qual taxa embutir

- **Preço de varejo de referência:** há seguro para temporários e freelas vendido por pessoa e por dia. Um plano com
  R$ 100 mil de morte acidental, R$ 100 mil de invalidez e R$ 10 a 20 mil de despesas médicas aparece a
  R$ 3,00 por pessoa por dia. A página é antiga, então trate como teto de varejo.
- **Estimativa no atacado** (apólice coletiva com volume): R$ 0,80 a R$ 2,50 por pessoa por trabalho, com as
  coberturas propostas. Confirmar na cotação.
- **Proposta:** **taxa de proteção de R$ 3,90 por trabalho**, paga pela empresa.
  - Cobre um prêmio de até cerca de R$ 2,50, o IOF de seguro de pessoas (0,38%) e a operação (sinistros, suporte).
  - Numa diária de R$ 150, isso é 2,6% a mais para a empresa.
  - Mostrar como linha separada ("Proteção do profissional: R$ 3,90"), fora dos 15%, para não diluir a comissão.

| Alternativa | Prós | Contras |
|---|---|---|
| Taxa de R$ 3,90 paga pela empresa (recomendada) | Não come a margem; o risco do acidente no local é da empresa | Mais uma linha no preço |
| Embutir nos 15% | Preço simples ("seguro incluso") | Numa diária de R$ 150 a comissão é R$ 22,50, e o seguro levaria de 4% a 11% dela |
| Percentual da diária (ex.: 2%) | Acompanha o valor | O risco não depende do valor da diária |

## Como fica no produto

- Adaptador `insurance` no mesmo padrão dos outros provedores: **modo simulado** sem chave e provedor real por env
  (`INSURANCE_PROVIDER`, `INSURANCE_API_KEY`).
- **Trabalho confirmado:** a inclusão é pré-agendada.
- **Chegada (check-in):** a cobertura começa.
- **Cancelamento antes da chegada:** a inclusão é cancelada.
- **Fim do mês:** conciliação com a fatura da seguradora.
- **Dados que a seguradora costuma pedir:** CPF, nome, **data de nascimento** e período. A data de nascimento
  ainda não existe no cadastro do profissional: incluir na verificação.
- Na tela do profissional: o selo "Você está protegido durante este trabalho", com o resumo das coberturas e o
  telefone de sinistro.
- Na empresa: a linha da taxa de proteção na vaga e na fatura.

## Perguntas para o corretor ⚖️🧾

1. A Tavat pode ser estipulante de APC cobrindo autônomos que não são seus empregados? Qual o formato
   (por evento ou por vida-dia)?
2. Cobrar da empresa uma "taxa de proteção" que custeia o prêmio configura venda de seguro? Como nomear e faturar?
3. Precisa de data de nascimento e de declaração de saúde? Há carência ou limite de idade?
4. Como fica o IOF e a nota da taxa de proteção?

## Fontes

- [iFood dobra seguro pago a entregadores acidentados (Tecnoblog)](https://tecnoblog.net/noticias/ifood-dobra-seguro-pago-a-entregadores-acidentados/)
- [Na economia do delivery, entregadores viram novo mercado para seguradoras (CQCS/Exame, 2026)](https://cqcs.com.br/noticia/na-economia-do-delivery-entregadores-viram-novo-mercado-para-seguradoras/)
- [Seguro para motoboy e entregador de aplicativo: guia 2026](https://ecarts.com.br/veiculos/seguro-de-veiculos/seguro-para-motoboy-e-entregador-de-aplicativo-ifood-99-uber-moto-guia-2026/)
- [Nova geração de trabalhadores de aplicativos impulsiona demanda por seguros (88i)](https://www.insurtech.com.br/seguros/nova-geracao-de-trabalhadores-de-aplicativos-impulsiona-demanda-por-seguros-no-brasil/)
- [88i acelera expansão com corretores de afinidades e transportes](https://www.insurtech.com.br/corretor/88i-seguradora-digital-acelera-expansao-com-foco-estrategico-em-corretores-de-afinidades-e-transportes/)
- [BIBlue: seguros embarcados](https://biblue.com.br/casos-de-uso/seguros-embarcados)
- [InsureMO: canais de seguros conectados](https://insuremo.com/pt/channels)
- [Velseg: seguro para temporários e freelas por dia](https://velseg.com.br/seguro-funcionarios-temporarios-freelances/)
