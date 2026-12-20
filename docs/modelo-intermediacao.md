# Tavat como intermediadora: o que proteger no modelo

> Análise interna de produto, de 20/12/2026. **Não é parecer jurídico.** Cada ponto marcado com ⚖️ precisa de
> validação de um advogado trabalhista. Cada ponto marcado com 🧾 precisa de validação de um contador. A análise
> serve para levar as perguntas certas a esses profissionais e para orientar o produto desde já.

## Andamento (20/12/2026)

| Ponto | Situação |
|---|---|
| 4.1 Termos | ✅ Termos 2.0 publicados como minuta (`20261220000021_terms_v2.sql`). Falta a revisão jurídica |
| 4.2 Limite de recorrência | ✅ Cinco janelas do anexo (2 por semana, 6 em 30 dias, 18 em 90 dias, 3 semanas seguidas, 3 vezes no mesmo dia e horário), em `marketplace.rules`, com trava, aviso a 80% e testes. Termos 2.1. Falta contar a reserva paga e o grupo econômico |
| 4.3 Vagas da escala | ✅ Título com o serviço e o dia. A sugestão de contratar quando a lacuna se repete ainda falta |
| 4.4 Liberdade de recusar | ✅ Teste prova que recusas não mudam a posição. A guarda por 5 anos ainda falta |
| 4.5 Cancelamento simétrico | ✅ Empresa paga 50% (menos de 24 h) ou 100% (dispensa na chegada); profissional perde a prioridade da onda 1 por 7 ou 30 dias. Revisão após 3 faltas, nunca automática |
| 4.6 Split | ⏳ Aguarda a conta sandbox: [asaas-sandbox.md](asaas-sandbox.md) |
| 4.7 Reserva | ✅ Opcional por vaga, 20% por cliente, bloqueio só no horário, liberação até 12 h antes, máximo 2 por semana, conta na recorrência |
| 4.8 Diária mínima | ✅ Filtro opcional no perfil, no feed e nas ondas. A contraproposta ainda falta |
| 4.9 Vocabulário | ✅ Teste que barra palavras de emprego nos textos do marketplace |
| 4.10 Vaga descreve o serviço | ✅ Campos "O que precisa ser feito" e "Orientações do local" |
| 4.11 Seguro | 📄 Pesquisa e recomendação: [seguro-por-trabalho.md](seguro-por-trabalho.md) |
| 4.13 Transparência | ✅ Página pública "Regras do marketplace" |
| 4.15 Plano B | 📄 Desenho do Módulo Intermitente: [modulo-intermitente.md](modulo-intermitente.md) |

## Resumo

1. A Uber e a Rappi se sustentam em quatro pilares. O trabalhador aceita ou recusa sem consequência. Não tem jornada
   nem exclusividade. O preço não é fixado por um chefe. O dinheiro passa pela plataforma, que fica só com a taxa
   dela. A Tavat pode e deve copiar os quatro.
2. **A Tavat tem um risco que a Uber não tem.** O freela trabalha **dentro da empresa cliente**, seguindo as
   orientações do gerente da loja. O passageiro da Uber não dá ordens ao motorista. Por isso o maior risco não é a
   Justiça ver vínculo com a Tavat. É ver vínculo **com a empresa cliente**, quando o mesmo profissional volta
   sempre à mesma loja. Também há o risco de a Tavat ser vista como agência de trabalho temporário sem registro
   (Lei 6.019/74).
3. A defesa mais forte é proteger a **eventualidade**: limitar quantas vezes o mesmo profissional trabalha para a
   mesma empresa e não usar freelas para ocupar um posto permanente.
4. O que falta antes de lançar, nesta ordem:
   - reescrever os termos de uso;
   - colocar o limite de recorrência;
   - fazer o pagamento passar pela plataforma (split);
   - transformar falta e cancelamento em regras contratuais simétricas, que valem para os dois lados;
   - trocar o vocabulário.

## 1. Por que Uber e Rappi funcionam

