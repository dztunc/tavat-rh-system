---
title: Versões, conflitos e publicação
description: Como funcionam rascunhos, versões publicadas e alterações depois de publicar.
order: 7
audience: RH, administradores e gerentes
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Escalas
---

## Ciclo de vida de uma versão

```text
rascunho ──publicar──► publicada ──(nova publicação)──► substituída
    └──descartar──► descartada
```

| Status | Pode editar? | Quem vê |
|---|---|---|
| Rascunho | sim | RH e gestores |
| Publicada | não | toda a equipe |
| Substituída | não | histórico |
| Descartada | não | some da lista |

Cada versão guarda a **origem**: motor, assistente de IA ou manual (cópia).

## Alterar uma escala publicada

Versões publicadas não mudam. Para alterar:

:::passos
### Crie uma nova versão

Na versão publicada, clique em **Criar nova versão**. Nasce um rascunho igual, com a nota "Cópia da versão N".

### Edite e publique

Ajuste os dias e publique. A antiga vira substituída e a equipe passa a ver a nova.
:::

## Conflitos

| Conflito | Tipo |
|---|---|
| Escalado(a) durante férias/afastamento | erro |
| Mais de N dias seguidos de trabalho | erro |
| Semana com X dia(s) de trabalho (esperado Y) | aviso |
| N domingos seguidos sem folga | aviso |
| Cobertura X/Y: faltam Z | aviso |

Erros impedem a publicação. Avisos são informativos: você decide.

:::planejado
Ainda não há etapa de aprovação (por exemplo, gerente monta e RH aprova) nem comparação lado a lado entre versões.
:::

:::api escalas POST /tenants/{tenant_id}/versions/{version_id}/duplicate
Cria um rascunho a partir de uma versão.
:::

:::api escalas PATCH /tenants/{tenant_id}/versions/{version_id}/assignments
Altera dias de um rascunho: lista de `{employee_id, work_date, kind}` com `kind` = `work`, `off` ou `absence`.
:::
