Agora entendi a dimensão real da Tavat, Tirão. Você não está construindo simplesmente um SaaS de gestão de escalas. Está construindo uma **plataforma de gestão e comercialização de capacidade de trabalho**.

A gestão de escalas é a porta de entrada para as empresas. O marketplace é o mecanismo que conecta a demanda dessas empresas à disponibilidade dos profissionais.

Essa combinação é muito mais interessante comercialmente do que os dois produtos funcionando de maneira independente.

# **1. O ecossistema Tavat**

| Produto             | Público                                | Modelo de receita       |
| ------------------- | -------------------------------------- | ----------------------- |
| Tavat Empresas      | Empresas, RH e gerentes                | Assinatura SaaS         |
| Tavat Profissionais | Profissionais autônomos                | Comissão sobre serviços |
| Marketplace         | Conexão entre empresas e profissionais | Receita transacional    |

Estou utilizando esses nomes como nomenclatura provisória para organizar a arquitetura.

# **2. O grande diferencial do negócio**

Um marketplace tradicional precisa convencer empresas a cadastrarem oportunidades e profissionais a procurarem por elas.

A Tavat pode identificar a demanda dentro do próprio sistema de gestão de escalas.

Imagine uma empresa utilizando a plataforma:

**Escala de sábado — Unidade Goiânia**

Cobertura insuficiente

Necessários

# **30**

Disponíveis

# **24**

Déficit

# **6**

**18 profissionais compatíveis na região**

Exemplo fictício de disponibilidade no marketplace.

Buscar cobertura no marketplace

Simulação da experiência do gerente.

O gerente identifica a necessidade, publica uma oportunidade, encontra profissionais disponíveis, contrata e acompanha a execução.

Do outro lado, o profissional monetiza seu tempo livre.

**Você está criando demanda dentro de um produto e atendendo essa demanda com o outro.**

# **3. O ciclo de crescimento da Tavat**

O SaaS pode funcionar como seu canal de aquisição de empresas para o marketplace. Se conseguir gerar liquidez suficiente nas regiões atendidas, você começa a construir um efeito de rede.

# **4. A arquitetura precisa considerar os dois produtos**

Isso muda algumas decisões da nossa conversa anterior.

Eu manteria o Supabase Local, Supabase Cloud e Hostinger, mas separaria os domínios de negócio desde o início.

