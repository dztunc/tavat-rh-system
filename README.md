# Tavat

Plataforma com dois produtos sobre uma identidade única:

- **Tavat Empresas** — SaaS de escalas para RH e gerentes (fase atual).
- **Tavat Profissionais** — marketplace de disponibilidade de profissionais (fases seguintes).

Decisões de arquitetura: [plano.md](plano.md) e [plano-anexo-1.md](plano-anexo-1.md).

| Ambiente | Onde roda | Banco/Auth | Branch |
|---|---|---|---|
| Desenvolvimento | Docker local | Supabase local | `develop` |
| Produção | Hostinger VPS | Supabase Cloud | `main` |

## Estrutura

| Caminho | O que é |
|---|---|
| `apps/web` | Next.js: landing (`public/landing.html`) + app (`src/app/app`). O host decide: `app.*` → app, demais → landing |
| `apps/api` | FastAPI (`/api`) + worker `arq` (mesma imagem) |
| `supabase/migrations` | Schema do banco (multi-tenant + RLS) |
| `supabase/seed.sql` | Dados fictícios de desenvolvimento |
| `docker-compose.yml` | Traefik, web, api, worker, redis |
| `docker-compose.prod.yml` | HTTPS e domínios da VPS |

## Rodar local

Requer Docker Desktop e Node 22.

```bash
cp .env.example .env
npx supabase start          # Postgres, Auth e Storage locais (portas 553xx)
docker compose up -d --build
```

- Landing: http://localhost:8090
- App: http://app.localhost:8090
- API (Swagger): http://localhost:8090/api/docs
- Supabase Studio (banco): http://127.0.0.1:55323
- Traefik: http://localhost:8091

Usuários de teste (senha `tavat123`), todos em http://app.localhost:8090:

| CPF | Acesso | O que vê |
|---|---|---|
| 526.018.159-06 | RH — Grupo Exemplo A | Escalas, assistente, vagas, colaboradores, importação CSV |
| 083.016.613-05 | Gerente — Equipe 01 | Escalas e vagas da equipe dele |
| 186.091.390-34 | Colaboradora (cadastrada pelo RH) | Minha escala + ciência |
| 543.231.948-97 | Profissional (renda extra) | Vagas perto, candidaturas, trabalhos. É CLT no Grupo B, que fica bloqueado para ela |
| 757.491.186-06 | Equipe Tavat (owner) | Backoffice: empresas, assinaturas, cadastros, profissionais |
| 996.030.824-30 | RH — Grupo Exemplo B | Isolamento entre empresas |

Primeiro acesso de quem ainda não tem senha: Diego (628.194.821-12), com o código que o RH gera em Colaboradores.

Claude (assistentes e atendimento da landing): coloque a chave pela tela. A da plataforma fica no backoffice,
em **Uso da IA**, e cada empresa pode pôr a sua em **IA** (só o admin dela). Com a chave da empresa, o assistente
dela usa a conta dela na Anthropic, sem os limites de perguntas do plano. As chaves ficam cifradas com
`AI_KEYS_SECRET`, obrigatório fora do desenvolvimento. `ANTHROPIC_API_KEY` no `.env` continua valendo como última
alternativa. Sem chave nenhuma, a landing usa o roteiro local e os assistentes ficam desligados.
Modelo em `CLAUDE_MODEL` (padrão `claude-opus-5-5`), com fallback do servidor ativado para recusas.

Comandos úteis:

```bash
npx supabase db reset              # recria o banco: migrations + seed
npx supabase migration new <nome>  # nova migration
npx supabase db reset && cd apps/api && pytest   # testes de integração (partem do seed limpo)
cd apps/web && npm run dev         # frontend com hot reload em :3000 (API_PROXY_URL=http://localhost:8000)
```

## Login

CPF + senha. O Supabase Auth exige e-mail, então cada usuário tem um e-mail técnico
`<cpf>@login.tavat.com.br`. O primeiro acesso (e a redefinição de senha) usa um código de 6 dígitos
gerado pelo RH (ou pelo cadastro da landing, ou pelo backoffice), válido por 72 h, com no máximo 5 tentativas.
Em desenvolvimento o código aparece na tela; na etapa 2 vai por WhatsApp. Um cadastro público nunca redefine
a senha de um CPF que já tem conta.

## Planejamento 5x2 e planos

**Loja de exemplo:** a unidade "Concessionária Goiânia" do Grupo Exemplo A tem 37 vendedores, 2 no caixa, 2 na entrega de veículos e 2 na recepção. Todos trabalham das 9h às 18h, de segunda a sábado.

**Planejamento** (login de RH 526.018.159-06, aba "Planejamento 5x2"): compara três cenários.

| Cenário | O que faz |
|---|---|
| 5x2 simples | Todos folgam no mesmo dia |
| Revezamento | As folgas se distribuem na semana; você pode concentrar as lacunas em dias que escolher, como os sábados |
| Com cobertura | Cada lacuna vira vaga no marketplace ou remanejamento interno |

Cada escala passa pela validação da CLT. "Aplicar planejamento" cria rascunhos na aba Escalas, os remanejamentos e as vagas.

**Planos de assinatura** (login Tavat 757.491.186-06, aba Planos):

| Plano | Tipo | Limite | Validade | Preço |
|---|---|---|---|---|
| Demonstração 48h | demonstração | 20 pessoas | 48 h | grátis |
| POC 30 dias | POC, interno | 200 pessoas | 30 dias | grátis |
| Essencial | pago | 50 pessoas | sem prazo | R$ 5/pessoa, mínimo R$ 199 |
| Profissional | pago | 500 pessoas | sem prazo | R$ 4,50/pessoa |
| Rede | sob consulta | sem limite | sem prazo | fale com a gente |

O banco garante o limite de pessoas e o prazo: a importação além do limite ou após o vencimento retorna 402. Cadastros vindos da landing começam na Demonstração 48h.

## Segurança multi-tenant

- Toda tabela de negócio tem `tenant_id` e FKs compostas `(tenant_id, id)`.
- A API executa as consultas do usuário como o papel `authenticated` com as claims do JWT: o RLS vale também no backend.
- A identidade (`identity.user_profiles`) e o perfil profissional (`professionals.*`) são globais e pertencem à pessoa; os vínculos de emprego são privados de cada empresa.
- `apps/api/tests` cobre leitura, escrita e referência cruzada entre empresas.

## Produção (VPS)

1. DNS na Cloudflare apontando para a VPS (proxy desligado até emitir o certificado).
2. Portas 80 e 443 liberadas.
3. Aplicar as migrations no Supabase Cloud: `npx supabase link` + `npx supabase db push`.
4. Na VPS:

```bash
git clone https://github.com/dztunc/tavat-rh-system.git tavat && cd tavat
cp .env.example .env   # preencher a seção de produção
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```