A CLT reconhece vínculo de emprego quando há, ao mesmo tempo (arts. 2º e 3º):

- pessoa física;
- **pessoalidade**;
- **não eventualidade**;
- **onerosidade**;
- **subordinação**.

O art. 6º, parágrafo único, diz que comando e controle por meios telemáticos contam como subordinação. Os
aplicativos sobrevivem porque afastam a subordinação e a não eventualidade na prática, não só no contrato:

| Pilar | Como aparece na Uber e na Rappi | Por que protege |
|---|---|---|
| Liberdade de aceitar e de se desconectar | O motorista liga e desliga o app quando quer e recusa corridas | Sem jornada imposta não há subordinação clássica |
| Sem exclusividade | Ele roda em 99, Uber e iFood ao mesmo tempo | Afasta a dependência de um único tomador |
| Preço de mercado | O preço vem da tarifa e da demanda, não da decisão de um chefe | Afasta o salário fixado pelo empregador |
| Dinheiro pela plataforma | O passageiro paga ao app, e o app repassa descontando a taxa | A receita da plataforma é a taxa de intermediação |
| Regras contratuais, não disciplinares | Consequências por fraude ou segurança, sem advertência nem punição por recusar | Afasta o poder disciplinar |

**Situação jurídica (dezembro de 2026)**

- **STF, Tema 1.291 (RE 1.446.336):** decide se há vínculo entre motorista e plataforma. A repercussão geral foi
  reconhecida em março de 2024. O julgamento foi retirado de pauta em junho de 2026, e as fontes divergem sobre o
  que houve em 27/08/2026. Ainda **não há tese fixada** (confirmar no portal do STF).
- Enquanto isso, várias reclamações no STF cassaram decisões da Justiça do Trabalho que tinham reconhecido vínculo.
  Ao mesmo tempo, turmas do TST divergem entre si.
- **PLP 12/2024:** cria o "trabalhador autônomo por plataforma", mas só para motoristas de passageiros em carro.
  Está parado na Câmara, e o debate de 2026 migrou para o PL 152/2025.
- **Nada disso cobre a Tavat diretamente.** Nenhuma regra em discussão trata de diária em loja ou serviço.

## 2. Onde a Tavat é diferente, e mais exposta

| Diferença | Uber e Rappi | Tavat | Risco |
|---|---|---|---|
| Quem orienta o trabalho | Ninguém: o algoritmo indica o destino | O gerente da loja diz o que fazer no turno | Subordinação **à empresa cliente** |
| Recorrência | Cada corrida é um cliente diferente | A mesma loja pode chamar a mesma pessoa toda semana | Não eventualidade com a cliente ⚖️ |
| Para que serve a vaga | Uma demanda avulsa | O produto cria vagas a partir das **lacunas da escala** dos CLTs ("Cobertura · Equipe 01") | Parece ocupar um posto permanente com freela |
| Prontidão | Não existe | A **reserva** fica disponível e não pode aceitar outra vaga | Parece sobreaviso (Súmula 428 do TST, por analogia) e exclusividade ⚖️ |
| Natureza do serviço | Transporte | Fornecer gente para trabalhar no estabelecimento de outra empresa | Lei 6.019/74 (trabalho temporário) exige empresa registrada no Ministério do Trabalho e contrato CLT ⚖️ |

O último ponto é o mais sério. A defesa é **não fornecer mão de obra**:

- a Tavat não escolhe quem vai;
- a Tavat não define o preço;
- a Tavat não manda no profissional;
- a Tavat não paga o profissional com dinheiro dela.

A empresa contrata um **serviço autônomo eventual** diretamente com o profissional, e a Tavat só aproxima as partes
e processa o pagamento. Cada ponto abaixo existe para que isso seja verdade **no produto**, não só no contrato. Em
processo trabalhista vale a realidade, não o papel (princípio da primazia da realidade).

## 3. Os requisitos do vínculo frente ao produto de hoje

