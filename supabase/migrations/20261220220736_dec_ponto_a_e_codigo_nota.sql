-- DEC-PONTO-A (decidida em 20/12/2026) e andamento da DEC-FIS-A (código municipal da nota da mensalidade).

update platform.project_items set status = 'decided', decision_option = 'addon',
  decided_at = now(), updated_at = now(),
  decision_md = 'Ponto cobrado à parte, por pessoa: cada colaborador que marcou ponto no mês conta uma vez. O valor por '
             || 'pessoa é configurável: um padrão da Tavat no backoffice e, se preciso, um valor negociado por empresa. '
             || 'Entra como cobrança separada da mensalidade (o mesmo mecanismo de cobrança avulsa da DEC-FIN-F). '
             || 'Implementação na Fase 4 do financeiro, em centavos. Até lá o ponto segue sem cobrança, como piloto.',
  blocks = null
where code = 'DEC-PONTO-A';

update platform.project_items set updated_at = now(),
  body_md = coalesce(body_md || E'\n\n', '')
         || '**Consulta ao sandbox do Asaas (20/12/2026).** A conta ainda não tem dados fiscais (GET /fiscalInfo = 404). '
         || 'O código municipal do item 1.05 depende da cidade da Tavat; a lista do Asaas traz formatos diferentes por '
         || 'município (ex.: `01.05`, `105`, ou CNAE 6202300/6203100). Para ligar a nota: preencher no painel do Asaas os '
         || 'dados fiscais (cidade, inscrição municipal, regime) e então escolher o código pelo GET /fiscalInfo/services '
         || 'e gravar em ASAAS_NFSE_SERVICE_CODE. Feito na homologação (Fase 3).'
where code = 'DEC-FIS-A';