\#chatgpt-mermaid-\_r_1ui\_{font-family:-apple-system-body,ui-sans-serif,-apple-system,system-ui,"Segoe UI",Helvetica,"Apple Color Emoji",Arial,sans-serif,"Segoe UI Emoji","Segoe UI Symbol";font-size:16px;fill:rgb(237, 237, 237);}@keyframes edge-animation-frame{from{stroke-dashoffset:0;}}@keyframes dash{to{stroke-dashoffset:0;}}#chatgpt-mermaid-\_r_1ui\_ .edge-animation-slow{stroke-dasharray:9,5!important;stroke-dashoffset:900;animation:dash 50s linear infinite;stroke-linecap:round;}#chatgpt-mermaid-\_r_1ui\_ .edge-animation-fast{stroke-dasharray:9,5!important;stroke-dashoffset:900;animation:dash 20s linear infinite;stroke-linecap:round;}#chatgpt-mermaid-\_r_1ui\_ .error-icon{fill:rgb(48, 48, 48);}#chatgpt-mermaid-\_r_1ui\_ .error-text{fill:rgb(237, 237, 237);stroke:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_1ui\_ .edge-thickness-normal{stroke-width:1px;}#chatgpt-mermaid-\_r_1ui\_ .edge-thickness-thick{stroke-width:3.5px;}#chatgpt-mermaid-\_r_1ui\_ .edge-pattern-solid{stroke-dasharray:0;}#chatgpt-mermaid-\_r_1ui\_ .edge-thickness-invisible{stroke-width:0;fill:none;}#chatgpt-mermaid-\_r_1ui\_ .edge-pattern-dashed{stroke-dasharray:3;}#chatgpt-mermaid-\_r_1ui\_ .edge-pattern-dotted{stroke-dasharray:2;}#chatgpt-mermaid-\_r_1ui\_ .marker{fill:rgb(175, 175, 175);stroke:rgb(175, 175, 175);}#chatgpt-mermaid-\_r_1ui\_ .marker.cross{stroke:rgb(175, 175, 175);}#chatgpt-mermaid-\_r_1ui\_ svg{font-family:-apple-system-body,ui-sans-serif,-apple-system,system-ui,"Segoe UI",Helvetica,"Apple Color Emoji",Arial,sans-serif,"Segoe UI Emoji","Segoe UI Symbol";font-size:16px;}#chatgpt-mermaid-\_r_1ui\_ p{margin:0;}#chatgpt-mermaid-\_r_1ui\_ .label{font-family:-apple-system-body,ui-sans-serif,-apple-system,system-ui,"Segoe UI",Helvetica,"Apple Color Emoji",Arial,sans-serif,"Segoe UI Emoji","Segoe UI Symbol";color:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_1ui\_ .cluster-label text{fill:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_1ui\_ .cluster-label span{color:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_1ui\_ .cluster-label span p{background-color:transparent;}#chatgpt-mermaid-\_r_1ui\_ .label text,#chatgpt-mermaid-\_r_1ui\_ span{fill:rgb(237, 237, 237);color:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_1ui\_ .node rect,#chatgpt-mermaid-\_r_1ui\_ .node circle,#chatgpt-mermaid-\_r_1ui\_ .node ellipse,#chatgpt-mermaid-\_r_1ui\_ .node polygon,#chatgpt-mermaid-\_r_1ui\_ .node path{fill:rgb(9, 23, 44);stroke:rgb(31, 78, 148);stroke-width:1px;}#chatgpt-mermaid-\_r_1ui\_ .rough-node .label text,#chatgpt-mermaid-\_r_1ui\_ .node .label text,#chatgpt-mermaid-\_r_1ui\_ .image-shape .label,#chatgpt-mermaid-\_r_1ui\_ .icon-shape .label{text-anchor:middle;}#chatgpt-mermaid-\_r_1ui\_ .node .katex path{fill:#000;stroke:#000;stroke-width:1px;}#chatgpt-mermaid-\_r_1ui\_ .rough-node .label,#chatgpt-mermaid-\_r_1ui\_ .node .label,#chatgpt-mermaid-\_r_1ui\_ .image-shape .label,#chatgpt-mermaid-\_r_1ui\_ .icon-shape .label{text-align:center;}#chatgpt-mermaid-\_r_1ui\_ .node.clickable{cursor:pointer;}#chatgpt-mermaid-\_r_1ui\_ .root .anchor path{fill:rgb(175, 175, 175)!important;stroke-width:0;stroke:rgb(175, 175, 175);}#chatgpt-mermaid-\_r_1ui\_ .arrowheadPath{fill:rgb(175, 175, 175);}#chatgpt-mermaid-\_r_1ui\_ .edgePath .path{stroke:rgb(175, 175, 175);stroke-width:1px;}#chatgpt-mermaid-\_r_1ui\_ .flowchart-link{stroke:rgb(175, 175, 175);fill:none;}#chatgpt-mermaid-\_r_1ui\_ .edgeLabel{background-color:rgb(0, 0, 0);text-align:center;}#chatgpt-mermaid-\_r_1ui\_ .edgeLabel p{background-color:rgb(0, 0, 0);}#chatgpt-mermaid-\_r_1ui\_ .edgeLabel rect{opacity:0.5;background-color:rgb(0, 0, 0);fill:rgb(0, 0, 0);}#chatgpt-mermaid-\_r_1ui\_ .labelBkg{background-color:rgba(0, 0, 0, 0.5);}#chatgpt-mermaid-\_r_1ui\_ .cluster rect{fill:rgb(48, 48, 48);stroke:rgba(255, 255, 255, 0.15);stroke-width:1px;}#chatgpt-mermaid-\_r_1ui\_ .cluster text{fill:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_1ui\_ .cluster span{color:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_1ui\_ div.mermaidTooltip{position:absolute;text-align:center;max-width:200px;padding:2px;font-family:-apple-system-body,ui-sans-serif,-apple-system,system-ui,"Segoe UI",Helvetica,"Apple Color Emoji",Arial,sans-serif,"Segoe UI Emoji","Segoe UI Symbol";font-size:12px;background:rgb(48, 48, 48);border:1px solid rgba(255, 255, 255, 0.15);border-radius:2px;pointer-events:none;z-index:100;}#chatgpt-mermaid-\_r_1ui\_ .flowchartTitleText{text-anchor:middle;font-size:18px;fill:rgb(237, 237, 237);}#chatgpt-mermaid-\_r_1ui\_ rect.text{fill:none;stroke-width:0;}#chatgpt-mermaid-\_r_1ui\_ .icon-shape,#chatgpt-mermaid-\_r_1ui\_ .image-shape{background-color:rgb(0, 0, 0);text-align:center;}#chatgpt-mermaid-\_r_1ui\_ .icon-shape p,#chatgpt-mermaid-\_r_1ui\_ .image-shape p{background-color:rgb(0, 0, 0);padding:2px;}#chatgpt-mermaid-\_r_1ui\_ .icon-shape .label rect,#chatgpt-mermaid-\_r_1ui\_ .image-shape .label rect{opacity:0.5;background-color:rgb(0, 0, 0);fill:rgb(0, 0, 0);}#chatgpt-mermaid-\_r_1ui\_ .label-icon{display:inline-block;height:1em;overflow:visible;vertical-align:-0.125em;}#chatgpt-mermaid-\_r_1ui\_ .node .label-icon path{fill:currentColor;stroke:revert;stroke-width:revert;}#chatgpt-mermaid-\_r_1ui\_ .node .neo-node{stroke:rgb(31, 78, 148);}#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].node rect,#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].cluster rect,#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].node polygon{stroke:url(#chatgpt-mermaid-\_r_1ui\_-gradient);filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].swimlane.cluster rect{filter:none;}#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].node path{stroke:url(#chatgpt-mermaid-\_r_1ui\_-gradient);stroke-width:1px;}#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].node .outer-path{filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].node .neo-line path{stroke:rgb(31, 78, 148);filter:none;}#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].node circle{stroke:url(#chatgpt-mermaid-\_r_1ui\_-gradient);filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].node circle .state-start{fill:#000000;}#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].icon-shape .icon{fill:url(#chatgpt-mermaid-\_r_1ui\_-gradient);filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_1ui\_ [data-look="neo"].icon-shape .icon-neo path{stroke:url(#chatgpt-mermaid-\_r_1ui\_-gradient);filter:drop-shadow( 1px 2px 2px rgba(185,185,185,1));}#chatgpt-mermaid-\_r_1ui\_ .node text{font-size:14px;font-weight:600;letter-spacing:normal;fill:rgb(153, 206, 255);}#chatgpt-mermaid-\_r_1ui\_ .edgeLabels text{font-size:13px;font-weight:600;letter-spacing:-0.08px;fill:rgb(153, 206, 255);}#chatgpt-mermaid-\_r_1ui\_ .node tspan[font-weight="normal"],#chatgpt-mermaid-\_r_1ui\_ .edgeLabels tspan[font-weight="normal"]{font-weight:600;}#chatgpt-mermaid-\_r_1ui\_ .edgeLabel .label rect{opacity:1;rx:13px;ry:13px;fill:rgb(0, 14, 26);stroke:rgb(26, 62, 95);stroke-width:1px;}#chatgpt-mermaid-\_r_1ui\_ .node rect,#chatgpt-mermaid-\_r_1ui\_ .node circle,#chatgpt-mermaid-\_r_1ui\_ .node ellipse,#chatgpt-mermaid-\_r_1ui\_ .node polygon,#chatgpt-mermaid-\_r_1ui\_ .node path{fill:rgb(0, 40, 77);stroke:rgba(255, 255, 255, 0.1);stroke-width:1px;}#chatgpt-mermaid-\_r_1ui\_ .node rect{rx:16px;ry:16px;}#chatgpt-mermaid-\_r_1ui\_ .mermaid-decision .label-container{fill:rgb(0, 14, 26);stroke:rgb(26, 62, 95);stroke-dasharray:2,2;}#chatgpt-mermaid-\_r_1ui\_ .edgePaths .flowchart-link{stroke:rgb(175, 175, 175);stroke-width:1px;stroke-linecap:round;stroke-linejoin:round;}#chatgpt-mermaid-\_r_1ui\_ .marker{fill:rgb(175, 175, 175);stroke:rgb(175, 175, 175);}#chatgpt-mermaid-\_r_1ui\_ :root{--mermaid-font-family:-apple-system-body,ui-sans-serif,-apple-system,system-ui,"Segoe UI",Helvetica,"Apple Color Emoji",Arial,sans-serif,"Segoe UI Emoji","Segoe UI Symbol";}Tavat EmpresasAPI GatewayTavat ProfissionaisTavat AdminIdentidade centralGestão de escalasMarketplaceMatchingPagamentosNotificaçõesSupabase PostgreSQLProvedor de pagamentos

