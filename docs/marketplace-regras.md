# Marketplace Tavat: regras de comportamento

Versão 0.1, para discussão. O design das telas está separado, no canvas "Tavat · Marketplace".

O marketplace cobre as lacunas da escala 5x2 com profissionais avulsos (renda extra). Ele tem dois lados com jeitos diferentes de usar:

| Lado | Inspiração | Como se comporta |
|---|---|---|
| **Empresa** (RH e gerente) | marketplace de freelancers | Procura e escolhe pessoas pelo perfil (currículo, nota, histórico, distância) ou publica a vaga e deixa o sistema encontrar. |
| **Profissional** | app de pedidos e de corridas | Abre o app, vê as melhores vagas primeiro, recebe ofertas com contagem regressiva e aceita com um toque. Quem aceitar primeiro leva. |

O leilão aparece em dois lugares, com regras diferentes (seção 6):
- **Leilão de destaque:** a empresa paga para a vaga aparecer mais, como num anúncio patrocinado.
- **Leilão de valor:** a diária sobe sozinha até um teto quando ninguém aceita.

---

## 1. Princípios

1. **Vaga boa primeiro.** O feed do profissional ordena por qualidade para ele (valor, distância, reputação da empresa), não pela ordem de publicação.
2. **Rapidez com justiça.** Vale quem aceitar primeiro, mas a oferta chega antes aos mais compatíveis, em ondas, e não para todos de uma vez.
3. **Patrocínio nunca esconde vaga melhor.** Vaga patrocinada leva o selo "Patrocinada", tem limite de espaço no feed e precisa de qualidade mínima.
4. **O combinado é fechado no aceite.** Valor, horário, local e tarefa ficam congelados quando o profissional aceita. Mudança depois precisa do "sim" dele.
5. **Os dois lados se avaliam.** Empresa avalia profissional e profissional avalia empresa. As notas alimentam o ranking dos dois lados.
6. **Privacidade.** A empresa vê o perfil público do profissional, nunca CPF, telefone ou endereço antes do aceite. Depois do aceite, vê só o necessário para o dia (nome, foto, contato pelo app).

---

## 2. Quem pode ver e aceitar uma vaga (elegibilidade)

Um profissional só vê uma vaga, e só pode aceitá-la, quando **todas** as condições abaixo valem. É o que o `matching.feed` já faz hoje, com os acréscimos marcados como "novo".

| Regra | Detalhe |
|---|---|
| Perfil ativo | Status `active`, com o consentimento de compartilhamento aceito |
| Área compatível | Pelo menos uma das áreas da vaga está nas áreas do perfil |
| Distância | Dentro do raio máximo do profissional (padrão de 15 km) |
| Disponibilidade | O horário da vaga cabe nos horários livres dele |
| Sem conflito | Não tem outro trabalho aceito que se sobreponha, contando 1 h de deslocamento entre um e outro (novo) |
| Não bloqueado | Nem pela Tavat, nem pela empresa (a empresa pode bloquear quem já trabalhou com ela) (novo) |
| Requisitos da vaga | Documentos ou certificados exigidos, se houver (ex.: CNH para entrega de veículos) (novo) |
| Limite de frequência | Máximo de N dias por mês na mesma empresa, configurável (padrão 12), para não virar vínculo disfarçado (novo) |
| Descanso | Pelo menos 11 h entre o fim de um trabalho e o início do próximo (novo) |

---

## 3. Modos de preencher uma vaga

A empresa escolhe o modo ao publicar. O padrão é **Aceite imediato**.

| Modo | Para quê | Como funciona |
|---|---|---|
| **Aceite imediato** (padrão) | Lacunas de escala, urgência | A oferta vai em ondas para os elegíveis. **Quem aceitar primeiro leva.** Cada vaga com mais de um posto fecha quando todos os postos forem aceitos. |
| **Convite direto** | Quando a empresa já sabe quem quer | A empresa escolhe 1 a 5 pessoas no catálogo. O convite vai para elas, em ordem ou todas juntas. Se ninguém aceitar no prazo (padrão 30 min), vira Aceite imediato, se a empresa marcou essa opção. |
| **Leilão de valor** | Dia difícil (sábado, feriado, em cima da hora) | Começa numa diária base e sobe em degraus até o teto definido pela empresa enquanto ninguém aceita (seção 6.2). |
| **Receber candidaturas** | Trabalho de vários dias ou que exige escolha | Funciona como hoje: as pessoas se candidatam e a empresa escolhe. É o modo mais lento e não serve para lacuna de última hora. |

