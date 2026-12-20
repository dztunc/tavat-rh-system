import { navTree } from "@/lib/docs/source";

// Índice para IAs (padrão llms.txt): o que é a Tavat e um link .md por página.
export const dynamic = "force-static";

export function GET() {
  const lines = [
    "# Tavat",
    "",
    "> Escalas de trabalho 5x2 automáticas para empresas (RH, gerentes e colaboradores) e o marketplace Tavat Profissionais para cobrir lacunas. Esta é a documentação oficial; cada página diz o que existe hoje e o que ainda é planejado.",
    "",
    "- Documentação completa em um arquivo: /docs/llms-full.txt",
    "- Referência da API (OpenAPI): /api/openapi.json · Scalar: /api/reference",
    "",
  ];
  for (const s of navTree()) {
    lines.push(`## ${s.label}`, "");
    for (const p of s.pages) lines.push(`- [${p.title}](${p.href}.md): ${p.description}`);
    lines.push("");
  }
  return new Response(lines.join("\n"), { headers: { "content-type": "text/plain; charset=utf-8" } });
}