Inicialmente, não criaria microserviços independentes para tudo. Utilizaria um **monólito modular**, com workers separados para processamentos pesados.

## **Schemas do PostgreSQL**

| Schema          | Responsabilidade                     |
| --------------- | ------------------------------------ |
| `identity`      | Identidade central e permissões      |
| `platform`      | Clientes e configurações             |
| `organization`  | Empresas, unidades e equipes         |
| `workforce`     | Funcionários e contratos             |
| `scheduling`    | Escalas, jornadas e folgas           |
| `professionals` | Perfis profissionais independentes   |
| `availability`  | Dias e horas disponíveis             |
| `marketplace`   | Oportunidades e candidaturas         |
| `matching`      | Compatibilidade e classificação      |
| `engagements`   | Contratações e execução dos serviços |
| `reputation`    | Avaliações e reputação               |
| `financial`     | Transações, comissões e repasses     |
| `billing`       | Assinaturas do SaaS                  |
| `compliance`    | Regras e documentação                |
| `notification`  | Comunicação                          |
| `audit`         | Rastreabilidade                      |
| `integration`   | Integrações externas                 |

# **5. Uma decisão fundamental sobre identidade**

**Um profissional não pode pertencer exclusivamente a um tenant.**

Imagine uma pessoa que trabalha na empresa A, utiliza a Tavat para consultar sua escala e deseja prestar um serviço para a empresa B durante seu tempo livre.

