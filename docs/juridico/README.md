# Dois contratos e duas notas (prioridade 7 do estudo)

> **Situação: preparado, não publicado.** Os textos daqui são minutas para o advogado e o contador revisarem.
> Nada disso está no banco nem aparece para clientes. As decisões pendentes estão na Central do projeto
> (`/admin/projeto`): DEC-JUR-A, DEC-FIS-A e DEC-FIS-B.

## Por que separar

O estudo [escala × marketplace](../estudo-escala-e-marketplace.md) concluiu que a separação entre os dois produtos
precisa existir no produto, no preço, no contrato e na nota. Produto e preço já estão separados (prioridades 3 a 6).
Faltam os dois últimos:

| | Escala | Marketplace |
|---|---|---|
| O que a Tavat faz | Licencia um software de escala | Aproxima empresas e profissionais independentes |
| Contrato | Licença de uso de software (SaaS) | Intermediação (termos do marketplace) |
| Quem paga | A empresa, mensalidade do plano | A empresa, taxa de intermediação por trabalho |
| Nota da Tavat | Licenciamento de software, valor da mensalidade | Intermediação, só o valor da taxa |
| O que nunca aparece | "Fornecimento de mão de obra", "cobertura de quadro" | "Contratação", "salário", "jornada" |

## O que existe hoje

| Peça | Situação |
|---|---|
| Termos de uso 2.1 (`terms`) | Cobrem conta, uso, planos e, na seção 4, a intermediação. Aceitos no cadastro. |
| Termos do marketplace para empresas 1.0 (`marketplace`) | Aceitos na ativação do marketplace (prioridade 4). Repetem a seção 4 dos termos de uso. |
| Nota da mensalidade | O financeiro já liga a NFS-e em cada pagamento da assinatura (`FiscalPort.configure_invoice`), com o nome "Licenciamento de software (SaaS)". O código do serviço (`ASAAS_NFSE_SERVICE_CODE`) está vazio até o contador definir. |
| Nota da taxa do marketplace | Não existe. Depende da Fase 5 do financeiro (cobrança da taxa com split). |

## O que esta pasta prepara

1. [Minuta do contrato de licença de uso da escala](minuta-licenca-escala.md). Substituiria as seções de plano e
   uso dos termos de uso para quem assina a escala. A seção 4 (intermediação) sairia dos termos de uso e ficaria
   só nos termos do marketplace.
2. [Minuta dos termos do marketplace 2.0](minuta-intermediacao-marketplace.md). Evolução dos termos 1.0, com a
   taxa cobrada da empresa por cima da diária e a nota só da taxa (anexo do modelo de intermediação, 2.6).
3. [Especificação das duas notas](notas-fiscais.md), para o contador validar e o financeiro implementar.

## Como publicar depois da revisão

1. Advogado devolve as minutas revisadas. Contador define os itens da LC 116 e o município.
2. No backoffice, **Documentos legais**: publicar a nova versão dos termos de uso (sem a seção 4), a licença da
   escala (precisa de um tipo novo, `license`, numa migração) e os termos do marketplace 2.0.
3. Quem já aceitou as versões antigas aceita de novo no próximo acesso (termos de uso) ou ao abrir **Vagas**
   (marketplace). Isso já funciona assim hoje.
4. Financeiro preenche `ASAAS_NFSE_SERVICE_CODE` e implementa a nota da taxa do marketplace na Fase 5.
