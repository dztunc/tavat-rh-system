-- DEC-FIN-E: validação independente "começar pelo modelo 1 (Pix pela conta da Tavat) e migrar para o modelo 2
-- (subconta invisível + split)", feita em 20/12/2026. Novo risco RISK-FIN-R13 sobre o enquadramento regulatório.

update platform.project_items set
  summary = 'Recomendação: começar pelo modelo 1 (a Tavat recebe e paga o freelancer por Pix na chave CPF dele) e migrar '
         || 'por freelancer para o modelo 2 (subconta Asaas invisível + split). Condicionado a confirmação escrita do Asaas, '
         || 'parecer jurídico (Res. BCB 494/2025) e do contador. Se o jurídico vetar o modelo 1, começar direto pelo modelo 2.',
  options = '[
    {"key":"pix-tavat","label":"Modelo 1: Tavat recebe e paga por Pix","recommended":true,
     "description":"A empresa paga na conta da Tavat; concluído o serviço, a Tavat transfere a parte do freelancer por Pix para a chave CPF dele (POST /v3/transfers). Sem conta no Asaas para o freelancer e sem limites do período de avaliação. Condições: confirmação escrita do Asaas, parecer jurídico e contábil, termos com mandato, só Pix e boleto no início (chargeback)."},
    {"key":"subconta-invisivel","label":"Modelo 2: subconta Asaas invisível + split","recommended":false,
     "description":"A Tavat cria a subconta do freelancer pela API (BaaS); ele não acessa o Asaas, só faz a selfie do KYC. O split leva a parte dele direto, com saldo transferido para o Pix dele; Conta Escrow opcional para reter. Desenho mais defensável regulatoriamente. Exige alinhamento com o gerente de contas e passa pelo período de avaliação (10 subcontas, R$ 2.000, 60 dias)."},
    {"key":"cobrar-depois","label":"Cobrar a empresa só depois do serviço","recommended":false,
     "description":"Combina com qualquer um dos modelos: nada fica retido porque a cobrança só nasce na conclusão. O risco de a empresa não pagar fica com a Tavat e o freelancer."}
  ]'::jsonb,
  related = '{ADR-015,ADR-002,ADR-007,ADR-008,ADR-012,RISK-FIN-R13}',
  source = 'Análise V3.1, seção 8; pesquisa na documentação do Asaas e validação independente em 20/12/2026',
  updated_at = now(),
  body_md = body_md || $md$

## Validação: começar pelo modelo 1 e migrar para o modelo 2 (20/12/2026)

**Veredito:** dá para começar pelo modelo 1 e migrar depois, **por freelancer**. O que nasceu no modelo 1 termina no modelo 1; nunca converter uma cobrança no meio. Legenda: **[F]** fato documentado, **[I]** inferência, **[C]** precisa de confirmação.

**Modelo 1 no Asaas**
- [F] `POST /v3/transfers` com `pixAddressKey` e `pixAddressKeyType`, mais `externalReference`. Status `PENDING` → `BANK_PROCESSING` → `DONE` | `FAILED` | `CANCELLED`; webhooks `TRANSFER_DONE`, `TRANSFER_FAILED`, `TRANSFER_CANCELLED`. Sai só do saldo disponível.
- [F] Com o token de evento crítico ligado, a transferência fica aguardando autorização. A validação de saque por webhook (o Asaas pergunta e o sistema responde `APPROVED` ou `REFUSED`) serve de segunda trava: aprovar só o que estiver na tabela de repasses.
- [I] Aceitar só chave Pix do tipo CPF igual ao CPF do cadastro (ou CNPJ do MEI): titularidade garantida por construção.
- [F] Os limites do período de avaliação valem só para subcontas: o modelo 1 não é afetado.
- [C] Tarifa, franquia e limites do Pix de saída para PJ não estão claros na documentação. Os termos de uso não foram lidos (403).

**Regulatório e fiscal**
- [F, fontes secundárias] A **Resolução BCB 494/2025** alterou a 80/2021: acabou a isenção por volume (os R$ 500 milhões). Toda instituição de pagamento precisa de autorização prévia. Ver RISK-FIN-R13.
- [F, fontes secundárias] A Solução de Consulta Cosit 170/2021 diz que valores de terceiros que transitam pelo marketplace não são receita bruta, desde que haja contrato de intermediação e documento por operação.
- [I] No modelo 1 o valor cheio entra no extrato da Tavat. Isso exige ledger com a conta de passivo "valores de terceiros a repassar", nota fiscal só da comissão e cláusula de mandato.
- [C] Freelancer pessoa física: a Tavat pode ser tratada como fonte pagadora (INSS de 11% e 20%, IRRF, eSocial, EFD-Reinf). Pergunta para o contador.

**O que pode dar errado na migração**
- **Dados que faltam hoje** para `POST /v3/accounts`: data de nascimento, endereço estruturado (CEP, logradouro, número, bairro), renda mensal, marcação de MEI e chave Pix.
- **Selfie de novo:** o Asaas provavelmente pede a própria, pelo `onboardingUrl`.
- **Reprovação no KYC do Asaas:** o modelo 1 continua como alternativa por freelancer.
- **Período de avaliação:** migrar em ondas, depois da homologação.
- **Chargeback:** no modelo 1 a Tavat já pagou o freelancer e fica com o prejuízo; no modelo 2 o estorno desfaz o split. No início, só Pix e boleto no marketplace.

