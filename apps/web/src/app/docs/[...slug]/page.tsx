import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { DocsChat } from "@/components/docs/ai";
import { DIcon } from "@/components/docs/icons";
import { ChatFab, CopyMarkdown, Feedback, SideNav, Toc } from "@/components/docs/parts";
import { Markdown } from "@/lib/docs/markdown";
import { allPages, getPage, navTree, neighbors, SECTIONS } from "@/lib/docs/source";

export const dynamicParams = false;

export function generateStaticParams() {
  return allPages().map((p) => ({ slug: p.slug }));
}

type Props = { params: Promise<{ slug: string[] }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const page = getPage((await params).slug);
  return page ? { title: page.title, description: page.description } : {};
}

const STATUS = {
  disponivel: { cls: "ok", label: "Disponível" },
  parcial: { cls: "part", label: "Parte ainda não existe" },
  planejado: { cls: "plan", label: "Planejado" },
};

function fmt(d?: string) {
  if (!d) return "";
  const [y, m, day] = d.split("-");
  return `${day}/${m}/${y}`;
}

export default async function DocPage({ params }: Props) {
  const page = getPage((await params).slug);
  if (!page) notFound();
  const sec = SECTIONS.find((s) => s.key === page.section)!;
  const { prev, next } = neighbors(page);
  const tree = navTree().map((s) => ({ key: s.key, label: s.label, pages: s.pages.map((p) => ({ href: p.href, title: p.title, status: p.status })) }));
  const toc = page.headings.filter((h) => h.level === 2);
  const st = page.status ? STATUS[page.status] : undefined;

  return (
    <div className="dx-doc">
      <SideNav tree={tree} />
      <article className="dx-article">
        <div className="dx-crumb">
          <Link href="/docs">Docs</Link><span>/</span>
          {page.slug.length > 1 ? <Link href={`/docs/${page.section}`}>{sec.label}</Link> : <span>{sec.label}</span>}
          {page.slug.length > 1 && <><span>/</span><span aria-current="page">{page.title}</span></>}
        </div>
        <h1>{page.title}</h1>
        {page.description && <p className="dx-lead">{page.description}</p>}
        <div className="dx-meta">
          {page.audience && <span className="dx-badge"><DIcon name="team" size={14} />{page.audience}</span>}
          {page.plan && <span className="dx-badge"><DIcon name="tag" size={14} />{page.plan}</span>}
          {st && <span className={`dx-badge ${st.cls}`}>{st.label}</span>}
          <span className="dx-badge">{page.minutes} min de leitura</span>
          <span className="dx-sp" />
          <CopyMarkdown href={page.href} />
        </div>
        <div className="dx-prose">
          <Markdown source={page.body} />
        </div>
        <div className="dx-fb">
          <b>Esta página ajudou?</b>
          <Feedback page={page.href} />
          {(page.updated || page.owner) && (
            <small>{page.updated && `Revisado em ${fmt(page.updated)}`}{page.updated && page.owner && " · "}{page.owner && `dono: ${page.owner}`}</small>
          )}
        </div>
        <div className="dx-pn">
          {prev ? <Link href={prev.href}><small>Anterior</small><b>{prev.title}</b></Link> : <span />}
          {next ? <Link href={next.href} className="r"><small>Próximo</small><b>{next.title}</b></Link> : <span />}
        </div>
      </article>
      <aside className="dx-aside">
        <Toc items={toc} />
        <DocsChat page={page.href} />
      </aside>
      <ChatFab page={page.href} />
    </div>
  );
}