### 3.1 Ondas de oferta (Aceite imediato)
1. **Onda 1 (0 a 2 min):** os 10 mais compatíveis (seção 4.2) recebem notificação com contagem regressiva de 60 s na tela de oferta.
2. **Onda 2 (2 a 10 min):** todos os elegíveis num raio de até 15 km.
3. **Onda 3 (depois de 10 min):** a vaga fica no feed para todos os elegíveis. Se a vaga for em menos de 24 h, a empresa recebe a sugestão de ativar o Leilão de valor ou o Destaque.

Recusar ou deixar a oferta expirar não penaliza o profissional. Mas a taxa de resposta conta no score de compatibilidade (quem nunca responde recebe menos ofertas da onda 1).

### 3.2 Aceite e corrida pelo posto
- O aceite trava o posto na hora, no banco, com uma operação que só deixa um profissional ficar com cada posto. Quem tocou depois vê "Essa vaga acabou de ser preenchida" e o app sugere a próxima vaga parecida.
- O aceite cria o **trabalho** (`engagement`) com o valor, o horário e o local congelados.
- O profissional tem **5 min** para desistir sem penalidade (botão "Desfazer").

---

## 4. Ranking

### 4.1 Feed do profissional ("boas vagas primeiro")
Cada vaga elegível ganha um **score de qualidade da vaga para essa pessoa**, de 0 a 100:

| Peso | Componente | Como mede |
|---|---|---|
| 35% | **Valor** | Diária por hora comparada à mediana da área e da cidade nos últimos 30 dias |
| 20% | **Distância** | Quanto mais perto, melhor (curva até o raio máximo) |
| 15% | **Reputação da empresa** | Nota média, taxa de pagamento em dia e cancelamentos da empresa |
| 15% | **Compatibilidade** | Áreas, histórico com a empresa (já trabalhou e gostou) e preferências |
| 10% | **Data** | Datas próximas sobem um pouco; vaga para hoje ganha o selo "Hoje" |
| 5% | **Clareza** | Descrição completa, tarefa definida, local com ponto de referência |

O feed se ordena por esse score, já com os destaques patrocinados aplicados (seção 6.1).

### 4.2 Score do profissional para a empresa (quem recebe primeiro e aparece primeiro no catálogo)

| Peso | Componente |
|---|---|
| 30% | Comparecimento: trabalhos concluídos ÷ aceitos nos últimos 90 dias |
| 25% | Nota média dada pelas empresas (com peso maior para as mais recentes) |
| 20% | Experiência na área (trabalhos concluídos, currículo, certificados) |
| 15% | Distância até o local da vaga |
| 10% | Taxa de resposta a ofertas |

Quem é novo começa com score neutro e ganha um empurrão nas 5 primeiras ofertas, para conseguir histórico.

---

## 5. Lado da empresa (estilo marketplace de freelancers)

### 5.1 Catálogo de profissionais
- **Busca:** por área, cidade e raio, disponibilidade numa data, nota mínima, faixa de diária, "já trabalhou comigo" e requisitos (CNH, experiência com caixa, etc.).
- **Cartão do profissional:**
  - primeiro nome e inicial do sobrenome, foto e título curto;
  - nota, trabalhos concluídos, comparecimento %, distância, áreas e diária pretendida;
  - disponibilidade da semana.
- **Perfil completo:** resumo (currículo), experiências, áreas, certificados, avaliações escritas e histórico com a empresa.
- **Ações:**
  - **Oferecer vaga:** abre um convite direto com uma vaga já existente ou nova.
  - **Favoritar:** entra na lista "Meus profissionais", que recebe primeiro as ofertas daquela empresa.
  - **Bloquear:** some para a empresa.

### 5.2 Sugestões automáticas
Ao publicar ou ao transformar uma lacuna da escala em vaga, o sistema mostra os 5 melhores para aquele dia, com o botão "Convidar todos". Isso reaproveita o `matching.candidates` que já existe.

