import { allPages, getPage, pageMarkdown } from "@/lib/docs/source";

// Versão .md de cada página (o proxy reescreve /docs/x/y.md para cá).
export const dynamic = "force-static";
export const dynamicParams = false;

export function generateStaticParams() {
  return allPages().map((p) => ({ slug: p.slug }));
}

export async function GET(_: Request, { params }: { params: Promise<{ slug: string[] }> }) {
  const page = getPage((await params).slug);
  if (!page) return new Response("Página não encontrada", { status: 404 });
  return new Response(pageMarkdown(page), { headers: { "content-type": "text/markdown; charset=utf-8" } });
}
