# Estudo: a escala e o marketplace são dois produtos

> Estudo interno de 20/12/2026, complementar ao item 2.1 de
> [modelo-intermediacao-anexo-respostas.md](modelo-intermediacao-anexo-respostas.md). **Não é parecer jurídico.**
> Serve para fixar a posição da Tavat, mostrar onde o produto de hoje a contradiz e dizer o que mudar.

## 1. A posição da Tavat

1. A Tavat vende à empresa um **sistema de controle de escala**. É um software de gestão da equipe própria da
   empresa: quem trabalha, quem folga, se a regra da CLT fecha.
2. A escala **não contrata ninguém**. Ela mostra onde falta gente. O que a empresa faz com essa informação é
   decisão dela.
3. O marketplace é **outro produto**: aproxima empresas e profissionais autônomos para trabalhos pontuais.
4. Entre os dois existe só uma **facilitação**: a empresa que vê uma lacuna pode, se quiser, levar os dados dela
   para o marketplace sem redigitar.

## 2. O que essa posição resolve, e o que ela não resolve

O anexo juntou dois riscos diferentes numa frase só. Separados, ficam assim:

| Risco | O que é | A separação dos produtos ajuda? |
|---|---|---|
| A. Tavat vista como agência ou empresa interposta | Dizer que a Tavat "fornece mão de obra" para cobrir o quadro da loja (Lei 6.019 e Súmula 331) | **Sim, muito.** Quem vende software de escala não fornece gente. Um sistema que aponta uma lacuna não é uma agência, do mesmo jeito que um sistema de folha com botão de "anunciar vaga" não é |
| B. Vínculo entre o freela e a loja | A loja usar o mesmo profissional, ou freelas em geral, para uma necessidade permanente | **Não.** Esse risco nasce do **uso** que a empresa faz, não de qual tela mostrou a lacuna |

Conclusão: a posição está certa e melhora a defesa da Tavat (risco A). Ela não muda o risco do cliente (risco B),
que se resolve de outro jeito: pelo **tipo de lacuna** (seção 5.3) e pelo limite de recorrência, que já existe.

Um ponto de atenção vale para os dois: na Justiça do Trabalho conta o que acontece de fato, não o que o contrato
diz (primazia da realidade). **A separação precisa existir no produto, no preço, no contrato e na nota.** Hoje ela
existe só em parte.

## 3. Onde o produto de hoje contradiz a posição

