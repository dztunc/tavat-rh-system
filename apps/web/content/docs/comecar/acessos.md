---
title: Login, primeiro acesso e espaços
description: Como entrar com CPF e senha, criar a senha com o código do RH e trocar entre empresa, renda extra e backoffice.
order: 2
audience: Todos
plan: Todos os planos
status: parcial
updated: 2026-12-19
owner: time de Plataforma
---

## Entrar

Na Tavat o login é o **CPF e a senha**. Não usamos e-mail para entrar, porque muitos colaboradores não têm um.

- O CPF é conferido pelos dígitos verificadores antes de qualquer tentativa.
- Senha errada mostra "CPF ou senha incorretos".
- Depois de muitas tentativas seguidas, o login pede para aguardar alguns minutos.

A sessão fica salva no navegador e é renovada sozinha. Se ela expirar, o app pede para entrar de novo.

## Primeiro acesso

Quem ainda não tem senha usa o **código de primeiro acesso**:

:::passos
### Receba o código

O RH gera o código no menu **Colaboradores** (botão **Gerar código**). O código vai sozinho pelo **WhatsApp** do
colaborador (ou por e-mail, se não houver celular) e também aparece na tela do RH, para entregar em mãos se preciso.
Quem se cadastrou pelo site recebe o código no fim do cadastro.

### Abra "Primeiro acesso"

Na tela de login, toque em **Primeiro acesso ou esqueceu a senha? Use o código do RH**.

### Crie a senha

Informe CPF, código e uma senha de pelo menos 8 caracteres.
:::

Regras do código:

| Regra | Valor |
|---|---|
| Formato | 6 dígitos |
| Validade | 72 horas |
| Tentativas erradas | no máximo 5 |
| Uso | uma vez só; gerar um código novo invalida os anteriores |

## Esqueci a senha

Na tela de login, **Esqueci a senha** pede o CPF e manda um código pelo WhatsApp ou e-mail cadastrado. O código vale
**1 hora** e só pode ser usado uma vez. Com ele, a pessoa cria uma senha nova e todas as sessões abertas em outros
aparelhos são encerradas.

Quem não tem celular nem e-mail cadastrado pede ao RH: o botão **Redefinir senha** no menu Colaboradores gera um código novo.

## Verificação em duas etapas

No botão **Segurança** (topo do app), qualquer pessoa pode ligar a verificação em duas etapas com um aplicativo
autenticador (Google Authenticator, Microsoft Authenticator, 1Password). A partir daí, o login pede a senha e o código
de 6 dígitos do aplicativo.

| Quem | Verificação em duas etapas |
|---|---|
| Equipe Tavat (backoffice) | obrigatória |
| Administradores das empresas | recomendada |
| Demais usuários | opcional |

Perdeu o celular? Na equipe Tavat, um owner redefine em **Equipe Tavat › Redefinir 2 etapas**.

## Termos de uso e privacidade

Os [termos de uso](/termos) e a [política de privacidade](/privacidade) têm versão. Quando sai uma versão nova, o app
mostra um aviso no próximo acesso e só continua depois do aceite. Fica registrado quem aceitou, quando e de onde.

## Espaços: uma conta, vários papéis

Um CPF pode estar em mais de uma empresa e também ser profissional Tavat. No menu do app, a pessoa escolhe o
**espaço** em que quer trabalhar:

| Espaço | Quem vê | Tela inicial |
|---|---|---|
| Empresa · Administrador ou RH | `tenant_admin` e `hr` | Painel do RH |
| Empresa · Gerente | `manager` | Minha equipe (só as equipes ligadas a ele) |
| Empresa · Colaborador | `employee` | Minha escala |
| Renda extra | qualquer pessoa | Vagas e trabalhos do marketplace |
| Backoffice Tavat | equipe Tavat | Gestão das empresas e planos |

A escolha fica salva no navegador. Empresas suspensas não aparecem na lista.

## Usuários e papéis da empresa

O administrador da empresa (ou o TI) convida pessoas no menu **Usuários** e escolhe o papel:

| Papel | O que faz |
|---|---|
| Admin da empresa | tudo, inclusive usuários e assinatura |
| RH | colaboradores, escalas e vagas de todas as equipes |
| Gerente | escalas e vagas só das equipes ou unidades escolhidas |
| TI | usuários e estrutura, sem ver escalas |
| Financeiro | assinatura, faturas e notas fiscais |
| Comprador do marketplace | abre e aprova vagas |
| Leitura | só consulta escalas |

Quem ainda não tem conta recebe o código de primeiro acesso por WhatsApp ou e-mail. Só um admin dá ou tira o papel de
admin, e a empresa sempre fica com pelo menos um admin ativo.