**Preparar o modelo 1 para migrar**
1. **Cadastro:** coletar desde já os campos que faltam, com chave Pix do tipo CPF.
2. **Termos:** mandato para receber e repassar, autorização de compartilhar dados com a instituição de pagamento, previsão de abrir conta de pagamento em nome do freelancer, compensação de taxas.
3. **Código:**
   - portas `RecipientPort` e `PayoutPort`, com adaptadores `asaas_pix_transfer` (modelo 1), `asaas_split` (modelo 2) e `fake`;
   - tabela `billing.payouts` com `method` por freelancer e máquina de estados (`pending` → `processing` → `done` | `failed` | `unknown` | `cancelled`);
   - segue as ADR-007, ADR-008 e ADR-012.

**Condições mínimas antes de produção:** confirmação escrita do Asaas; parecer jurídico e contábil; termos; campos coletados; repasse atrás da porta, com ledger; política de chargeback.

## Perguntas para o Asaas

1. A conta principal PJ pode receber de empresas e repassar por Pix a freelancers pessoa física, sem subconta? Alguma cláusula proíbe?
2. Tarifa e franquia do Pix de saída pela API; limites por transação, diário e noturno para PJ.
3. A API devolve nome e CPF do titular da chave antes de efetivar?
4. Como automatizar sem token por SMS (validação por webhook, lista de IPs)?
5. BaaS:
   - documentos e selfie exigidos de pessoa física e MEI;
   - se aceitam os documentos já coletados pela Tavat;
   - taxa de reprovação;
   - custo por subconta;
   - prazo da homologação.
6. Dá para transferir automaticamente o saldo da subconta para o Pix do titular?
7. Conta Escrow:
   - liberação para a conta e custo;
   - prazo acima de 45 dias;
   - devolver à empresa um valor ainda retido;
   - chargeback depois do saque.

## Perguntas para o jurídico e o contador

1. O modelo 1 caracteriza serviço de pagamento ou subcredenciamento depois da Resolução BCB 494/2025? O mandato resolve?
2. A SC Cosit 170/2021 vale para o regime da Tavat? Que documentos lastreiam cada repasse?
3. No modelo 1, a Tavat vira fonte pagadora quando o freelancer é pessoa física (INSS, IRRF, eSocial, EFD-Reinf)?
4. Como contabilizar o saldo de terceiros, e qual a exposição se a conta for bloqueada?
5. Texto dos termos: mandato, compartilhamento de dados (LGPD) e abertura futura de subconta.

## Fontes da validação

- [Asaas: transferir para outra instituição ou chave Pix](https://docs.asaas.com/reference/transferir-para-conta-de-outra-instituicao-ou-chave-pix)
- [Asaas: transferências](https://docs.asaas.com/docs/transferencias)
- [Asaas: validação de saque via webhooks](https://docs.asaas.com/docs/mecanismo-para-validacao-de-saque-via-webhooks)
- [Asaas: criar subconta](https://docs.asaas.com/reference/criar-subconta)
- [Asaas: onboarding e documentos via link](https://docs.asaas.com/docs/onboarding-e-envio-de-documentos-via-link)
- [Asaas: FAQ do período de avaliação](https://docs.asaas.com/docs/faq-periodo-de-avaliacao)
- [Asaas: preços e taxas](https://www.asaas.com/precos-e-taxas)
- [Resolução BCB 494/2025 (LegisWeb)](https://www.legisweb.com.br/legislacao/?id=483156)
- [Voto BCB 128/2025](https://normativos.bcb.gov.br/Votos/BCB/2025128/Voto_do_BC_128_2025.pdf)
- [Capital Aberto: Resoluções 494 e 495](https://capitalaberto.com.br/regulacao/legislacao-mercados/2025/12/mudancas-estruturais-no-regime-de-autorizacao-de-instituicoes-de-pagamento-as-resolucoes-494-e-495-do-banco-central)
- [Resolução BCB 150/2021 consolidada (LegisWeb)](https://www.legisweb.com.br/legislacao/?id=421572)
- [SC Cosit 170/2021 (Chambarelli)](https://chambarelli.com.br/tributacao-de-marketplaces-receita-federal-esclarece-conceito-de-receita-bruta/)
$md$
where code = 'DEC-FIN-E';

insert into platform.project_items (code, kind, area, title, summary, impact, blocks, status, priority, related, source, body_md)
values ('RISK-FIN-R13', 'risk', 'marketplace',
 'Receber e repassar dinheiro do freelancer pode exigir autorização do Banco Central',
 'No modelo 1 da DEC-FIN-E, o dinheiro do freelancer passa pela conta da Tavat. Com a Resolução BCB 494/2025 não há mais '
 || 'isenção por volume: se isso for enquadrado como serviço de pagamento (gestão de recursos de terceiros ou '
 || 'subcredenciamento), a Tavat precisaria de autorização prévia.',
 'Modelo de repasse do marketplace (DEC-FIN-E), termos do freelancer e da empresa, contabilidade do saldo de terceiros.',
 'Ir para produção com o modelo 1.',
 'open', 'high', '{DEC-FIN-E,ADR-015}', 'Validação independente do modelo 1 → 2 em 20/12/2026',
 $md$
**Por que é risco:** receber em conta própria e repassar como mandatária é comum em marketplaces, mas é zona cinzenta. A Lei 12.865/2013 trata da gestão de recursos de terceiros; a Resolução BCB 150/2021 (redação da 522/2025) trata do subcredenciamento quando há cartão. A informação sobre o fim da isenção veio de fontes secundárias e precisa ser confirmada no texto consolidado.

**Como mitigar:**
1. Parecer jurídico antes de produção: o mandato resolve?
2. Se não resolver, começar direto pelo modelo 2 (subconta invisível), em que o dinheiro fica numa conta do freelancer numa instituição autorizada.
3. Enquanto isso, o código já nasce com o repasse atrás de uma porta (`PayoutPort`) para trocar de modelo sem refazer o marketplace.

**Fecha quando:** houver parecer jurídico favorável ao modelo 1, ou a DEC-FIN-E for decidida pelo modelo 2.
$md$);