| # | O que o produto faz hoje | Onde | Por que contradiz |
|---|---|---|---|
| 1 | O marketplace é um **recurso do plano de escala** (`"marketplace": true` em todos os planos) e só abre vaga quem tem plano ativo | `billing.plans`, `_staff_with_plan` | Não é "produto à parte": é um item do mesmo pacote. Quem lê a tabela de planos vê escala e contratação vendidas juntas |
| 2 | O planejador tem o cenário **"Com cobertura · 100%"**, que conta "N vagas" e estima o custo em "diárias + 15%" | [planner.tsx](../apps/web/src/components/planner.tsx) | É o ponto mais sensível. O sistema **planeja o mês** já contando com freelas para fechar a conta. Isso é desenhar um posto permanente ocupado por autônomo |
| 3 | O planejador deixa escolher em que dias **concentrar as lacunas** ("Lacunas em Sáb") | `preferred_gap_days` | Lacuna escolhida e repetida toda semana é necessidade previsível, o oposto de eventual |
| 4 | A escala chama a lacuna de **"diárias faltando no mês"** | [schedules.tsx:173](../apps/web/src/components/schedules.tsx#L173) | A tela de gestão dos CLTs já fala a língua do marketplace. A lacuna vira "vaga de freela" antes de a empresa decidir qualquer coisa |
| 5 | Um clique em **"Abrir vagas para as lacunas"** publica todas as lacunas do mês e já avisa os profissionais, sem revisão | [schedules.tsx:168](../apps/web/src/components/schedules.tsx#L168), `opportunities_from_gaps` | Isso é automação, não facilitação. A decisão da empresa fica reduzida a um clique em lote |
| 6 | Área e valor da diária ficam gravados nas **regras da equipe** de CLTs | `team_settings.marketplace_area_id`, `marketplace_daily_rate` | A configuração da equipe própria já carrega o preço do freela |
| 7 | A vaga guarda a equipe e a versão da escala de onde saiu | `team_id`, `version_id`, origem `coverage_gap` | Bom como registro interno. Ruim se aparecer para o profissional ou em relatório como "vaga da Equipe 01" |
| 8 | O código chama a ponte de **"o diferencial"** | comentário em [marketplace.py:559](../apps/api/app/routers/marketplace.py#L559) | Mostra a contradição de discurso da seção 4 |

O título da vaga já foi corrigido (usa o serviço e o dia, não o nome da equipe).

## 4. A contradição no discurso de venda

Hoje há duas frases que não cabem juntas:

- "A escala nada tem a ver com contratar pela plataforma."
- "O diferencial é a escala que já abre as vagas para cobrir as lacunas."

A segunda é a que vende, e é exatamente a que um advogado da outra parte vai citar. Dá para manter o valor
comercial sem ela. A regra é: **vender cada produto pelo problema dele e apresentar a ponte como conveniência**.

| Evitar | Usar |
|---|---|
| "Feche sua escala com freelas" | "Monte e controle a escala da sua equipe" |
| "Cobertura 100% com diárias" | "Veja onde falta gente e quanto custa cada forma de resolver" |
| "Reduza a folha usando profissionais sob demanda" | "Para o imprevisto, encontre um profissional verificado em minutos" |
| "Vagas geradas automaticamente pela escala" | "Leve os dados da lacuna para o marketplace sem redigitar" |
| "Substitua faltas e folgas por freelas" | "Faltou alguém hoje? Publique um trabalho pontual" |

A palavra que nunca pode aparecer no material é **substituir** aplicada à equipe fixa.

## 5. Resolução

### 5.1 Separar de verdade os dois produtos

| Camada | Como fica |
|---|---|
| Plano e preço | A escala tem plano por colaborador. O marketplace sai da lista de recursos do plano: não tem mensalidade, cobra taxa por trabalho |
| Acesso | A empresa usa o marketplace **sem** assinar a escala (abre a vaga à mão) e usa a escala **sem** ativar o marketplace |
| Ativação | O marketplace é ativado à parte, com aceite dos termos próprios. Sem ativar, a escala não mostra nenhuma chamada para ele |
| Contrato | Dois termos: licença de software (escala) e intermediação (marketplace). Os termos 2.0 já cobrem o segundo; falta separar o primeiro |
| Nota fiscal | Duas notas com itens diferentes: licenciamento de software e intermediação. Nunca "fornecimento de mão de obra" (ver 2.6 do anexo) |
| Navegação | Áreas distintas no app. A escala fala de colaboradores e turnos. O marketplace fala de profissionais e trabalhos |
| Dados | O marketplace recebe da escala só data, horário, área e local. Nome da equipe, colaborador ausente e motivo ficam na escala |

### 5.2 Redesenhar a ponte para ser facilitação

1. **A escala mostra a lacuna de forma neutra:** "3 turnos sem cobertura", não "3 diárias faltando".
2. **A lacuna abre um menu de formas de resolver**, com as internas primeiro:
   - trocar folga entre colaboradores;
   - remanejar de outra equipe;
   - hora extra ou banco de horas;
   - contratar (fixo ou intermitente, ver [modulo-intermitente.md](modulo-intermitente.md));
   - publicar um trabalho pontual no marketplace, se ele estiver ativado.
3. **A ponte preenche um rascunho, não publica.** A empresa revisa cada vaga (serviço, valor, orientações) e
   confirma. Nada de publicar o mês inteiro num clique.
4. **O valor da diária é decidido na vaga**, não herdado das regras da equipe de CLTs.
5. **O profissional nunca vê** equipe, escala ou "cobertura". Ele vê um serviço, um dia e um valor.

### 5.3 Separar a lacuna imprevista da lacuna estrutural

É isto que resolve o risco B. Trabalho eventual, na leitura clássica, é o que nasce de um fato incerto e pontual.

| Tipo de lacuna | Exemplo | Como reconhecer no sistema | Ponte para o marketplace |
|---|---|---|---|
| Imprevista | Falta, atestado, afastamento | Surgiu **depois** de a escala ser publicada | Livre. É o caso de uso certo |
| Pico pontual | Data comemorativa, evento, inventário | A empresa aumentou a necessidade só naquele dia | Livre |
| Estrutural | "Todo sábado faltam 2", folga da 5x2 sem gente para repor | Já **nasce** na escala planejada e se repete | Primeiro as saídas formais. No máximo 3 semanas seguidas pela ponte; depois, só contratação ou intermitente |

Consequências:

- O cenário "Com cobertura" do planejador passa a se chamar "Custo de fechar a escala" e compara as formas:
  contratar, intermitente, hora extra. O freela não entra como forma de fechar o mês planejado.
- Concentrar as lacunas num dia continua útil para a empresa organizar a contratação. Só não pode ser o caminho
  para uma fila de freelas toda semana.
- A regra de "lacuna repetida por mais de 3 semanas" (item 4.3 do documento principal, ainda pendente) vira o
  ponto de corte.

**Custo comercial, dito com franqueza:** a mudança para a 5x2 cria justamente lacunas estruturais, e é aí que
estaria o maior volume do marketplace. Abrir mão disso dói. Mas é o uso que a Justiça mais facilmente reconhece
como vínculo, e o prejuízo cairia no cliente. O Módulo Intermitente é a forma de vender essa mesma dor com
segurança.

### 5.4 Guardar as provas da separação

- Registro de que a empresa **escolheu** o marketplace entre outras opções, vaga por vaga (quem confirmou, quando).
- Proporção de vagas criadas à mão e pela ponte. Um marketplace que só recebe vagas da escala parece um apêndice
  dela.
- Empresas que usam só um dos dois produtos. Cada uma é prova viva de que são independentes.
- Tipo de lacuna de cada vaga vinda da ponte (imprevista, pico, estrutural).

## 6. Ordem sugerida

| Prioridade | Mudança | Esforço |
|---|---|---|
| 1 | ✅ Trocar os textos: "diárias faltando", "Com cobertura", "Abrir vagas para as lacunas", comentário do código, docs públicas | Baixo |
| 2 | ✅ A ponte gera rascunho com revisão, em vez de publicar e avisar na hora (migração 24; registra quem publicou e quando) | Médio |
| 3 | ✅ Classificar a lacuna (imprevista, pico, estrutural) e aplicar o corte de 3 semanas (migração 20261220173148; `apps/api/app/scheduling/gaps.py`; dias de pico declarados pela empresa) | Médio |
| 4 | ✅ Tirar o marketplace dos recursos do plano; ativação e termos próprios; vaga manual sem plano de escala (migração 20261220180110; `marketplace.activations`; termos `marketplace` 1.0 com a seção 4 dos termos de uso) | Médio |
| 5 | ✅ Menu de formas de resolver a lacuna, com as internas primeiro (migração 20261220182858; `routers/gap_menu.py`; cada escolha em `scheduling.gap_resolutions`, o que também atende a 5.4) | Médio |
| 6 | ✅ Planejador comparando formas de fechar a escala: contratar, intermitente e hora extra, sem o marketplace (`closing_costs` em `apps/api/app/scheduling/planner.py`; premissas a confirmar com o contador) | Alto |
| 7 | 🟡 Duas notas e dois contratos: minutas e especificação prontas em `docs/juridico/`; decisões DEC-JUR-A, DEC-FIS-A e DEC-FIS-B na Central do projeto (migração 20261220184314). Decididas em 20/12 seguindo as recomendações (migração 20261220192001); falta a revisão do texto pelo advogado antes de publicar | Depende do contador e do advogado |

## 7. O que continua com o advogado

- Confirmar que a separação acima basta para afastar a leitura de empresa interposta. Não achei decisão sobre
  plataforma de diárias, então é avaliação de risco, não certeza.
- Dizer se a lacuna estrutural pode usar a ponte por algum período e qual. O corte de 3 semanas é prudência minha,
  não regra legal.
- Avaliar se cobrir **férias** (previsível, mas transitória) conta como imprevista ou estrutural. A Lei 6.019
  trata exatamente desse caso, então é o mais duvidoso.
- Revisar o material de venda final.
