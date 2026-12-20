-- Decisões de 20/12/2026: o dono do projeto seguiu as recomendações de DEC-JUR-A, DEC-FIS-A e DEC-FIS-B.
-- As minutas continuam minutas: o texto final ainda passa pela revisão do advogado antes de ser publicado.

update platform.project_items set status = 'decided', decision_option = 'tres-pecas', decided_at = now(), updated_at = now(),
  decision_md = 'Decidido em 20/12/2026 seguir a recomendação: termos de uso só da plataforma, licença de uso para quem '
             || 'assina a escala e termos do marketplace 2.0. Próximo passo: revisão do texto das minutas em '
             || 'docs/juridico/ pelo advogado e, depois, o tipo "license" em platform.legal_documents para publicar.'
where code = 'DEC-JUR-A';

update platform.project_items set status = 'decided', decision_option = '1.05', decided_at = now(), updated_at = now(),
  decision_md = 'Decidido em 20/12/2026 seguir a recomendação: nota da mensalidade como 1.05 (licenciamento ou cessão de '
             || 'direito de uso de programas). O financeiro preenche ASAAS_NFSE_SERVICE_CODE com o código municipal '
             || 'correspondente quando a conta fiscal do Asaas estiver configurada.'
where code = 'DEC-FIS-A';

update platform.project_items set status = 'decided', decision_option = '10.02', decided_at = now(), updated_at = now(),
  decision_md = 'Decidido em 20/12/2026 seguir a recomendação: nota só da taxa de intermediação, item 10.02, tomador = a '
             || 'empresa que paga a taxa. Nunca 17.04 ou 17.05. Implementação na Fase 5 do financeiro, junto com a '
             || 'cobrança da taxa por cima da diária. Segue aberta a pergunta sobre INSS na diária de pessoa física.'
where code = 'DEC-FIS-B';
