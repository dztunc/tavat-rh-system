# Módulo financeiro

O objetivo não é ter uma integração com o Asaas. É ter a infraestrutura financeira da Tavat, com o Asaas como
primeiro fornecedor.

## Onde fica cada coisa

| O quê | Onde |
|---|---|
| Decisões pendentes, riscos, decisões registradas (ADRs) e a análise consolidada | **Backoffice → Central do projeto** (`/admin/projeto`). É a fonte da verdade: discuta e decida lá |
| Como o financeiro funciona hoje | [AS-IS.md](AS-IS.md) |
| Para onde vamos | [TO-BE.md](TO-BE.md) |
| O que se aproveita, muda ou nasce | [MATRIZ.md](MATRIZ.md) |
| Teste no sandbox do Asaas | [../asaas-sandbox.md](../asaas-sandbox.md) |

Os documentos deste diretório citam os itens da central pelo código (`DEC-FIN-B`, `RISK-FIN-R3`, `ADR-007`).
Eles não repetem o conteúdo das decisões, para as duas fontes não ficarem divergentes.

## Roteiro

| Fase | Conteúdo | Situação |
|---|---|---|
| 0. Documentação | Este diretório e a carga da central | Feito |
| 0.5. Correções críticas | RISK-FIN-R1 a R8 | R1 a R8 resolvidos (`tests/financial/test_phase05.py`, `test_dec_fin_b.py`). R2 pela DEC-FIN-B: mudança de plano pendente até o pagamento |
| 1. Desacoplamento | Contratos (`Protocol`), AsaasAdapter, FakeGateway, Registry e Router | Feito (`app/financial/`, `tests/financial/test_phase1_gateways.py`) |
| 2. Consistência | Fatura, pagamento e tentativa separados, referências externas, centavos, inbox, outbox e recuperação | Feito (`tests/financial/test_phase2_*.py`): recuperação (`app/durable.py`), webhook assíncrono, centavos, fatura, tentativa e pagamento separados e referências externas. Limpeza (contract) feita: colunas em reais e `provider_*` da cobrança saíram |
| 3. Segurança e governança | Roles com privilégio mínimo, grants, ledger, conciliação, estornos e disputas, homologação | Em andamento. Papéis feitos (`tavat_app`, `tavat_system`, `tavat_billing`; `tests/test_db_roles.py`, `docs/operacao.md`). Estornos, inclusive parciais, feitos (`billing.refunds`, `tests/financial/test_phase3_refunds.py`, TO-BE). Próximo: conciliação; depois homologação. A homologação usa a chave real do sandbox (já no `.env`) |
| 4. Evolução comercial | Preços e políticas versionados, portal financeiro, nota fiscal, Pix Automático | Adiantado: cobrança avulsa do upgrade (DEC-FIN-F, `tests/financial/test_dec_fin_f.py`). Cobrança do ponto por pessoa (DEC-PONTO-A) usa o mesmo mecanismo. Nota fiscal pronta e desligada (DEC-FIS-A/B: conta em CPF e sandbox). Valores numa conversa própria |
| 5. Marketplace | Subcontas, split e repasse homologados | Começa pelo modelo 1: a Tavat recebe e repassa por Pix, com o risco assumido (DEC-FIN-E, RISK-FIN-R13). Destino: subcontas shadow por API (modelo 2), atrás de um `PayoutPort` |
| 6. Multi-gateway | Segundo gateway quando houver necessidade real | — |

Nenhuma fase é considerada concluída sem testes automatizados que comprovem o critério de aceite.

## Marcos

| Marco | O que falta |
|---|---|
| 1. Cobrar a mensalidade no sandbox | Fase 3 (privilégio mínimo, conciliação, estornos inclusive parcial, homologação). Nota fiscal fica para quando houver CNPJ |
| 2. Produto comercial | Resto da Fase 3 (ledger, disputas) e Fase 4 (preços versionados, portal, Pix Automático, cobrança do ponto) |
| 3. Marketplace pagando os profissionais | Fase 5 no modelo 1, depois modelo 2. Ao fim do marco 1, combinar com a frente do marketplace quem implementa |
