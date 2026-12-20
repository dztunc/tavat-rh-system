-- DEC-FIN-F (decidida em 20/12/2026): upgrade de quem já paga gera uma cobrança avulsa da diferença, proporcional
-- aos dias que faltam até o próximo vencimento, e o plano novo vale quando ela for paga. Só registro na Central:
-- a implementação vem depois dos centavos (Fase 2, etapa 3), porque o pro rata é cálculo de dinheiro.

update platform.project_items set status = 'decided', decision_option = 'cobranca-avulsa',
  decided_at = now(), updated_at = now(),
  decision_md = 'Upgrade de cliente que já paga gera na hora uma cobrança avulsa da diferença, proporcional aos dias '
             || 'até o próximo vencimento (pro rata). O plano novo vale quando essa cobrança for paga (o webhook aplica a '
             || 'mudança pendente, como na DEC-FIN-B). A mensalidade seguinte já vem com o valor novo. Downgrade continua '
             || 'esperando o próximo vencimento, sem crédito. Implementação depois dos centavos (Fase 2, etapa 3), '
             || 'com cálculo em centavos e teste de arredondamento.',
  blocks = null
where code = 'DEC-FIN-F';
