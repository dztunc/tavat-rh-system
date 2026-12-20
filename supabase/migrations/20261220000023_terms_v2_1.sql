-- Termos de uso 2.1: o item 4.4 deixa de fixar números e remete às regras publicadas (os limites de recorrência
-- passaram a ter cinco janelas e são configuráveis). Minuta para revisão jurídica.
do $$
declare
  old_text constant text := 'Para o trabalho continuar eventual, o mesmo profissional pode fazer, com a mesma empresa, até **8 trabalhos por mês** e trabalhar até **3 semanas seguidas**. Os valores podem mudar com aviso prévio. A empresa recebe um aviso quando alguém chega perto do limite.';
  new_text constant text := 'Para o trabalho continuar eventual, há limites de quantas vezes o mesmo profissional trabalha para a mesma empresa: por semana, em 30 dias, em 90 dias, em semanas seguidas e no mesmo dia da semana e horário. Os valores vigentes ficam publicados na página **Regras do marketplace** da central de ajuda e só mudam com aviso prévio. A empresa recebe um aviso quando alguém chega a 80% de um limite; acima dele, as vagas daquela empresa deixam de aparecer para a pessoa até o fim da janela.';
  body text;
begin
  select body_md into body from platform.legal_documents where kind = 'terms' and version = '2.0';
  if body is null or position(old_text in body) = 0 then
    raise exception 'Termos 2.0 não encontrados ou item 4.4 diferente do esperado';
  end if;
  insert into platform.legal_documents (kind, version, title, summary, published_at, body_md)
  values ('terms', '2.1', 'Termos de uso',
          'Os limites de trabalhos com a mesma empresa passam a ser por semana, 30 dias, 90 dias, semanas seguidas e mesmo dia e horário, publicados nas Regras do marketplace.',
          now(), replace(body, old_text, new_text));
end $$;
