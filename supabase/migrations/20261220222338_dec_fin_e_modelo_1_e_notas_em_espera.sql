-- Decisões do usuário em 20/12/2026: repasse pelo modelo 1 no início (risco assumido), modelo 2 como destino;
-- notas fiscais prontas, mas desligadas enquanto a conta do Asaas é sandbox e em CPF; valores numa conversa própria.

update platform.project_items set status = 'decided', decision_option = 'pix-tavat',
  decided_at = now(), updated_at = now(),
  decision_md = 'Começar pelo modelo 1: o dinheiro entra na conta da Tavat e a Tavat repassa ao profissional por Pix. '
             || 'O risco regulatório (RISK-FIN-R13) foi assumido conscientemente para o início. Destino: modelo 2, com '
             || 'subcontas invisíveis (shadow) criadas por API no Asaas para cada profissional, o que tira o dinheiro de '
             || 'terceiros da conta da Tavat. O repasse fica atrás de uma porta (PayoutPort) para trocar de modelo sem '
             || 'refazer o marketplace. O cadastro do profissional já tem os dados que as subcontas pedem.',
  blocks = null
where code = 'DEC-FIN-E';

update platform.project_items set status = 'accepted', updated_at = now(),
  body_md = coalesce(body_md || E'\n\n', '')
         || '**Risco assumido (20/12/2026).** O usuário decidiu começar pelo modelo 1 sabendo do risco. Mitigação: '
         || 'PayoutPort desde o início e migração para o modelo 2 (subcontas shadow por API) assim que estiver '
         || 'homologado. O parecer jurídico continua recomendado antes de operar com volume real.'
where code = 'RISK-FIN-R13';

update platform.project_items set updated_at = now(),
  body_md = coalesce(body_md || E'\n\n', '')
         || '**Exceção temporária (DEC-FIN-E, 20/12/2026).** No início a Tavat recebe e repassa (modelo 1), com o risco '
         || 'assumido em RISK-FIN-R13. Este ADR continua valendo como destino: split e subcontas (modelo 2).'
where code = 'ADR-015';

update platform.project_items set updated_at = now(),
  body_md = coalesce(body_md || E'\n\n', '')
         || '**Em espera (20/12/2026).** A conta do Asaas é sandbox e em CPF: a nota fica pronta no código, mas desligada '
         || '(ASAAS_NFSE_SERVICE_CODE vazio). Liga quando houver conta com CNPJ e dados fiscais.'
where code in ('DEC-FIS-A', 'DEC-FIS-B');