| Requisito | Onde aparece hoje | Situação | O que fazer |
|---|---|---|---|
| Pessoalidade | Só a própria pessoa pode ir. Não dá para mandar outro profissional verificado no lugar | ⚠️ | Estudar a substituição por outro profissional verificado da mesma área (P2) |
| Não eventualidade | Não há limite de recorrência entre o mesmo profissional e a mesma empresa | ❌ | Limite de recorrência (P0) |
| Onerosidade | Diária combinada por trabalho | ✅ | Manter por trabalho, nunca por período |
| Subordinação à Tavat | Não há ordens da Tavat. Falta (`no_show`) e suspensão existem sem regra escrita | ⚠️ | Regras contratuais simétricas e contestação (P0) |
| Subordinação à cliente | A vaga diz só título, área e horário. Os termos não falam das obrigações da empresa | ⚠️ | Termos da empresa e vaga descrita como serviço (P0 e P1) |
| Exclusividade | Nenhuma | ✅ | Proibir por escrito qualquer exigência de exclusividade |
| Liberdade de recusar | "Não posso", ignorar a oferta e desfazer em 5 min não afetam o ranking (`rank_candidates` usa nota, trabalhos feitos e distância) | ✅ | Virar regra escrita e testada (P0) |
| Preço | A empresa fixa a diária. O profissional tem a própria diária no perfil, mas o feed não a usa | ⚠️ | Filtrar vagas abaixo da diária mínima do profissional e, depois, permitir contraproposta (P1) |

## 4. Pontos de melhoria

### P0: antes de abrir o marketplace ao público

**4.1 Reescrever os termos de uso** ⚖️ — `supabase/migrations/20261220000013_notifications_legal.sql`

A minuta atual diz "oferecer ou **contratar** diárias" e "o pagamento é feito pela empresa diretamente ao
profissional". As duas frases enfraquecem o modelo. Fazer dois documentos.

Termos do profissional:
- A Tavat é intermediadora. Não há vínculo de emprego com a Tavat nem com as empresas.
- O profissional é autônomo. Ele escolhe se aceita, quando trabalha, onde e por quanto.
- Ele pode trabalhar em outras plataformas.
- A Tavat recebe o pagamento em nome do profissional e repassa o valor descontando a taxa.

Termos da empresa:
- A empresa contrata um serviço eventual.
- Ela não pode exigir exclusividade nem impor sanção disciplinar.
- Ela responde pela segurança e saúde no local (NRs e equipamentos de proteção).
- Ela não pode usar freelas para ocupar um posto permanente.
- Se a empresa contratar o profissional como CLT, paga uma taxa de conversão. Isso é legítimo e protege a receita.

**4.2 Limite de recorrência entre o mesmo profissional e a mesma empresa** ⚖️

- Esta é a defesa mais importante, para a Tavat e para os clientes.
- Proposta inicial (o advogado calibra os números):
  - até **8 trabalhos por mês**;
  - até **3 semanas seguidas** com o mesmo profissional na mesma empresa (CNPJ raiz).
- Ao chegar perto do limite, a empresa recebe um aviso. Ao passar, a oferta e o aceite são bloqueados.
- Por analogia, a lei da diarista (LC 150/2015) tolera até 2 dias por semana sem vínculo. Serve como referência,
  não como regra.
- Onde implementar:
  - `marketplace.instant_accept`;
  - `check_application`;
  - `matching.rank_candidates`.

**4.3 Vagas das lacunas da escala tratadas como demanda pontual**

- Hoje o título gerado é "Cobertura · Equipe X" (`apps/api/app/routers/marketplace.py`, em
  `opportunities_from_gaps`).
- Usar o título do serviço, como "Atendimento de loja · sábado", e não o nome da equipe de CLTs.
- Se a mesma lacuna se repetir por mais de 3 semanas, mostrar ao RH a sugestão de contratar alguém fixo. Isso
  protege a empresa e é um bom conselho de produto.

**4.4 Liberdade de recusar como regra escrita e testada**

