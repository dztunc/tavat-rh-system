import Link from "next/link";
import { CodeTabs } from "@/components/docs/code";
import { DIcon } from "@/components/docs/icons";
import { Chip, HomeAsk, StatusCard } from "@/components/docs/parts";
import { allPages, getPage, navTree } from "@/lib/docs/source";

export const dynamic = "force-static";

const POPULAR = [
  ["Importar colaboradores por CSV", "importar csv"],
  ["Gerar a escala do mês", "gerar escala"],
  ["Domingos de folga", "domingo folga"],
  ["Cobrir lacunas com o marketplace", "lacunas marketplace"],
  ["Planejamento 5x2", "planejamento 5x2"],
  ["Autenticar na API", "autenticação api"],
];

const START = [
  ["Cadastre a empresa", "Pelo site, com CNPJ e CPF. A demonstração de 48 h começa no primeiro acesso.", "/docs/comecar/primeiros-passos"],
  ["Importe as pessoas", "Suba o CSV. A Tavat confere CPF, e-mail e equipes antes de gravar.", "/docs/rh/importar-csv"],
  ["Ajuste as regras", "Turno padrão, mínimo de pessoas por dia e domingos de folga.", "/docs/rh/regras"],
  ["Gere e publique", "O motor monta o mês; você revisa, publica e a equipe dá ciência.", "/docs/rh/gerar-escala"],
];

export default function DocsHome() {
  const tree = navTree().filter((s) => !["novidades", "comecar"].includes(s.key));
  const total = allPages().length;
  const news = (getPage(["novidades"])?.headings ?? []).filter((h) => h.level === 2).slice(0, 5)
    .map((h) => { const [d, c, ...t] = h.text.split(" · "); return { d, c, t: t.join(" · "), id: h.id }; });
  return (
    <main>
      <section className="dx-hero">
        <div className="dx-hero-in">
          <span className="dx-hero-badge"><DIcon name="spark" size={14} />A IA responde com base nesta documentação</span>
          <h1>Como podemos ajudar?</h1>
          <p>Tudo o que a Tavat faz: escalas, marketplace, planos, segurança e API. Pergunte do seu jeito.</p>
          <HomeAsk />
          <small><DIcon name="lock" size={13} />Respostas da IA para quem está logado. A busca é aberta. Atalho: <kbd>Ctrl K</kbd></small>
        </div>
      </section>
      <div className="dx-home">
        <div className="dx-pops">{POPULAR.map(([l, q]) => <Chip key={l} q={q}>{l}</Chip>)}</div>

        <section aria-labelledby="pub">
          <h2 id="pub" className="dx-h2">Escolha por onde começar</h2>
          <p className="dx-lead-s">{total} páginas. Cada guia diz quem pode fazer aquilo, em qual plano, e o que ainda não existe.</p>
          <div className="dx-aud">
            {tree.map((s) => (
              <Link key={s.key} href={s.pages[0].href} className="dx-aud-c">
                <span className="dx-aud-ic"><DIcon name={s.icon} size={20} /></span>
                <b>{s.label}</b>
                <span>{s.blurb}</span>
                <em>{s.key === "api" ? "Guias + referência no Scalar" : `${s.pages.length} ${s.pages.length === 1 ? "página" : "páginas"}`}<DIcon name="arrow" size={14} /></em>
              </Link>
            ))}
          </div>
        </section>

        <div className="dx-two">
          <section className="dx-panel">
            <div className="dx-panel-h"><h2>Comece em 5 minutos</h2><Link href="/docs/comecar/primeiros-passos">Ver o guia completo</Link></div>
            <ol className="dx-start">
              {START.map(([t, d, h], i) => (
                <li key={t}><span>{i + 1}</span><div><Link href={h}><b>{t}</b></Link><p>{d}</p></div></li>
              ))}
            </ol>
          </section>
          <section className="dx-panel dark">
            <div className="dx-panel-h"><span className="dx-aud-ic dark"><DIcon name="code" size={18} /></span><h2>API da Tavat</h2><em>v0.1 · REST + JSON</em></div>
            <p>Gere escalas, publique versões e abra vagas a partir do seu sistema. Mesmo login, mesmas regras de acesso.</p>
            <CodeTabs tabs={[
              { label: "curl", lang: "bash", code: `curl -X POST https://app.tavat.com.br/api/tenants/$TENANT/teams/$TEAM/schedules/generate \\\n  -H "Authorization: Bearer $TOKEN" \\\n  -H "Content-Type: application/json" \\\n  -d '{"month": "2027-01"}'` },
              { label: "JavaScript", lang: "js", code: `const r = await fetch(\`/api/tenants/\${tenant}/teams/\${team}/schedules/generate\`, {\n  method: "POST",\n  headers: { Authorization: \`Bearer \${token}\`, "Content-Type": "application/json" },\n  body: JSON.stringify({ month: "2027-01" }),\n});\nconst draft = await r.json();` },
            ]} scalar="/api/reference#tag/escalas/POST/tenants/{tenant_id}/teams/{team_id}/schedules/generate" />
            <div className="dx-row">
              <a href="/api/reference" className="dx-btn light sm">Referência no Scalar<DIcon name="arrow" size={15} /></a>
              <Link href="/docs/api/autenticacao" className="dx-btn outline sm">Guia de autenticação</Link>
            </div>
          </section>
        </div>

        <div className="dx-two">
          <section className="dx-news">
            <div className="dx-panel-h"><h2>Novidades</h2><Link href="/docs/novidades">Todas</Link></div>
            <ul>{news.map((n) => (
              <li key={n.id}><span>{n.d}</span><div><small>{n.c}</small><Link href={`/docs/novidades#${n.id}`}>{n.t}</Link></div></li>
            ))}</ul>
          </section>
          <section className="dx-side-col">
            <h2 className="dx-h3">Status</h2>
            <StatusCard />
            <div className="dx-llms">
              <b>Para outras IAs</b>
              <span>A documentação inteira em texto puro, para o seu assistente ler. Cada página também tem a versão <code>.md</code>.</span>
              <a href="/docs/llms.txt">/docs/llms.txt</a>
              <a href="/docs/llms-full.txt">/docs/llms-full.txt</a>
            </div>
          </section>
        </div>
      </div>
    </main>
  );
}
