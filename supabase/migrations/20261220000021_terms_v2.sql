-- Termos de uso 2.0: o marketplace descrito como intermediação (docs/modelo-intermediacao.md, 4.1).
-- Minuta para revisão jurídica. Ao publicar, todos aceitam de novo no próximo acesso.
insert into platform.legal_documents (kind, version, title, summary, published_at, body_md) values
('terms', '2.0', 'Termos de uso',
 'O marketplace passa a ser descrito como intermediação: o profissional é autônomo e escolhe se aceita cada trabalho, há um limite de trabalhos com a mesma empresa e as obrigações da empresa ficaram claras.',
 now(), $md$
> **Minuta para revisão jurídica.** Este texto descreve como a plataforma funciona e precisa ser revisado por um advogado antes do lançamento.

## 1. Quem somos

A Tavat oferece:

- um sistema para montar escalas de trabalho, usado pelo RH e pelos gerentes das empresas;
- um espaço para os colaboradores das empresas consultarem a própria escala;
- um **marketplace de intermediação**, que aproxima empresas que têm uma demanda pontual de serviço e profissionais autônomos que querem fazer esse serviço.

## 2. Conta e acesso

- O acesso é pessoal, por CPF e senha. Não compartilhe sua senha.
- Você é responsável pelas ações feitas com a sua conta.
- A empresa cliente decide quem da equipe dela tem acesso e com qual papel.

## 3. Uso permitido

Use a Tavat apenas de forma lícita: para organizar escalas, consultar a sua escala e, no marketplace, publicar ou aceitar serviços pontuais. É proibido tentar acessar dados de outras empresas ou pessoas, automatizar acessos sem autorização, combinar pagamentos por fora para fugir da plataforma ou usar a Tavat para fraude.

## 4. Marketplace: como funciona a intermediação

### 4.1 O papel da Tavat

- A Tavat **intermedeia**. Ela não presta o serviço, não emprega o profissional e não fornece mão de obra para a empresa.
- A Tavat não escolhe quem faz cada serviço, não dá ordens ao profissional e não fixa o valor do serviço.
- A ordem em que as vagas chegam aos profissionais segue critérios públicos (nota, trabalhos feitos e distância), explicados na central de ajuda.

### 4.2 Sem vínculo de emprego

Não há vínculo de emprego entre o profissional e a Tavat, nem entre o profissional e a empresa. Cada trabalho é um serviço **eventual e autônomo**, combinado diretamente entre a empresa e o profissional pela plataforma.

### 4.3 Liberdade do profissional

O profissional:

- aceita, recusa ou ignora cada oferta. **Recusar ou ignorar não traz nenhuma consequência**, nem muda a ordem em que ele recebe vagas;
- escolhe os dias livres, as áreas, a distância e a **diária mínima** que aceita;
- pode desfazer um aceite em até 5 minutos, sem custo;
- pode trabalhar em outras plataformas e para quem quiser. **Não há exclusividade.**

### 4.4 Limite de trabalhos com a mesma empresa

Para o trabalho continuar eventual, o mesmo profissional pode fazer, com a mesma empresa, até **8 trabalhos por mês** e trabalhar até **3 semanas seguidas**. Os valores podem mudar com aviso prévio. A empresa recebe um aviso quando alguém chega perto do limite.

### 4.5 Obrigações da empresa

A empresa:

- publica vagas apenas para **demandas pontuais**, sem usar o marketplace para ocupar um posto de trabalho permanente;
- descreve o serviço e as orientações do local (onde se apresentar, regras de segurança, uniforme quando houver exigência sanitária), sem metas, pausas impostas ou sanções;
- não exige exclusividade nem aplica advertência, suspensão ou qualquer sanção disciplinar ao profissional;
- responde pela segurança e saúde no local do serviço, incluindo as normas regulamentadoras e os equipamentos de proteção necessários;
- não combina pagamento por fora da plataforma;
- se quiser contratar o profissional como empregado, pode fazê-lo, pagando à Tavat a taxa de conversão prevista na proposta comercial.

### 4.6 Cancelamento e faltas

As regras de cancelamento e falta valem para os dois lados, são compensatórias (nunca disciplinares) e ficam publicadas na central de ajuda antes de entrar em vigor.

### 4.7 Avaliações

Empresa e profissional se avaliam depois de cada trabalho. A nota ajuda a ordenar as ofertas, mas **nota baixa não desativa a conta automaticamente**.

### 4.8 Pagamento e tributos

- Quando o pagamento pela plataforma estiver ativo, a empresa paga pela Tavat. A Tavat recebe o valor **em nome do profissional**, repassa a ele e fica só com a sua comissão de intermediação, sobre a qual emite nota fiscal.
- Enquanto isso não estiver ativo para a sua conta, a empresa paga o profissional diretamente e a Tavat cobra a comissão da empresa.
- Cada parte responde pelos próprios tributos. A empresa faz as retenções que a lei exigir sobre o pagamento a profissionais autônomos.

## 5. Planos e pagamento das assinaturas

Os planos, limites e preços aparecem na contratação do plano. Demonstrações e POCs têm prazo e limite de pessoas. Assinaturas em atraso podem ter o acesso limitado.

## 6. Suspensão

A Tavat só suspende contas ou empresas por fraude, risco à segurança de alguém ou violação destes termos ou da lei. Quem for suspenso é avisado do motivo e pode **contestar** a decisão pelo suporte.

## 7. Alterações

Quando estes termos mudarem, você verá a nova versão e precisará aceitá-la para continuar.

## 8. Contato

Dúvidas: contato@tavat.com.br.
$md$);
