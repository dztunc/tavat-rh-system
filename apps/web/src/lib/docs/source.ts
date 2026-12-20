// Conteúdo da documentação: arquivos .md em content/docs/<seção>/<página>.md.
// Lido só no build (as páginas são estáticas), então o container não precisa da pasta content.
import fs from "node:fs";
import path from "node:path";

export type DocMeta = {
  title: string;
  description: string;
  order: number;
  audience?: string;
  plan?: string;
  status?: "disponivel" | "parcial" | "planejado";
  updated?: string;
  owner?: string;
  minutes: number;
};

export type DocPage = DocMeta & {
  slug: string[];          // ["escalas", "gerar"]
  href: string;            // /docs/escalas/gerar
  section: string;
  body: string;            // markdown sem o cabeçalho
  headings: { id: string; text: string; level: number }[];
};

export const SECTIONS: { key: string; label: string; icon: string; blurb: string }[] = [
  { key: "comecar", label: "Começar", icon: "book", blurb: "O que é a Tavat, primeiros passos por papel e glossário." },
  { key: "rh", label: "RH e gestão", icon: "team", blurb: "Empresas, importação de pessoas, regras, escalas e planejamento 5x2." },
  { key: "colaboradores", label: "Colaboradores", icon: "user", blurb: "Primeiro acesso por CPF, ver a escala e confirmar a leitura." },
  { key: "marketplace", label: "Marketplace", icon: "brief", blurb: "Como as vagas são abertas, preenchidas, pagas e avaliadas." },
  { key: "profissionais", label: "Profissionais Tavat", icon: "bolt", blurb: "Cadastro, perfil, vagas, trabalhos e reputação." },
  { key: "ia", label: "IA na Tavat", icon: "spark", blurb: "O que cada assistente faz, o que não faz e como os dados são tratados." },
  { key: "planos", label: "Planos e preços", icon: "tag", blurb: "Planos, demonstração, POC e limites de pessoas." },
  { key: "seguranca", label: "Segurança e LGPD", icon: "shield", blurb: "Isolamento por empresa, dados pessoais, auditoria." },
  { key: "api", label: "API", icon: "code", blurb: "Autenticação, primeiros passos, erros e a referência no Scalar." },
  { key: "novidades", label: "Novidades", icon: "pulse", blurb: "O que mudou na Tavat, por data." },
];

const ROOT = path.join(process.cwd(), "content", "docs");

export function slugify(text: string): string {
  return text
    .normalize("NFKD").replace(/[\u0300-\u036f]/g, "")
    .toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

function parseFrontmatter(raw: string): { data: Record<string, string>; body: string } {
  const m = raw.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?/);
  if (!m) return { data: {}, body: raw };
  const data: Record<string, string> = {};
  for (const line of m[1].split(/\r?\n/)) {
    const i = line.indexOf(":");
    if (i > 0) data[line.slice(0, i).trim()] = line.slice(i + 1).trim().replace(/^"(.*)"$/, "$1");
  }
  return { data, body: raw.slice(m[0].length) };
}

function headingsOf(body: string) {
  const out: DocPage["headings"] = [];
  let fence = false;
  for (const line of body.split(/\r?\n/)) {
    if (line.startsWith("```")) fence = !fence;
    if (fence) continue;
    const h = line.match(/^(#{2,3})\s+(.+)$/);
    if (h) out.push({ level: h[1].length, text: h[2].trim(), id: slugify(h[2]) });
  }
  return out;
}

let cache: DocPage[] | null = null;

export function allPages(): DocPage[] {
  if (cache && process.env.NODE_ENV === "production") return cache;
  const pages: DocPage[] = [];
  for (const sec of SECTIONS) {
    const dir = path.join(ROOT, sec.key);
    if (!fs.existsSync(dir)) continue;
    for (const file of fs.readdirSync(dir).filter((f) => f.endsWith(".md"))) {
      const { data, body } = parseFrontmatter(fs.readFileSync(path.join(dir, file), "utf8"));
      const name = file.replace(/\.md$/, "");
      const slug = name === "index" ? [sec.key] : [sec.key, name];
      const words = body.split(/\s+/).length;
      pages.push({
        slug, href: `/docs/${slug.join("/")}`, section: sec.key, body,
        title: data.title ?? name, description: data.description ?? "",
        order: Number(data.order ?? (name === "index" ? 0 : 50)),
        audience: data.audience, plan: data.plan, owner: data.owner, updated: data.updated,
        status: data.status as DocMeta["status"],
        minutes: Math.max(1, Math.round(words / 200)),
        headings: headingsOf(body),
      });
    }
  }
  const secIdx = (k: string) => SECTIONS.findIndex((s) => s.key === k);
  pages.sort((a, b) => secIdx(a.section) - secIdx(b.section) || a.order - b.order || a.title.localeCompare(b.title));
  cache = pages;
  return pages;
}

export function getPage(slug: string[]): DocPage | undefined {
  const key = slug.join("/");
  return allPages().find((p) => p.slug.join("/") === key);
}

export function navTree() {
  const pages = allPages();
  return SECTIONS.map((s) => ({ ...s, pages: pages.filter((p) => p.section === s.key) })).filter((s) => s.pages.length);
}

export function neighbors(page: DocPage) {
  const pages = allPages();
  const i = pages.findIndex((p) => p.href === page.href);
  return { prev: i > 0 ? pages[i - 1] : undefined, next: i < pages.length - 1 ? pages[i + 1] : undefined };
}

/** Markdown "limpo" (sem as diretivas :::) para .md, llms-full.txt e a busca. */
export function plainMarkdown(body: string): string {
  return body
    .replace(/^:::live\s+(\S+).*$/gm, "")
    .replace(/^:::api\s+(\S+)\s+(\S+)\s+(\S+).*$/gm, "Endpoint: $2 /api$3")
    .replace(/^:::(nota|dica|atencao|planejado|perigo)\s*(.*)$/gm, (_, k: string, t: string) =>
      `> **${{ nota: "Nota", dica: "Dica", atencao: "Atenção", planejado: "Ainda não é possível", perigo: "Cuidado" }[k]}${t ? `: ${t}` : ""}**`)
    .replace(/^:::\w*.*$/gm, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export function pageMarkdown(p: DocPage): string {
  const meta = [p.audience && `Para: ${p.audience}`, p.plan && `Plano: ${p.plan}`, p.updated && `Revisado em: ${p.updated}`]
    .filter(Boolean).join(" · ");
  return `# ${p.title}\n\n${p.description}\n\n${meta ? `${meta}\n\n` : ""}${plainMarkdown(p.body)}\n`;
}

export function searchIndex() {
  return allPages().map((p) => ({
    href: p.href, title: p.title, description: p.description,
    section: SECTIONS.find((s) => s.key === p.section)?.label ?? p.section,
    headings: p.headings.map((h) => ({ id: h.id, text: h.text })),
    text: plainMarkdown(p.body).replace(/[#>*`|_\[\]()]/g, " ").replace(/\s+/g, " ").slice(0, 6000),
  }));
}