### 5.3 Gestão
Na lista de vagas, cada vaga mostra o status e quantos postos foram preenchidos. Para quem foi contratado, o dia mostra a chegada (check-in), a saída e a avaliação.

---

## 6. Leilões

### 6.1 Leilão de destaque (patrocínio, como anúncio)
A empresa paga para a vaga aparecer mais alto no feed e chegar a mais gente.

- **Lance:** valor extra por **aceite** (padrão R$ 5 a R$ 30). Só paga quando alguém aceita a vaga e comparece, nunca por visualização.
- **Posição:** `posição = lance × qualidade da vaga (score 4.1, de 0 a 1)`. Lance alto com vaga ruim não passa vaga boa.
- **Preço pago:** o necessário para ganhar do próximo colocado, mais R$ 0,01 (segundo preço), nunca acima do lance.
- **Limites para o feed não virar classificado de anúncio:**
  - no máximo 1 patrocinada a cada 5 cartões, e no máximo 2 entre os 5 primeiros;
  - qualidade mínima de 50 para poder ser patrocinada;
  - selo "Patrocinada" sempre visível.
- **Faturamento:** soma à comissão de 15% na fatura da empresa.

### 6.2 Leilão de valor (diária que sobe)
Para quando ninguém aceita pelo valor normal.

- A empresa define a **diária base** e o **teto**.
- Sem aceite, a diária sobe **um degrau a cada X minutos**. O padrão é +5% a cada 15 min, ajustado quando a vaga está perto: +5% a cada 5 min se for em menos de 6 h.
- O cartão mostra "Valor subindo" com o valor atual e o próximo degrau. Quem aceita leva **pelo valor da hora do aceite**.
- Ao chegar no teto, a diária para. A empresa recebe um aviso e pode subir o teto ou ativar o Destaque.
- **Proteção:** o valor nunca desce depois de publicado, e o teto não aparece para o profissional, que vê só o valor atual.

### 6.3 Leilão de proposta (em aberto, não recomendado agora)
O profissional daria lance de quanto aceita receber, e a empresa escolheria. Isso conflita com "quem aceitar primeiro leva" e tende a baixar a renda do profissional. Se entrar, deve ser só no modo **Receber candidaturas**, com piso de diária.

**Recomendação:** começar com 6.1 e 6.2. Medir 60 dias antes de decidir sobre o 6.3.

---

## 7. Depois do aceite

| Momento | Regra |
|---|---|
| Lembretes | Notificação 24 h e 2 h antes. Confirmação "Estou a caminho" opcional. |
| Chegada (check-in) | ✅ Pelo app, a até 200 m da unidade, de 15 min antes a 60 min depois do início. Sem localização da unidade (ou do celular), por um código de 4 dígitos que o gerente vê na vaga. A empresa também pode confirmar a chegada. |
| Atraso | ✅ Chegada mais de 15 min depois do início fica marcada como atraso, só como registro. Sem chegada 60 min depois do início, o sistema marca **falta** (varredura a cada 5 min) e a empresa também pode marcar. |
| Saída (check-out) | ✅ Pelo app ou pelo gerente (Concluir). O tempo no local fica registrado; hora extra só com o "sim" dos dois lados. |
| Avaliação | Os dois lados avaliam em até 48 h (1 a 5 estrelas, mais etiquetas). Se um lado não avaliar, nada conta para ninguém (avaliação às cegas). |
| Pagamento | A empresa paga diária + 15% de comissão + destaque, se houver. O repasse ao profissional sai em até D+2 depois da saída, sem contestação aberta. |

### 7.1 Cancelamentos e faltas

| Quem | Quando | Consequência |
|---|---|---|
| Profissional | Até 5 min depois do aceite | Sem penalidade |
| Profissional | Mais de 24 h antes | Sem consequência, mas conta na taxa de comparecimento |
| Profissional | Menos de 24 h antes | Fica 7 dias sem as ofertas exclusivas da onda 1 (as outras vagas seguem abertas) |
| Profissional | Falta sem aviso | Fica 30 dias sem as ofertas exclusivas da onda 1; 3 faltas em 90 dias levam o perfil à revisão da Tavat, que decide com direito de contestar (nada é automático) |
| Empresa | Mais de 24 h antes | Sem custo; a vaga é reaberta ou cancelada |
| Empresa | Menos de 24 h antes | Paga 50% da diária ao profissional |
| Empresa | Profissional chegou e foi dispensado | Paga 100% da diária |

