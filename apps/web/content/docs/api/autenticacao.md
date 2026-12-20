---
title: Autenticação
description: Login por CPF e senha, uso do token Bearer e renovação da sessão.
order: 1
audience: Desenvolvedores e integradores
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Plataforma
---

## Login

:::codigo auth POST /auth/login
```bash curl
curl -X POST https://app.tavat.com.br/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"cpf": "52998224725", "password": "sua-senha"}'
```
```js JavaScript
const r = await fetch("/api/auth/login", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ cpf: "52998224725", password: "sua-senha" }),
});
const { access_token, refresh_token, expires_at } = await r.json();
```
```python Python
import httpx

s = httpx.post("https://app.tavat.com.br/api/auth/login",
               json={"cpf": "52998224725", "password": "sua-senha"}).json()
token = s["access_token"]
```
:::

Resposta:

```json
{
  "access_token": "eyJhbGciOi...",
  "refresh_token": "v1.Mr5...",
  "expires_in": 3600,
  "expires_at": 1797730000
}
```

:::atencao Use uma conta própria para a integração
Crie um usuário só para a integração, com o papel mínimo necessário, e guarde a senha num cofre. Nunca coloque CPF
ou senha em URLs.
:::

## Usar o token

Envie o `access_token` em todas as chamadas:

```bash
curl https://app.tavat.com.br/api/me -H "Authorization: Bearer $TOKEN"
```

`GET /me` devolve o seu perfil, as empresas e papéis (`memberships`), se você é da equipe Tavat e se é
profissional. Os `tenant_id` das outras rotas vêm daqui.

## Renovar

O token expira (veja `expires_at`). Renove com o `refresh_token`; cada renovação devolve um par novo.

:::api auth POST /auth/refresh
Corpo: `{"refresh_token": "..."}`. Responde no mesmo formato do login.
:::

## Primeiro acesso

:::api auth POST /auth/activate
Corpo: `{"cpf", "code", "password"}`. Cria ou redefine a senha com o código de 6 dígitos.
:::
