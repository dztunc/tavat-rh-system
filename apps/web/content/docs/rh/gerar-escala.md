---
title: Gerar e publicar uma escala
description: O motor monta o mês inteiro respeitando as regras da equipe. Você revisa, ajusta e publica.
order: 6
audience: RH, administradores e gerentes
plan: Todos os planos
status: disponivel
updated: 2026-12-19
owner: time de Escalas
---

:::nota Antes de começar
A empresa precisa ter **pelo menos um turno** e a equipe precisa ter **colaboradores ativos**. Confira também o
mínimo por dia em [Turnos e regras da equipe](/docs/rh/regras): é ele que define as lacunas.
:::

## Pelo app

:::passos
### Gere o rascunho

Em **Escalas**, escolha a equipe e o mês e clique em **Gerar**. O motor (OR-Tools) leva alguns segundos e cria um
**rascunho** numerado (v1, v2…). Nada muda para a equipe até você publicar.

### Revise

A grade mostra cada pessoa e cada dia: **T** trabalha, **F** folga, ausências em amarelo e travadas. Embaixo de
cada dia aparece a cobertura (pessoas escaladas / mínimo). Os conflitos aparecem em lista:

- **Erros** (impedem publicar): alguém escalado durante ausência, mais dias seguidos que o permitido.
- **Avisos** (não impedem): semana com dias de trabalho diferentes do esperado, domingos seguidos sem folga,
  cobertura abaixo do mínimo.

### Ajuste

Clique num dia para alternar entre trabalho e folga. Os conflitos são recalculados na hora.

### Publique

**Publicar** torna esta a versão oficial. A versão publicada anterior vira **substituída** e os outros rascunhos
da mesma escala são descartados.

### Acompanhe a ciência

Cada colaborador vê a escala em **Minha escala** e toca em **Estou ciente**. Você acompanha quantos já deram ciência.
:::

## Lacunas

Dias abaixo do mínimo ficam com turnos sem cobertura. A empresa decide como resolver (trocar folgas, remanejar,
contratar). Se quiser, pode levá-los ao marketplace: em **Levar lacunas ao marketplace**, a Tavat cria um rascunho
de vaga por dia futuro com turnos sem cobertura, já com o número de pessoas que faltam. Nada é publicado até você
revisar e publicar cada rascunho em **Vagas**. Veja [Abrir vagas e cobrir lacunas](/docs/marketplace/abrir-vagas).

:::planejado Notificações
A equipe ainda não recebe aviso por WhatsApp ou push quando a escala é publicada: ela vê ao abrir o app.
:::

## Pela API

O mesmo fluxo pela API: gere um rascunho, leia a grade e publique.

:::codigo escalas POST /tenants/{tenant_id}/teams/{team_id}/schedules/generate
```bash curl
curl -X POST https://app.tavat.com.br/api/tenants/$TENANT/teams/$TEAM/schedules/generate \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"month": "2027-01"}'
```
```js JavaScript
const r = await fetch(`/api/tenants/${tenant}/teams/${team}/schedules/generate`, {
  method: "POST",
  headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  body: JSON.stringify({ month: "2027-01" }),
});
const { version_id, version_no, summary } = await r.json();
```
```python Python
import httpx

r = httpx.post(
    f"https://app.tavat.com.br/api/tenants/{tenant}/teams/{team}/schedules/generate",
    headers={"Authorization": f"Bearer {token}"},
    json={"month": "2027-01"},
)
draft = r.json()
print(draft["version_no"], draft["summary"])
```
:::

A resposta traz `schedule_id`, `version_id`, `version_no` e um `summary` com a cobertura, os domingos de folga e as
folgas de fim de semana de cada pessoa. Em vez de `month`, dá para mandar `start` e `end` (até 62 dias).

:::api escalas GET /tenants/{tenant_id}/versions/{version_id}
Grade da versão, com os conflitos recalculados.
:::

:::api escalas POST /tenants/{tenant_id}/versions/{version_id}/publish
Publica. Responde 409 "Corrija os conflitos antes de publicar" se houver erros.
:::

## Perguntas frequentes

**Posso gerar de novo?** Sim. Cada geração cria um novo rascunho; os anteriores continuam até você publicar ou
descartar.

**O motor muda tudo a cada geração?** Não. Ele tenta mudar pouco em relação à versão publicada da mesma escala.

**Quanto tempo leva?** Até cerca de 10 segundos por equipe.
