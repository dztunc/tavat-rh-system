-- Central do projeto: decisões DEC-FIN-A e DEC-FIN-C, respondidas pelo dono do projeto em 20/12/2026.
-- Contexto: todo o desenvolvimento é local (git local, Supabase local); não existe produção nem dado real.

update platform.project_items set status = 'decided', decision_option = 'sem-dados', decided_at = now(), updated_at = now(),
  decision_md = 'Não existe produção nem dado real: tudo roda local. A migração para centavos e das colunas provider_* '
             || 'pode ser feita em 2 entregas (expandir + converter + trocar; depois remover as colunas antigas), sem '
             || 'período de escrita dupla.'
where code = 'DEC-FIN-A';

update platform.project_items set status = 'decided', decision_option = null, decided_at = now(), updated_at = now(),
  decision_md = 'Não há Supabase Cloud: o ambiente é só local, então não existe Data API exposta hoje. Quando o projeto '
             || 'for para a nuvem, o schema billing fica fora dos "Exposed schemas" (o frontend só lê pela API). A revisão '
             || 'de grants segue na Fase 3 (RISK-FIN-R12).',
  blocks = null
where code = 'DEC-FIN-C';

update platform.project_items set status = 'accepted', decided_at = now(), updated_at = now(),
  decision_md = 'Leituras do usuário com user_tx e RLS; billing fora da Data API quando houver nuvem (DEC-FIN-C).'
where code = 'ADR-003';
