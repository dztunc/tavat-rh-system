---
title: Escalas pela API
description: O fluxo completo — turno, regras, ausências, geração, edição e publicação — com exemplos.
order: 2
audience: Desenvolvedores e integradores
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Escalas
---

Todas as rotas abaixo começam com `/api/tenants/{tenant_id}`, exceto as do colaborador (`/api/me/...`).

:::passos
### Descubra a equipe

`GET /tenants/{tenant_id}/org` devolve empresas, unidades, departamentos e equipes, com o número de ativos.

### Garanta um turno e as regras

`GET /tenants/{tenant_id}/shifts` lista os turnos. `PUT /tenants/{tenant_id}/teams/{team_id}/settings` grava as
regras da equipe.

### Registre ausências

`POST /tenants/{tenant_id}/absences` com `employee_id`, `kind`, `start_date` e `end_date`.

### Gere o rascunho

`POST /tenants/{tenant_id}/teams/{team_id}/schedules/generate` com `{"month": "2027-01"}`.

### Leia e ajuste

`GET /tenants/{tenant_id}/versions/{version_id}` traz a grade e os conflitos. `PATCH .../assignments` altera dias
de um rascunho.

### Publique

`POST /tenants/{tenant_id}/versions/{version_id}/publish`.
:::

## Editar dias de um rascunho

:::codigo escalas PATCH /tenants/{tenant_id}/versions/{version_id}/assignments
```bash curl
curl -X PATCH https://app.tavat.com.br/api/tenants/$TENANT/versions/$VERSION/assignments \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '[{"employee_id": "'$EMP'", "work_date": "2027-01-09", "kind": "off"}]'
```
```js JavaScript
await fetch(`/api/tenants/${tenant}/versions/${version}/assignments`, {
  method: "PATCH",
  headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  body: JSON.stringify([{ employee_id, work_date: "2027-01-09", kind: "off" }]),
});
```
:::

## Rotas

| Método | Caminho | Para quê |
|---|---|---|
| GET | `/tenants/{id}/shifts` | Turnos |
| POST | `/tenants/{id}/shifts` | Criar turno |
| GET/PUT | `/tenants/{id}/teams/{team}/settings` | Regras da equipe |
| GET/POST | `/tenants/{id}/absences` | Ausências (`?month=AAAA-MM`) |
| POST | `/tenants/{id}/teams/{team}/schedules/generate` | Gerar rascunho |
| GET | `/tenants/{id}/teams/{team}/schedules` | Escalas e versões |
| GET | `/tenants/{id}/versions/{v}` | Grade e conflitos |
| PATCH | `/tenants/{id}/versions/{v}/assignments` | Editar rascunho |
| POST | `/tenants/{id}/versions/{v}/duplicate` | Nova versão a partir de outra |
| POST | `/tenants/{id}/versions/{v}/publish` | Publicar |
| POST | `/tenants/{id}/versions/{v}/discard` | Descartar rascunho |
| GET | `/me/schedule` | Escala de quem está logado |
| POST | `/me/schedule/{tenant}/{v}/acknowledge` | Dar ciência |

A referência completa, com todos os campos, está no [Scalar](/api/reference#tag/escalas).
