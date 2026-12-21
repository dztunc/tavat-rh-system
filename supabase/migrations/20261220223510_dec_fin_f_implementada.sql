-- Central do projeto: DEC-FIN-F implementada (cobrança avulsa da diferença do upgrade).

update platform.project_items set updated_at = now(),
  body_md = coalesce(body_md || E'\n\n', '')
         || '**Implementada (20/12/2026).** Cliente ativo que sobe de valor recebe uma cobrança avulsa da diferença '
         || 'proporcional aos dias até o próximo vencimento (centavos, meio para cima). Paga, o plano novo vale na hora. '
         || 'Vencida, a assinatura não entra em atraso. Mudança nova ou mensalidade nova paga antes cancela a avulsa. '
         || 'Abaixo de BILLING_MIN_CHARGE_CENTS (R$ 5,00) não há avulsa. Ver docs/financial/TO-BE.md e '
         || 'tests/financial/test_dec_fin_f.py.'
where code = 'DEC-FIN-F';
