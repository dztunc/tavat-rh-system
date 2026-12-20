# Especificação das duas notas fiscais

> **Para o contador validar e o financeiro implementar.** Os itens da LC 116/2003 abaixo são sugestões a
> confirmar. O município de incidência e a alíquota dependem do endereço da Tavat e do regime tributário.

## Nota 1: mensalidade da escala

| Campo | Valor proposto |
|---|---|
| Tomador | Empresa assinante (CNPJ) |
| Serviço | Licenciamento de uso de software (SaaS) de gestão de escalas |
| Item LC 116 sugerido | **1.05** (licenciamento ou cessão de direito de uso de programas de computação). Alternativa a avaliar: 1.03 (processamento e armazenamento de dados) |
| Valor | Mensalidade paga |
| Quando | A cada pagamento confirmado da assinatura |
| Onde está no código | `FiscalPort.configure_invoice` (financeiro); código em `ASAAS_NFSE_SERVICE_CODE`, nome em `ASAAS_NFSE_SERVICE_NAME` |

Descrição sugerida na nota: "Licença de uso do software Tavat Escalas, plano [nome], período [mês/ano]."

## Nota 2: taxa do marketplace

| Campo | Valor proposto |
|---|---|
| Tomador | Empresa que publicou o trabalho (CNPJ), quem paga a taxa |
| Serviço | Intermediação de negócios entre empresas e profissionais independentes |
| Item LC 116 sugerido | **10.02** (agenciamento, corretagem ou intermediação de títulos em geral, valores mobiliários e contratos quaisquer) ou **10.05** (agenciamento, corretagem ou intermediação de bens móveis ou imóveis, não abrangidos em outros itens) |
| Nunca usar | **17.04** (agenciamento e colocação de mão de obra) e **17.05** (fornecimento de mão de obra): contradizem a defesa trabalhista e mudam o local do ISS para o município de cada cliente |
| Valor | Só a taxa de intermediação. A diária não entra na nota da Tavat |
| Quando | Na confirmação do pagamento do trabalho (ou agrupada por mês, se o contador preferir) |
| Onde está no código | Não existe. Entra na Fase 5 do financeiro, com a cobrança da taxa |

Descrição sugerida na nota: "Taxa de intermediação, trabalho pontual de [serviço] em [data], via marketplace Tavat."

## Documento da diária (não é nota da Tavat)

| Profissional | Documento |
|---|---|
| MEI | NFS-e emitida pelo próprio profissional para a empresa |
| Pessoa física | Recibo de autônomo gerado pela plataforma em nome do profissional. Retenções (INSS, IRRF) a confirmar com o contador |

## Perguntas para o contador

1. Escala: 1.05 ou 1.03? A alíquota muda entre eles no município da Tavat?
2. Marketplace: 10.02 ou 10.05? Alguma retenção na fonte pelo tomador?
3. Nota da taxa por trabalho ou uma por mês por empresa?
4. Recibo de autônomo: a empresa precisa reter INSS (11%) e recolher a parte patronal (20%) sobre a diária paga a
   pessoa física? Isso muda o preço final para a empresa e precisa aparecer antes de ela publicar a vaga.
