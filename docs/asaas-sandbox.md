# Asaas sandbox: passo a passo

Para testar cobranças de verdade, mas sem dinheiro real, na Tavat rodando local. Sem a chave, a Tavat continua em
**modo simulado**, e nada disso é necessário para desenvolver.

## Preciso de conta?

**Sim, de uma conta no sandbox**, que é **separada** da conta de produção. Mesmo quem já tem conta no Asaas cria
outra para testar. As chaves de sandbox só funcionam no sandbox (`https://api-sandbox.asaas.com/v3`), e as de
produção só em produção. O sandbox não movimenta dinheiro, e a conta é aprovada automaticamente quando os dados
obrigatórios são válidos.

## 1. Criar a conta de teste

1. Abra https://sandbox.asaas.com e faça o cadastro normal, com os dados da empresa (a Tavat).
2. Use um e-mail que você acessa, porque o Asaas manda confirmações.
3. Guarde a senha no gerenciador de senhas, junto com a anotação "Asaas **sandbox**".

## 2. Gerar a chave de API

1. No painel do sandbox, entre como **administrador**.
2. Abra o menu do usuário (canto superior direito) → **Integrações** → aba **Chaves de API** → **Gerar chave de API**
   (direto: https://sandbox.asaas.com/customerApiAccessToken/index). A chave só pode ser criada pela interface web,
   não pelo app.
3. A chave aparece **uma vez só**. Copie direto para o `.env` (passo 3) e para o gerenciador de senhas.
4. Nunca coloque a chave no código, em print, em chat ou em issue.

## 3. Configurar a Tavat

No arquivo `.env` da raiz do repositório (ele fica fora do git):

```env
ASAAS_API_KEY=<a chave do sandbox>
ASAAS_ENV=sandbox
ASAAS_WEBHOOK_TOKEN=<um texto aleatório longo, inventado por você>
```

Para gerar o token do webhook: `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

Depois, reinicie a API e o worker:

```bash
docker compose up -d api worker
```

## 4. Receber os webhooks no seu computador

O Asaas avisa a Tavat quando uma cobrança é paga, e para isso precisa de um endereço público. Local, use um túnel
temporário da Cloudflare:

```bash
cloudflared tunnel --url http://localhost:8090
```

Ele mostra um endereço `https://<algo>.trycloudflare.com`. No painel do sandbox, em menu do usuário → **Integrações** → aba **Webhooks** → **+ Adicionar Webhook**
(direto: https://sandbox.asaas.com/customerConfigIntegrations/webhooks):

| Campo | Valor |
|---|---|
| URL | `https://<algo>.trycloudflare.com/api/billing/webhook/asaas` |
| Token de autenticação | o mesmo `ASAAS_WEBHOOK_TOKEN` do `.env` |
| Eventos | os de cobrança (`PAYMENT_*`) |
| Situação | ativo |

O endereço do túnel muda a cada execução. Quando mudar, atualize a URL no painel.

## 5. Testar a assinatura de ponta a ponta

1. Entre como Alice (admin da Empresa A, ver `ACESSOS-TESTE.md`) → **Assinatura** → contrate um plano.
2. Confira no painel do sandbox, em **Cobranças**, que o cliente e a cobrança apareceram.
3. Na cobrança, use a confirmação manual de pagamento do sandbox (por exemplo, "Confirmar recebimento em dinheiro").
4. O Asaas chama o webhook e a fatura fica paga na tela **Assinatura**.
5. Se não ficar, veja `docker compose logs api` e o histórico de envios do webhook no painel.

### Webhook recusado com 401

Ao recusar uma chamada, a API registra no log o tamanho do token recebido e os nomes dos cabeçalhos, nunca os
valores. O token certo tem o tamanho de `ASAAS_WEBHOOK_TOKEN`.

- **Tamanho diferente:** o token no painel não é igual ao do `.env`. Cole de novo, sem espaços nem aspas.
- **0 caracteres:** o Asaas não mandou o cabeçalho `asaas-access-token`. Em 20/12/2026, um webhook criado pelo
  painel do sandbox (versão 2) ficou assim mesmo com o token salvo, e regravar o token não resolveu. Um webhook novo,
  criado pela API com `apiVersion: 3` e o token na criação, funcionou na primeira chamada:

  ```bash
  docker compose exec api python - <<'EOF'
  import os, httpx
  h = {"access_token": os.environ["ASAAS_API_KEY"]}
  print(httpx.post("https://api-sandbox.asaas.com/v3/webhooks", headers=h, json={
      "name": "tavat-local", "url": "https://<algo>.trycloudflare.com/api/billing/webhook/asaas",
      "email": "<seu e-mail>", "enabled": True, "interrupted": False, "apiVersion": 3,
      "authToken": os.environ["ASAAS_WEBHOOK_TOKEN"], "sendType": "SEQUENTIALLY",
      "events": ["PAYMENT_CREATED", "PAYMENT_UPDATED", "PAYMENT_CONFIRMED", "PAYMENT_RECEIVED",
                 "PAYMENT_OVERDUE", "PAYMENT_DELETED", "PAYMENT_REFUNDED", "PAYMENT_RECEIVED_IN_CASH_UNDONE"]}).status_code)
  EOF
  ```

  Depois, desative o webhook antigo no painel para ele parar de acumular penalidades.

Limitações do sandbox:

- não aplica juros, multa e desconto em boleto ou Pix;
- o QR Code Pix não é um QR de verdade;
- não envia WhatsApp;
- não simula antecipação.

## 6. Próximo passo: split dos trabalhos (ainda não implementado)

É o que vai fazer o pagamento da diária passar pela plataforma (ponto 4.6 de
[modelo-intermediacao.md](modelo-intermediacao.md)). Como vai funcionar:

- **Subconta do profissional:** na primeira vez, a Tavat cria uma subconta (`POST /v3/accounts`) e guarda o
  `walletId`. O sandbox permite até 20 subcontas por dia. O link de envio de documentos no sandbox é de mentira.
- **Cobrança do trabalho:** a cobrança à empresa leva um `split` com `walletId` e `fixedValue`.
  - Use valor fixo, não percentual: o `percentualValue` é calculado sobre o valor **líquido** (depois das taxas
    do Asaas), o que mexeria na parte do profissional.
- **Quando o dinheiro é repassado:** o repasse é automático quando a cobrança é recebida. Cada repasse liquidado
  gera o evento `PAYMENT_SPLIT_DONE`.
  - Estornar a cobrança estorna os repasses.
  - Uma divergência gera `PAYMENT_SPLIT_DIVERGENCE_BLOCK`, com 2 dias úteis para corrigir.

Com a chave do passo 2 no `.env`, esse fluxo pode ser desenvolvido e testado inteiro no sandbox.

## Fontes

- [Asaas: Sandbox](https://docs.asaas.com/docs/sandbox.md)
- [Asaas: Chaves de API](https://docs.asaas.com/docs/chaves-de-api.md)
- [Asaas: O que pode ser testado](https://docs.asaas.com/docs/o-que-pode-ser-testado)
- [Asaas: FAQ do split](https://docs.asaas.com/docs/faq-do-split)
- [Asaas: Criar subconta](https://docs.asaas.com/reference/criar-subconta)
