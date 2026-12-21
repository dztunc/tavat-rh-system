---
title: Como a IA trata os dados
description: O que cada assistente envia ao modelo, o que nunca envia e quem pode ver o quê.
order: 3
audience: Todos
plan: Todos os planos
status: disponivel
updated: 2026-12-21
owner: time de Segurança
---

## Princípios

- **Mesmas permissões que você.** As ferramentas da IA rodam com a sua identidade e passam pelo isolamento do banco
  (RLS). A IA nunca vê mais do que você veria na tela.
- **Só o necessário.** Cada assistente recebe só os dados da tarefa.
- **Humano no controle.** A IA cria rascunhos e sugestões; ações definitivas são suas.

## O que vai para o modelo

| Assistente | Envia | Não envia |
|---|---|---|
| Cadastro do site | as últimas 8 mensagens, até 300 caracteres cada | nada do banco |
| Empresa | nomes, dias e horas das equipes que você gerencia, regras, ausências, trabalhos do marketplace em números, faturas (só para admin e financeiro), plano e verificação | CPF, matrícula, contatos, local das marcações, dados do pagador, nomes de profissionais, outras equipes |
| Documentação | sua pergunta, a documentação e o seu papel | nome, CPF, dados da empresa |
| Backoffice | números agregados das empresas | dados pessoais dos colaboradores |

## O que a Tavat guarda

| O quê | Por quanto tempo | Quem vê |
|---|---|---|
| Conversas com os assistentes da Empresa, da Documentação e do Backoffice: suas perguntas, as respostas e o que as ferramentas consultaram para responder | 90 dias desde a última mensagem; depois são apagadas automaticamente | só você |
| Medição de uso de cada pergunta: assistente, empresa, quantidade de texto processado (tokens), tempo e se deu certo | sem prazo; se a empresa sair da Tavat, o registro perde o vínculo com ela e com você | a equipe Tavat, só em números somados por empresa |
| Pedidos que você registra de propósito ("Registrar como sugestão") | até o pedido ser resolvido | a equipe Tavat |

- A conversa guardada serve para você continuar de onde parou e rever o que a IA respondeu. No assistente da
  empresa, o botão **Apagar conversa** remove a conversa aberta na hora.
- A medição de uso não guarda o texto das perguntas nem das respostas.
- O cadastro do site não guarda a conversa: só o que você preencheu no formulário.

## Fornecedor

Os modelos são do Claude (Anthropic), chamados pela API da Tavat. A Anthropic recebe o que vai para o modelo (tabela
acima) para gerar a resposta.

Se a empresa colocou a chave dela em **IA**, as perguntas ao assistente da empresa vão pela conta da empresa na
Anthropic, e valem as condições dessa conta. A chave fica cifrada no banco da Tavat; nem a tela nem a equipe Tavat
conseguem lê-la de volta.

Veja também [Segurança e LGPD](/docs/seguranca).
