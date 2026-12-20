---
title: Marketplace pela API
description: Abrir vagas, decidir candidaturas e acompanhar trabalhos pela API.
order: 3
audience: Desenvolvedores e integradores
plan: Marketplace ativado (sem mensalidade)
status: disponivel
updated: 2026-12-19
owner: time de Marketplace
---

## Lado da empresa

:::codigo marketplace POST /tenants/{tenant_id}/opportunities
```bash curl
curl -X POST https://app.tavat.com.br/api/tenants/$TENANT/opportunities \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title": "Vendedor(a) · sábado", "area_id": 3, "work_date": "2027-01-09",
       "start_time": "09:00", "end_time": "18:00", "slots": 2, "daily_rate": 160,
       "branch_id": "'$BRANCH'"}'
```
:::

| Método | Caminho | Para quê |
|---|---|---|
| GET | `/tenants/{id}/opportunities` | Vagas da empresa |
| POST | `/tenants/{id}/opportunities` | Criar vaga |
| GET | `/tenants/{id}/opportunities/{op}` | Detalhe, candidaturas e compatíveis |
| POST | `/tenants/{id}/opportunities/{op}/cancel` | Cancelar vaga |
| POST | `/tenants/{id}/applications/{app}` | Aceitar ou recusar |
| POST | `/tenants/{id}/engagements/{eng}` | `complete`, `no_show`, `cancel`, `review` |
| POST | `/tenants/{id}/versions/{v}/opportunities` | Vagas a partir das lacunas |

## Lado do profissional

| Método | Caminho | Para quê |
|---|---|---|
| GET/PUT | `/me/professional` | Perfil |
| GET | `/me/opportunities` | Feed de vagas |
| POST | `/opportunities/{op}/apply` | Candidatar-se |
| POST | `/applications/{app}/withdraw` | Retirar candidatura |
| GET | `/me/engagements` | Meus trabalhos |
| POST | `/me/engagements/{eng}` | `check_in`, `check_out`, `review` |

## Listas de apoio

`GET /areas` e `GET /cities` trazem as áreas e as cidades atendidas.

Referência completa no [Scalar](/api/reference#tag/marketplace).
