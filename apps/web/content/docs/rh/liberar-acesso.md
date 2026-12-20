---
title: Liberar o acesso dos colaboradores
description: Gere o código de primeiro acesso, entregue ao colaborador e redefina senhas esquecidas.
order: 3
audience: RH e administradores
plan: Todos os planos
status: parcial
updated: 2026-12-19
owner: time de Plataforma
---

Depois da importação, cada colaborador precisa criar a própria senha para ver a escala no celular.

:::passos
### Gere o código

Em **Colaboradores**, encontre a pessoa e clique em **Gerar código**. O código tem 6 dígitos e vale **72 horas**.

### Entregue o código

Passe o código para a pessoa pelo canal que a empresa já usa. Ele aparece só uma vez na tela.

### A pessoa cria a senha

No app, em **Primeiro acesso**, ela informa CPF, código e uma senha de pelo menos 8 caracteres. Veja
[Login, primeiro acesso e espaços](/docs/comecar/acessos).
:::

:::planejado Envio por WhatsApp
O envio automático do código por WhatsApp está previsto para a etapa 2. Até lá, a entrega é manual.
:::

## Esqueceu a senha

Para quem já tem acesso, o botão vira **Redefinir senha**. Gerar um código novo invalida os anteriores. Depois de
5 tentativas erradas, o código deixa de valer e é preciso gerar outro.

:::api tenants POST /tenants/{tenant_id}/employees/{employee_id}/activation-code
Gera o código de primeiro acesso ou de redefinição. Devolve o código para o RH entregar.
:::