✅ Implementado em `20261220192251_checkin_falta_reserva.sql` com os prazos e percentuais em `marketplace.rules`.
Quando alguém cancela ou falta, a vaga primeiro aciona um **profissional reserva** (7.3); sem reserva, volta às ondas.
O valor devido ao profissional fica em `engagements.company_owes` e entra na cobrança da Fase 5.

### 7.3 Profissional reserva (reserva paga)

| Ponto | Regra |
|---|---|
| Quem cria | A empresa define, por vaga, quantas reservas quer (0 a 20). |
| Quem aceita | Profissionais compatíveis, como qualquer oferta. Opcional; conta no limite de recorrência e no conflito de horário. Máximo de 2 reservas por semana. |
| Preço | 20% da diária (padrão), configurável por cliente no backoffice. Pago mesmo sem acionamento. |
| Bloqueio | Só no horário da vaga, nunca no dia inteiro. |
| Liberar | Sem custo até 12 h antes. Depois disso a reserva vale. |
| Acionamento | Automático quando alguém cancela ou falta, ou manual pela empresa, até 2 h antes do início (ou durante a falta). A pessoa tem 30 min para responder. |
| Não atender | O único efeito é não receber a reserva; a próxima reserva é acionada. |
| Sem acionamento | A reserva encerra no horário da vaga e o valor é devido. |

### 7.2 Contestação
Qualquer lado pode abrir contestação em até 48 h depois da saída. A equipe Tavat decide pelo backoffice. Enquanto isso, o repasse daquele trabalho fica parado.

---

## 8. O que medir

| Métrica | Meta inicial |
|---|---|
| Tempo até o primeiro aceite (aceite imediato) | Menos de 15 min para vagas em mais de 24 h |
| Vagas preenchidas | Mais de 85% |
| Comparecimento | Mais de 92% |
| Nota média (os dois lados) | Mais de 4,5 |
| Vagas que precisaram de Leilão de valor | Acompanhar por área, cidade e dia da semana |
| Receita de Destaque ÷ comissão | Acompanhar; se o feed piorar (menos aceites), reduzir os espaços patrocinados |

---

## 9. O que já existe no código e o que muda

| Já existe | Muda ou entra |
|---|---|
| Vagas (`marketplace.opportunities`) com área, data, horário, postos, diária, local | Entram o modo de preenchimento, a diária base e o teto (leilão), o lance de destaque, os requisitos e o prazo do convite |
| Candidaturas (`marketplace.applications`) com aceitar e recusar pela empresa | Continua só no modo **Receber candidaturas**; os outros modos usam a **oferta**, que reserva o posto direto |
| Trabalhos (`engagements`) com concluir, falta, cancelar e avaliar | Entram a chegada e a saída (geolocalização ou código), as horas reais, os cancelamentos com regra e a contestação |
| `matching.feed` ordenando por data e distância | Passa a ordenar pelo score 4.1 com o destaque 6.1 |
| `matching.candidates` para a empresa | Vira o catálogo (5.1) e as sugestões (5.2), com o score 4.2 |
| — | Novas tabelas: ofertas e ondas (quem recebeu, quando, resposta), lances de destaque, histórico de valor do leilão, bloqueios e favoritos, notificações push |

---

## 10. Perguntas em aberto

1. **Valores do destaque:** lance mínimo e máximo, e se cobra por aceite ou por comparecimento (a recomendação é comparecimento).
2. **Teto do leilão de valor:** limitar a 2× a diária base, ou deixar livre?
3. **Limite de frequência** na mesma empresa: 12 dias por mês está bom? Varia por área?
4. **Repasse:** D+2 ou no mesmo dia, com taxa? Quem processa (gateway)?
5. **Leilão de proposta (6.3):** fica fora da primeira versão?
6. **Favoritos com prioridade:** "Meus profissionais" recebe a oferta antes da onda 1? Por quantos minutos?
