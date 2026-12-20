-- DEC-FIN-E: pesquisa na documentação pública do Asaas (20/12/2026), pedida na orientação registrada no item.
-- O item volta para "em discussão" com caminhos reais; a orientação anterior fica guardada no texto.

update platform.project_items set
  status = 'in_progress',
  summary = 'Sim, pela documentação: a Conta Escrow do Asaas retém o valor (inclusive o split do freelancer) por até 45 dias '
         || 'e a Tavat libera pela API quando o serviço for concluído. Faltam respostas do Asaas sobre devolução ao pagador, '
         || 'prazo acima de 45 dias, custo e enquadramento regulatório.',
  impact = 'Desenho do marketplace financeiro (Fase 5), cadastro do freelancer (precisa de subconta Asaas com KYC próprio) '
        || 'e o modelo de intermediação.',
  blocks = 'Fase 5: marketplace.',
  options = '[
    {"key":"escrow-asaas","label":"Conta Escrow do Asaas","recommended":true,
     "description":"A cobrança da empresa sai de uma subconta da Tavat com Conta Escrow, com split para a subconta do freelancer. O valor fica retido e a Tavat libera pela API quando o serviço é concluído. Liberação automática no prazo configurado (máximo de 45 dias). Mensalidade por subconta com escrow."},
    {"key":"cobrar-depois","label":"Cobrar a empresa só depois do serviço","recommended":false,
     "description":"Nada é retido: a cobrança com split é criada quando o serviço é concluído e o repasse acontece na confirmação do pagamento. Mais simples, mas o risco de a empresa não pagar fica com a Tavat e o freelancer."},
    {"key":"split-no-ato","label":"Split no pagamento, sem retenção","recommended":false,
     "description":"A empresa paga antes e o freelancer recebe na confirmação. Se o serviço não acontecer, recuperar o valor vira estorno ou cobrança manual."},
    {"key":"repasse-manual","label":"Tavat recebe tudo e transfere depois","recommended":false,
     "description":"Tecnicamente simples (transferência entre contas), mas a Tavat passa a guardar dinheiro de terceiros: risco de custódia e regulatório. Exige parecer jurídico."}
  ]'::jsonb,
  decision_option = null, decided_at = null, decided_by = null, decision_md = null,
  related = '{ADR-015,ADR-002}',
  source = 'Análise V3.1, seção 8; pesquisa na documentação do Asaas em 20/12/2026',
  updated_at = now(),
  body_md = $md$
## Orientação registrada antes da pesquisa

Tânia Tavat (20/12/2026): "Faça uma pesquisa na documentação e verifique se conseguimos responder essa sem acessar o Asaas."

## O que a documentação do Asaas responde

**Conta Escrow (garantia)**
- Retém temporariamente o valor recebido por uma **subconta** até a garantia ser encerrada. Enquanto isso, o valor não fica disponível no saldo.
- É configurada **por subconta**, pela API e com a chave da conta principal: `POST /v3/accounts/{id}/escrow` ou `POST /v3/accounts/escrow` (padrão para todas). Campos: `enabled`, `isFeePayer`, `daysToExpire`.
- `daysToExpire`: prazo até a liberação automática, **no máximo 45 dias**.
- **Liberação manual:** `GET /v3/payments/{id}/escrow` traz o id da garantia; depois `POST /v3/escrow/{id}/finish`, com a chave da conta principal e a permissão `ESCROW:WRITE`. É imediata e definitiva.
- Vale só para cobranças recebidas **depois** da habilitação. Desabilitar libera todas as garantias da subconta.
- **Split + escrow:** a retenção depende da Conta Escrow da subconta **emissora** da cobrança. O valor que vai para o freelancer por split também fica retido, sem configurar nada na conta dele.
- **Sem webhook de garantia:** é preciso consultar o objeto escrow para saber se o valor ainda está retido. `PAYMENT_SPLIT_DONE` não confirma que o valor está disponível.
- **Custo:** mensalidade por subconta com escrow habilitado, a partir do dia seguinte à ativação. O valor não está na documentação.

**Split**
- O recebedor é identificado por `walletId`, ou seja, precisa ter conta ou subconta Asaas. A própria conta emissora não entra no split.
- Estorno ou chargeback da cobrança **estorna também o split** em todas as contas que receberam.
- Split acima do valor líquido bloqueia a cobrança (`PAYMENT_SPLIT_DIVERGENCE_BLOCK`), com prazo para corrigir.

**Subcontas (freelancers)**
- Só uma conta principal **PJ** cria subcontas (Resoluções Conjuntas 16 e 17 do BC). `POST /v3/accounts` devolve `apiKey`, que só aparece nessa resposta, e `walletId`.
- O KYC é feito pelo próprio Asaas: documentos via `onboardingUrl` ou API (`/v3/myAccount/documents`).
- O modelo BaaS precisa ser **alinhado antes com o gerente de contas**.
- **Período de avaliação em produção:** até 10 subcontas, R$ 2.000 em cobranças por subconta, por até 60 dias.

## O que só o Asaas (ou o jurídico) responde

1. Como a Conta Escrow é liberada para a conta principal da Tavat e quanto custa por subconta.
2. Dá para reter por mais de 45 dias, ou renovar a garantia?
3. Se o serviço for cancelado, como **devolver à empresa** um valor ainda em garantia (estorno com escrow ativo)?
4. Chargeback ou estorno depois da liberação: de qual saldo sai, se o freelancer já sacou?
5. Como fica o modelo de intermediação no formato BaaS (subconta emissora da Tavat + subcontas de freelancers) e os limites do período de avaliação.
6. **Jurídico:** com a Conta Escrow, a Tavat fica fora da figura de custódia? E como fica a nota fiscal (só da comissão de 15%)?

## Fontes

- [Introdução: Conta Escrow](https://docs.asaas.com/docs/introducao-conta-escrow)
- [Configurando a Conta Escrow para as subcontas](https://docs.asaas.com/docs/habilitando-a-conta-escrow-para-as-subcontas)
- [Split para contas com Conta Escrow](https://docs.asaas.com/docs/split-para-contas-com-conta-escrow)
- [Bloqueio dos valores](https://docs.asaas.com/docs/bloqueio-dos-valores)
- [Liberação dos valores em garantia](https://docs.asaas.com/docs/desbloqueio-dos-valores)
- [Split: dúvidas frequentes](https://docs.asaas.com/docs/duvidas-frequentes-split)
- [Criação de subcontas](https://docs.asaas.com/docs/criacao-de-subcontas)
- [Criação de subcontas com o BaaS](https://docs.asaas.com/docs/cria%C3%A7%C3%A3o-de-subcontas-baas)
$md$
where code = 'DEC-FIN-E';

update platform.project_items set updated_at = now(),
  body_md = coalesce(body_md || E'\n\n', '') || '**20/12/2026:** a pesquisa da DEC-FIN-E indica a Conta Escrow do Asaas '
         || '(retenção por subconta emissora, até 45 dias, liberação pela API) como caminho. Esta ADR fecha junto com a DEC-FIN-E.'
where code = 'ADR-015';
