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
| 2. Consistência | Fatura, pagamento e tentativa separados, referências externas, centavos, inbox, outbox e recuperação | Feito, em modo expand (`tests/financial/test_phase2_*.py`): recuperação (`app/durable.py`), webhook assíncrono, centavos (entrega 1), fatura, tentativa e pagamento separados e referências externas. Fica para a limpeza (contract): tirar as colunas em reais e as `provider_*` quando ninguém mais as ler |
| 3. Segurança e governança | Roles com privilégio mínimo, grants, ledger, conciliação, estornos e disputas, homologação | — |
| 4. Evolução comercial | Preços e políticas versionados, portal financeiro, nota fiscal, Pix Automático | — |
| 5. Marketplace | Subcontas, split e repasse homologados | — |
| 6. Multi-gateway | Segundo gateway quando houver necessidade real | — |

Nenhuma fase é considerada concluída sem testes automatizados que comprovem o critério de aceite.
