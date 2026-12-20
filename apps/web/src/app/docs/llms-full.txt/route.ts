import { allPages, pageMarkdown } from "@/lib/docs/source";

// A documentação inteira em texto puro. O agente da documentação (API) também lê daqui.
export const dynamic = "force-static";

export function GET() {
  const body = allPages()
    .map((p) => `<!-- pagina: ${p.href} -->\n${pageMarkdown(p)}`)
    .join("\n\n---\n\n");
  return new Response(body, { headers: { "content-type": "text/plain; charset=utf-8" } });
}