Ela deve possuir uma única identidade na plataforma.

**João da Silva**

Identidade única Tavat

**Funcionário — Empresa A**

Consulta sua escala de trabalho.

**Profissional independente**

Disponibiliza dias e horários livres.

**Prestador de serviço — Empresa B**

Executa um serviço contratado pelo marketplace.

A identidade é global. Os vínculos empregatícios são privados e pertencem às respectivas empresas. O perfil profissional é independente, e sua disponibilidade somente deve ser compartilhada mediante autorização.

Isso evita que você tenha que reconstruir a autenticação futuramente.

# **6. O profissional comercializa seu tempo**

Eu não limitaria a plataforma a profissões específicas.

A unidade econômica fundamental da Tavat é a disponibilidade de um profissional qualificado.

O profissional informa:

- Área de atuação e competências.
- Região e distância que aceita percorrer.
- Dias e horários disponíveis.
- Valor pretendido por hora ou diária.
- Experiência e certificações.
- Preferências de trabalho.

A empresa informa a necessidade, localização, competências exigidas, duração do serviço e valor oferecido.

O matching conecta essas duas pontas.

# **7. Modelo financeiro combinado**

Considerando a comissão de 15% que você está planejando para a Tavat, podemos simular as duas fontes de receita simultaneamente.

### **Simulador de receita mensal Tavat**

Funcionários no SaaS

**5.000**

Mensalidade por funcionário

**R$ 5,00**

Serviços realizados por mês

**1.000**

Valor médio do serviço

**R$ 180,00**

Comissão Tavat

**15%**

Receita bruta mensal estimada

# **R$ 52.000,00**

Receita SaaS

**R$ 25.000,00**

Receita marketplace

**R$ 27.000,00**

Volume transacionado (GMV)

**R$ 180.000,00**

Receita bruta anualizada

**R$ 624.000,00**

Simulação hipotética. Não representa lucro líquido e não desconta impostos, taxas de pagamento, estornos, suporte ou despesas operacionais.

## **Projeção ilustrativa de crescimento**

