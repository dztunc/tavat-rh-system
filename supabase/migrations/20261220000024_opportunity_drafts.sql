-- Ponte escala -> marketplace como facilitação (docs/estudo-escala-e-marketplace.md, prioridade 2).
-- Vaga vinda da escala nasce como rascunho: ninguém é avisado até a empresa revisar e publicar.
-- published_at (já existia: marca o início das ondas do aceite imediato) fica nulo no rascunho e é gravado na
-- publicação. published_by registra quem escolheu o marketplace, vaga por vaga (item 5.4 do estudo).

alter table marketplace.opportunities drop constraint opportunities_status_check;
alter table marketplace.opportunities add constraint opportunities_status_check
  check (status in ('draft', 'open', 'filled', 'cancelled', 'closed'));

alter table marketplace.opportunities alter column published_at drop not null;
alter table marketplace.opportunities add column published_by uuid references auth.users (id);

update marketplace.opportunities set published_by = created_by where status <> 'draft' and published_by is null;

alter table marketplace.opportunities add constraint opportunities_draft_unpublished
  check ((status = 'draft') = (published_at is null));

comment on column marketplace.opportunities.published_at is
  'Quando a empresa publicou a vaga (início das ondas). Nulo enquanto é rascunho.';
comment on column marketplace.opportunities.published_by is
  'Quem publicou a vaga: prova de que a empresa escolheu o marketplace.';