- Recusar, ignorar ou desfazer dentro do prazo nunca pode reduzir a posição no ranking, as ofertas recebidas ou o
  acesso ao app.
- Nunca usar **taxa de aceite** como critério.
- Escrever um teste que prove isso: um profissional que recusou 10 ofertas continua na onda 1.
- Os registros em `marketplace.offers` (enviada, recusada, aceita) são **prova** de liberdade num processo.
  Guardar esses registros pelo prazo prescricional trabalhista (5 anos) ⚖️.

**4.5 Falta e cancelamento como regras contratuais simétricas** ⚖️

As consequências precisam valer para os dois lados e ser compensatórias, nunca disciplinares:

| Quem | Situação | Consequência |
|---|---|---|
| Empresa | Cancela a menos de 24 h | Paga parte da diária ao profissional |
| Profissional | Cancela a menos de 24 h ou falta | Perde a prioridade da onda 1 por um tempo, ou paga uma taxa |

- Sem "advertência", "suspensão por desempenho" ou "punição".
- Suspensão da conta só por fraude, segurança ou violação dos termos, sempre com direito de **contestar**.
- Nota baixa não desativa a conta automaticamente.
- Isso molda a fase de check-in, cancelamento e multa, que é a próxima.

**4.6 Dinheiro passando pela plataforma, com split** 🧾

- A empresa paga pela Tavat (Asaas). O split manda a diária direto ao profissional e a comissão à Tavat.
- A Tavat emite nota **só da comissão** (serviço de intermediação).
- Nunca pagar o profissional com caixa próprio: isso parece salário pago pela Tavat.
- Nunca faturar a diária cheia como receita da Tavat.
- Questão em aberto, que pesa no preço 🧾: quando uma empresa paga um autônomo pessoa física, em regra ela recolhe
  20% de contribuição previdenciária e retém 11% (contribuinte individual, Lei 8.212/91), além do IRRF.
  - Com o profissional **MEI**, essas obrigações caem.
  - Avaliar incentivar o MEI no cadastro e levar isso ao contador antes de fixar preços. Pode mudar o custo para o
    cliente em até cerca de 20%.

### P1: logo depois do lançamento

**4.7 Profissional reserva (prontidão)** ⚖️

- A regra pedida ("não pode aceitar outra vaga no dia") cria exclusividade e lembra o sobreaviso. Ajustes:
  - a reserva é **opcional**, por vaga, e aceita como qualquer oferta;
  - os 20% são o **preço da disponibilidade contratada**, pago mesmo sem acionamento;
  - o bloqueio vale **só no horário da vaga**, não no dia inteiro;
  - o profissional pode **liberar a reserva** sem custo até 12 h antes;
  - limite de reservas por semana para o mesmo profissional.

**4.8 O preço também é do profissional**

- O perfil já tem a diária do profissional (`professionals.profiles.daily_rate`), mas o feed ignora esse valor.
- Esconder do feed as vagas abaixo da diária mínima que a pessoa definiu, com a opção de ver todas.
- Depois, permitir **contraproposta** nas vagas por candidatura.
- Ter autonomia sobre o preço é um dos argumentos mais fortes de que o trabalho é autônomo.

**4.9 Vocabulário** — telas, docs, e-mails e avisos

| Evitar | Usar |
|---|---|
| contratar, contratação (do freela) | aceitar, escolher, trabalho |
| funcionário, colaborador (para freela) | profissional |
| salário, pagamento de horas | diária, valor do trabalho |
| turno, jornada, escala (para freela) | horário do trabalho |
| chefe, supervisor | responsável no local |
| advertência, punição, demissão | regra de cancelamento, encerramento de conta |
| ponto (para freela) | chegada e saída |

- "Contratar plano" continua valendo, porque é a empresa contratando a Tavat.
- Para não regredir, adicionar uma checagem simples (grep) dessas palavras nos textos do marketplace.

**4.10 A vaga descreve o serviço, não dá ordens**