| Indicador            | Inicial       | Crescimento    | Escala         |
| -------------------- | ------------- | -------------- | -------------- |
| Funcionários no SaaS | 5.000         | 25.000         | 50.000         |
| Serviços mensais     | 1.000         | 5.000          | 10.000         |
| Ticket médio         | R$ 180        | R$ 180         | R$ 180         |
| GMV mensal           | R$ 180 mil    | R$ 900 mil     | R$ 1,8 mi      |
| Receita SaaS         | R$ 12.500     | R$ 62.500      | R$ 125.000     |
| Comissão marketplace | R$ 27.000     | R$ 135.000     | R$ 270.000     |
| **Receita mensal**   | **R$ 39.500** | **R$ 197.500** | **R$ 395.000** |

Esses volumes de serviços são hipóteses comerciais, não previsões de demanda validada.

# **8. O que muda na infraestrutura?**

Agora temos componentes que não estavam contemplados na arquitetura inicial.

| Componente                | Tecnologia sugerida                |
| ------------------------- | ---------------------------------- |
| Banco principal           | Supabase PostgreSQL                |
| Desenvolvimento           | Supabase Local                     |
| Autenticação central      | Supabase Auth                      |
| Busca geográfica          | PostGIS                            |
| Matching profissional     | PostgreSQL + worker Python         |
| Otimização de escalas     | OR-Tools                           |
| Cache                     | Redis                              |
| Filas                     | Redis + worker ou fila persistente |
| Pagamentos e split        | PSP especializado em marketplaces  |
| Documentação profissional | Supabase Storage privado           |
| Notificações              | E-mail, push e WhatsApp            |
| Auditoria financeira      | Ledger transacional                |
| Aplicação                 | Hostinger VPS                      |
| Proteção                  | Cloudflare                         |

Continuo considerando a infraestrutura híbrida suficiente para o lançamento. Entretanto, o marketplace acrescenta exigências de segurança financeira, prevenção de fraudes, verificação de identidade e tratamento de pagamentos.

Também existe uma questão jurídica importante: cobrir folgas de funcionários com profissionais autônomos não elimina automaticamente o risco de caracterização de vínculo empregatício. O modelo operacional precisa ser validado juridicamente, especialmente quanto à subordinação, habitualidade e autonomia efetiva do prestador.

# **9. Estratégia de lançamento**

Eu utilizaria o primeiro cliente de 5 mil funcionários como âncora para desenvolver o ecossistema.

1. **Fase 1 — SaaS de escalas**

   Implantar o sistema de RH, cadastrar funcionários e identificar necessidades reais de cobertura.
2. **Fase 2 — Cadastro de profissionais**

   Formar uma base de profissionais por região, competência e disponibilidade.
3. **Fase 3 — Marketplace controlado**

   Permitir que empresas piloto publiquem oportunidades e contratem profissionais.
4. **Fase 4 — Monetização transacional**

   Automatizar pagamentos, comissões, repasses, avaliações e resolução de disputas.
5. **Fase 5 — Inteligência operacional**

   Antecipar déficits de cobertura, sugerir profissionais e otimizar escalas automaticamente.

# **10. Posicionamento da Tavat**

Eu não posicionaria a Tavat exclusivamente como uma solução para a escala 5x2. A escala 5x2 é uma oportunidade de entrada no mercado, não precisa ser o limite do negócio.

A visão maior poderia ser:

> **Tavat — Conectamos a necessidade das empresas à disponibilidade dos profissionais.**

**Para empresas**

Organize suas equipes. Encontre profissionais quando precisar.

**Para profissionais**

Seu tempo tem valor. Transforme sua disponibilidade em renda.

A analogia com o iFood faz sentido pela dinâmica de marketplace bilateral. Entretanto, a Tavat possui uma característica adicional: seu próprio software de gestão pode identificar e gerar oportunidades para o marketplace.

**O SaaS gera receita recorrente. O marketplace gera receita transacional. A integração entre os dois pode construir uma vantagem competitiva.**

Eu levaria essa visão ao Claude agora, antes de finalizar a modelagem do banco, principalmente para garantir que a identidade dos profissionais seja global e independente dos tenants empresariais. Ainda não examinei a implementação existente, portanto essa é a arquitetura conceitual que deverá orientar a revisão, e não uma afirmação de que o código atual já esteja preparado para ela.