-- Prioridade 7 do estudo escala × marketplace: dois contratos e duas notas, preparados para o advogado e o contador.
-- As minutas e a especificação ficam em docs/juridico/. Aqui só entram as decisões pendentes na Central do projeto.

insert into platform.project_items (code, kind, area, title, summary, impact, blocks, options, status, priority, related, source, body_md) values

('DEC-JUR-A', 'decision', 'juridico', 'Separar o contrato da escala (licença de software) do contrato do marketplace (intermediação)?',
 'Hoje os termos de uso 2.1 juntam conta, planos da escala e a intermediação (seção 4). A minuta propõe três peças: termos de uso só da plataforma, licença de uso para quem assina a escala e termos do marketplace 2.0 com a taxa cobrada da empresa.',
 'Termos de uso 2.1 e termos do marketplace 1.0 publicados; aceite no cadastro e na ativação do marketplace.',
 'Publicação da licença da escala (precisa do tipo "license" em platform.legal_documents) e dos termos do marketplace 2.0.',
 '[{"key":"tres-pecas","label":"Três peças separadas","recommended":true,
    "description":"Termos de uso (conta e uso), licença da escala e termos do marketplace. Cada produto com o seu contrato, como pede o estudo."},
   {"key":"manter","label":"Manter os termos de uso como estão","recommended":false,
    "description":"Menos aceites para o cliente, mas o contrato continua misturando software e intermediação."}]',
 'open', 'high', '{DEC-FIS-A,DEC-FIS-B}', 'docs/estudo-escala-e-marketplace.md, seção 6, prioridade 7',
 $md$
## Material para revisão

- `docs/juridico/minuta-licenca-escala.md`: licença de uso do software de escala. Cláusulas 1.3 e 1.4 dizem que a
  Tavat não fornece pessoas e que o marketplace é outro produto.
- `docs/juridico/minuta-intermediacao-marketplace.md`: termos do marketplace 2.0, com a taxa cobrada da empresa
  por cima da diária e a nota só da taxa.

## Perguntas ao advogado

1. A separação basta para afastar a leitura de empresa interposta (Lei 6.019, Súmula 331)?
2. O corte de 3 semanas para a lacuna estrutural ir ao marketplace é adequado?
3. Cláusulas de operador de dados (LGPD) na licença da escala.
$md$),

('DEC-FIS-A', 'decision', 'fiscal', 'Qual item da LC 116 usar na nota da mensalidade da escala?',
 'A nota da assinatura já é ligada pelo financeiro a cada pagamento, com o nome "Licenciamento de software (SaaS)", mas o código do serviço (ASAAS_NFSE_SERVICE_CODE) está vazio.',
 'FiscalPort.configure_invoice e as variáveis ASAAS_NFSE_* do financeiro.',
 'Emissão automática da nota da mensalidade.',
 '[{"key":"1.05","label":"1.05: licenciamento ou cessão de direito de uso de programas","recommended":true,
    "description":"Descreve o que a Tavat vende na escala: licença de uso de software."},
   {"key":"1.03","label":"1.03: processamento, armazenamento ou hospedagem de dados","recommended":false,
    "description":"Usado por alguns municípios para SaaS. Avaliar a alíquota local."}]',
 'open', 'medium', '{DEC-JUR-A}', 'docs/juridico/notas-fiscais.md',
 $md$
Ver `docs/juridico/notas-fiscais.md`, nota 1. O contador confirma o item, o município de incidência e a alíquota.
$md$),

('DEC-FIS-B', 'decision', 'fiscal', 'Qual item da LC 116 usar na nota da taxa do marketplace, e quem é o tomador?',
 'A nota da Tavat no marketplace é só da taxa de intermediação, emitida para a empresa que paga a taxa. Nunca 17.04 ou 17.05 (mão de obra). A diária tem documento do próprio profissional.',
 'Modelo de intermediação (anexo, 2.6) e a cobrança da taxa na Fase 5 do financeiro.',
 'Nota da taxa do marketplace (ainda não existe) e o recibo de autônomo do profissional pessoa física.',
 '[{"key":"10.02","label":"10.02: intermediação de contratos quaisquer","recommended":true,
    "description":"A Tavat aproxima empresa e profissional para um contrato de prestação de serviço."},
   {"key":"10.05","label":"10.05: intermediação não abrangida em outros itens","recommended":false,
    "description":"Alternativa genérica, se o município não aceitar a 10.02."}]',
 'open', 'medium', '{DEC-JUR-A,DEC-FIN-E,ADR-015}', 'docs/juridico/notas-fiscais.md',
 $md$
Ver `docs/juridico/notas-fiscais.md`, nota 2 e "Perguntas para o contador". Ponto sensível: se a empresa precisa
reter INSS sobre a diária paga a pessoa física, o preço final muda e precisa aparecer antes de publicar a vaga.
$md$);
