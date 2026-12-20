-- Central do projeto: riscos corrigidos pela Fase 0.5 do financeiro (migration 031 e código da mesma entrega).
-- A RISK-FIN-R2 (assinatura ativa antes do pagamento) segue aberta: depende da decisão DEC-FIN-B.
update platform.project_items i set status = 'resolved', updated_at = now(),
  body_md = coalesce(i.body_md || E'\n\n', '') || '**Resolvido na Fase 0.5.** ' || v.how
from (values
  ('RISK-FIN-R1', 'BILLING_PROVIDER explícito; em produção a API e o worker não sobem com simulado, sandbox, sem chave, sem token do webhook ou com gateway desconhecido (payments.check_config).'),
  ('RISK-FIN-R3', 'Cada chamada ao Asaas grava a intenção antes e o resultado depois (billing.provider_operations), fora de transação. Timeout = unknown; a próxima tentativa concilia pelo externalReference antes de criar. Duas contratações ao mesmo tempo: a segunda recebe 409.'),
  ('RISK-FIN-R4', 'Webhook com transições permitidas. Regressão (ex.: pendente depois de pago) não muda o estado; transição duvidosa consulta o Asaas. Evento antigo não sobrescreve valores.'),
  ('RISK-FIN-R5', 'Evento sem assinatura correspondente fica pendente e é reprocessado pelo worker a cada 2 minutos (até 14 dias) e logo após a gravação da assinatura. A fatura passa a receber o subscription_id quando ele aparece.'),
  ('RISK-FIN-R6', 'grace_until gravado na entrada em atraso (webhook e backoffice). billing.entitlements(), a tela e o aviso só leem essa data, pelo relógio do banco.'),
  ('RISK-FIN-R7', 'A configuração fiscal virou operação própria, registrada; se falhar, a assinatura continua e a falha fica gravada para refazer.'),
  ('RISK-FIN-R8', 'APP_ENV passou a ter production como padrão; recursos de teste só ligam com development declarado. A rota de simulação nem é registrada fora do desenvolvimento.')
) as v(code, how)
where i.code = v.code;
