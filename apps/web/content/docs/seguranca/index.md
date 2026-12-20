---
title: Segurança e LGPD
description: Como a Tavat isola os dados de cada empresa, quem vê o quê e o que fica registrado.
order: 0
audience: TI, jurídico e RH
plan: Todos os planos
status: parcial
updated: 2026-12-19
owner: time de Segurança
---

## Isolamento por empresa

Cada empresa é um espaço separado. O isolamento não depende só do código do app: ele está **no banco de dados**
(Row Level Security do PostgreSQL). Toda consulta, inclusive as feitas pela API e pela IA, roda com a identidade de
quem está logado, e o banco só devolve as linhas que essa pessoa pode ver.

Além disso, as chaves dos registros incluem a empresa, de modo que um registro nunca aponta para dados de outra.

## Quem vê o quê

| Pessoa | Vê |
|---|---|
| Colaborador | o próprio cadastro, as próprias escalas publicadas e as próprias ausências |
| Gerente | as equipes ligadas a ele |
| RH e administrador | a empresa inteira |
| Profissional Tavat | as vagas compatíveis e os próprios trabalhos |
| Equipe Tavat | números agregados das empresas; **não** lê colaboradores nem escalas |

A equipe Tavat vê os dados de contato de quem se cadastrou pelo site e dos profissionais, para dar suporte.

## Dados pessoais

- O login é pelo CPF; a senha é guardada pelo serviço de autenticação, nunca em texto.
- No marketplace, a empresa vê só o primeiro nome do candidato até aceitar.
- Pedidos registrados pela IA da documentação não levam nome, CPF ou contato.

## Auditoria

Alterações em empresas, unidades, equipes, colaboradores, acessos, versões de escala, ausências, vagas,
candidaturas, trabalhos, assinaturas e remanejamentos ficam registradas (quem, quando, antes e depois).

:::planejado
- Tela de auditoria para a empresa consultar o histórico (hoje o registro existe, mas não há tela).
- Exportação e exclusão de dados a pedido do titular pelo app (hoje via equipe Tavat).
- SSO e política de retenção configurável.
:::

## Limites de uso

As rotas públicas do site (cadastro e conversa) têm limite de tentativas por endereço. A IA da documentação tem
limite diário por pessoa.
