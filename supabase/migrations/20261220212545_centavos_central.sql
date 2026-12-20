-- Central do projeto: andamento do RISK-FIN-R11 depois da entrega 1 dos centavos (Fase 2, etapa 3).

update platform.project_items set status = 'in_progress', updated_at = now(),
  body_md = coalesce(body_md || E'\n\n', '')
         || '**Entrega 1 feita (20/12/2026).** A cobrança (planos, assinaturas, faturas e webhook) calcula e grava em '
         || 'centavos (`*_cents`, bigint). O Python usa `app/financial/money.py` (reais → centavos uma vez, meio para cima). '
         || 'O JSON da tela continua em reais. Um gatilho mantém as colunas em reais iguais para quem ainda as lê.' || E'\n\n'
         || '**Falta.** Entrega 2: funções `platform.admin_overview` e `admin_tenants`, onboarding e assistente do backoffice '
         || 'leem centavos; colunas em reais e gatilhos saem. Fora da cobrança: `engagements.agreed_rate`, `company_owes`, '
         || '`marketplace.opportunities.daily_rate` e `reserves.fee` (frente do marketplace) passam a centavos na Fase 5, '
         || 'junto com a cobrança da taxa e do repasse.'
where code = 'RISK-FIN-R11';
