---
title: Férias e ausências
description: Como férias, afastamentos e outras ausências entram na escala.
order: 5
audience: RH e administradores
plan: Todos os planos
status: parcial
updated: 2026-12-19
owner: time de Escalas
---

Ausências são a forma de dizer ao motor que alguém não pode trabalhar num período. Na escala, cada dia de ausência
vira folga obrigatória e aparece travado (não dá para mudar clicando).

| Tipo | Valor na API |
|---|---|
| Férias | `vacation` |
| Afastamento (atestado, licença) | `leave` |
| Outro | `other` |

Cada ausência tem pessoa, data de início, data de fim e uma observação opcional.

## Como afetam a escala

- O dia de ausência não conta como dia de trabalho, e a semana exige menos dias de trabalho.
- Se alguém for escalado durante a ausência (edição manual), a versão ganha o erro **"Escalado(a) durante
  férias/afastamento"** e não pode ser publicada.
- Ausências reduzem quem está disponível: o dia pode ficar abaixo do mínimo e virar lacuna.

:::planejado Registrar ausências pela tela
Hoje as ausências são registradas **pela API**. A tela de ausências no Painel do RH, a edição e a exclusão estão
previstas. Se precisar de ajuda, a equipe Tavat registra por você.
:::

:::codigo escalas POST /tenants/{tenant_id}/absences
```bash curl
curl -X POST https://app.tavat.com.br/api/tenants/$TENANT/absences \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"employee_id": "'$EMPLOYEE'", "kind": "vacation", "start_date": "2027-01-10", "end_date": "2027-01-24"}'
```
```js JavaScript
await fetch(`/api/tenants/${tenant}/absences`, {
  method: "POST",
  headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  body: JSON.stringify({ employee_id, kind: "vacation", start_date: "2027-01-10", end_date: "2027-01-24" }),
});
```
:::
