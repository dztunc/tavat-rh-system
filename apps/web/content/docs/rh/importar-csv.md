---
title: Importar colaboradores por CSV
description: Colunas aceitas, regras de validação e um testador que confere o seu arquivo antes de subir.
order: 2
audience: RH e administradores
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Escalas
---

A importação é a forma de cadastrar e atualizar colaboradores em massa. Ela é **tudo ou nada**: se qualquer linha
tiver erro, nada é gravado, e você recebe a lista do que corrigir.

## Colunas

| Coluna | Obrigatória | Observação |
|---|---|---|
| `cpf` | sim | Com ou sem pontuação. É a chave: o mesmo CPF atualiza o cadastro. |
| `nome` | sim | Nome completo. |
| `email` | não | Precisa ter formato de e-mail. |
| `telefone` | não | Só os números são guardados. |
| `matricula` | não | Código interno da empresa. |
| `cargo` | não | Texto livre. |
| `data_admissao` | não | `dd/mm/aaaa` ou `aaaa-mm-dd`. |
| `cnpj_empresa` | às vezes | Obrigatória só quando a empresa tem mais de um CNPJ cadastrado. |
| `unidade`, `departamento`, `equipe` | não | Informe as três juntas. Criam a estrutura se ela não existir. |

- Separador `;` ou `,` (detectado pela primeira linha).
- Codificação UTF-8 ou Latin-1 (o padrão do Excel funciona).
- Maiúsculas e acentos do cabeçalho são ignorados: `Data Admissão` vira `data_admissao`.
- Até **10 MB** e **60.000 linhas** por arquivo.

## Teste o seu arquivo

:::live csv-tester
:::

## Passo a passo no app

:::passos
### Abra Colaboradores

No Painel do RH, aba **Colaboradores**, escolha o arquivo.

### Valide

**Validar** faz a importação completa e desfaz no fim: você vê exatamente o que aconteceria, com até 200 erros no
formato "Linha N: motivo".

### Importe

Sem erros, clique em **Importar**. Pessoas novas entram como ativas; CPFs que já existiam são atualizados.
:::

## Mensagens de erro

| Mensagem | O que fazer |
|---|---|
| CPF inválido | Confira os dígitos. CPFs com todos os números iguais são recusados. |
| CPF repetido (linha N) | O mesmo CPF aparece duas vezes no arquivo. |
| Nome vazio | Preencha a coluna `nome`. |
| E-mail inválido | Corrija ou deixe em branco. |
| Data de admissão inválida (use dd/mm/aaaa) | Ajuste o formato da data. |
| Informe unidade, departamento e equipe juntos | Preencha as três colunas ou nenhuma. |
| Empresa com CNPJ X não cadastrada | O CNPJ não pertence à sua empresa na Tavat. |
| Informe cnpj_empresa | Sua empresa tem mais de um CNPJ: diga a qual cada pessoa pertence. |

:::atencao Limite do plano
Pessoas novas contam para o limite do plano (20 na demonstração). Se o arquivo passar do limite, a importação é
recusada com a mensagem do plano. Reimportar quem já existe não conta. Veja [Planos e preços](/docs/planos).
:::

## Pela API

:::api tenants POST /tenants/{tenant_id}/employees/import
Envie o arquivo como `multipart/form-data` no campo `file`. Use `?dry_run=true` para só validar.
:::

:::codigo tenants POST /tenants/{tenant_id}/employees/import
```bash curl
curl -X POST "https://app.tavat.com.br/api/tenants/$TENANT/employees/import?dry_run=true" \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@colaboradores.csv"
```
```python Python
import httpx

with open("colaboradores.csv", "rb") as f:
    r = httpx.post(
        f"https://app.tavat.com.br/api/tenants/{tenant}/employees/import",
        params={"dry_run": "true"},
        headers={"Authorization": f"Bearer {token}"},
        files={"file": f},
    )
print(r.json())
```
:::