- O formulário da vaga pede o que precisa ser feito e as orientações do local (segurança, uniforme da casa se for
  exigência sanitária, onde se apresentar).
- O formulário não pede metas, horários de pausa impostos ou a quem a pessoa se reporta.
- A Tavat nunca manda mensagem de ordem ao profissional. Ela só envia avisos operacionais: oferta, confirmação,
  lembrete.

**4.11 Seguro de acidentes pessoais por trabalho**

- Cobertura automática durante o horário do trabalho, paga pela Tavat ou embutida na taxa, como fazem os apps de
  entrega.
- Reduz o dano social de um acidente e o incentivo para processar.

**4.12 Freela e colaborador em mundos separados**

- O **ponto** (controle de presença) é dos colaboradores CLT da empresa.
- A **chegada e saída** do freela só confirma a presença para liberar o pagamento.
- Nunca usar a mesma tela, o mesmo relatório ou a mesma palavra para os dois.
- A localização do freela só é lida dentro da janela do trabalho.
- Já existe a trava que impede um colaborador de fazer diária na própria empresa (`marketplace.is_employee_of`).
  Manter.

### P2: robustez

**4.13 Transparência do algoritmo**

- Página pública explicando quem recebe primeiro (as ondas, a nota, a distância) e o que **não** conta (recusas).
- A página de docs já existe. Linkar a ela nos termos.

**4.14 Substituição**

- Permitir que o profissional repasse o trabalho a outro profissional verificado da mesma área, com o aceite da
  empresa.
- Isso enfraquece a pessoalidade.

**4.15 Plano B regulatório** ⚖️

- Se o STF ou o Congresso endurecerem, ter pronta uma alternativa com contrato formal:
  - parceria com uma empresa de trabalho temporário registrada (Lei 6.019), ou
  - contrato intermitente (CLT, art. 452-A) para os clientes que preferirem.
- Pode ser vendido como um modo "com carteira" no mesmo app.

**4.16 Monitoramento**

- STF Tema 1.291.
- PLP 12/2024 e PL 152/2025.
- Convenção 193 da OIT.
- Decisões do TST sobre plataformas de diária (e não só de transporte).

## 5. O que já está a favor da Tavat

- Ninguém faz diária na empresa onde é empregado (`is_employee_of`).
- No aceite imediato, recusar, ignorar e desfazer em até 5 minutos não têm consequência.
- O ranking usa mérito (nota, trabalhos feitos, distância), não taxa de aceite.
- O profissional escolhe áreas, distância, dias livres e diária.
- Ninguém pega dois trabalhos no mesmo horário, e não há exclusividade com nenhuma empresa.
- Os dois lados são verificados, e as avaliações são mútuas.
- Os registros de ofertas e aceites servem de prova.

## 6. Perguntas para levar ao advogado e ao contador

> Respostas preliminares, e o que continua dependendo de um profissional, em
> [modelo-intermediacao-anexo-respostas.md](modelo-intermediacao-anexo-respostas.md).

1. ⚖️ O modelo de "serviço autônomo eventual contratado pela empresa, intermediado pela Tavat" afasta a Lei 6.019?
   O que mais precisa existir no produto para isso?
2. ⚖️ Qual limite de recorrência entre o mesmo profissional e a mesma empresa é defensável? Por mês, por semana
   seguida, ou os dois?
3. ⚖️ Como estruturar a reserva (prontidão) sem caracterizar sobreaviso nem exclusividade?
4. ⚖️ As multas e taxas de cancelamento propostas são aceitáveis como cláusula contratual? Qual valor é razoável?
5. 🧾 Quem recolhe a contribuição previdenciária e o IRRF quando o profissional não é MEI? Dá para a Tavat operar
   o recolhimento em nome da empresa?
6. 🧾 Qual o regime da Tavat sobre a comissão (ISS de intermediação, município) e como emitir a nota no split?
7. ⚖️ Qual o prazo de guarda dos registros de oferta, aceite, chegada e saída, para servirem de prova?
