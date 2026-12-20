"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { CopyButton } from "./code";
import { DocsChat } from "./ai";
import { DIcon } from "./icons";

type NavSec = { key: string; label: string; pages: { href: string; title: string; status?: string }[] };

export function SideNav({ tree }: { tree: NavSec[] }) {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const t = () => setOpen((o) => !o);
    window.addEventListener("docs:nav", t);
    return () => window.removeEventListener("docs:nav", t);
  }, []);
  useEffect(() => setOpen(false), [path]);
  return (
    <>
      {open && <div className="dx-scrim" onClick={() => setOpen(false)} />}
      <nav aria-label="Documentação" className={`dx-side${open ? " open" : ""}`}>
        <button type="button" className="dx-ibtn dx-side-x" aria-label="Fechar menu" onClick={() => setOpen(false)}><DIcon name="x" /></button>
        {tree.map((s) => (
          <div key={s.key} className="dx-side-g">
            <div className="dx-side-h">{s.label}</div>
            {s.pages.map((p) => (
              <Link key={p.href} href={p.href} aria-current={path === p.href ? "page" : undefined} className={path === p.href ? "on" : ""}>
                <span>{p.title}</span>
                {p.status === "planejado" && <i className="dx-dot plan" title="Planejado" />}
                {p.status === "parcial" && <i className="dx-dot part" title="Parte ainda não existe" />}
              </Link>
            ))}
          </div>
        ))}
      </nav>
    </>
  );
}

export function Toc({ items }: { items: { id: string; text: string }[] }) {
  const [on, setOn] = useState(items[0]?.id);
  useEffect(() => {
    const els = items.map((i) => document.getElementById(i.id)).filter(Boolean) as HTMLElement[];
    const io = new IntersectionObserver((entries) => {
      const vis = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (vis[0]) setOn(vis[0].target.id);
    }, { rootMargin: "-80px 0px -65% 0px" });
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, [items]);
  if (!items.length) return null;
  return (
    <nav aria-label="Nesta página" className="dx-toc">
      <div className="dx-side-h">Nesta página</div>
      {items.map((i) => <a key={i.id} href={`#${i.id}`} className={on === i.id ? "on" : ""}>{i.text}</a>)}
    </nav>
  );
}

export function CopyMarkdown({ href }: { href: string }) {
  return <CopyButton label="Copiar como Markdown" text={async () => (await fetch(`${href}.md`)).text()} />;
}

export function Feedback({ page }: { page: string }) {
  const [state, setState] = useState<"idle" | "yes" | "no" | "sent">("idle");
  const [comment, setComment] = useState("");
  async function send(helpful: boolean, text?: string) {
    try {
      await fetch("/api/help/feedback", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ page, helpful, comment: text || null }) });
    } catch { /* avaliação é opcional */ }
  }
  if (state === "sent" || state === "yes") return <p className="dx-fb-ok"><DIcon name="check" size={16} />Obrigado pelo retorno.</p>;
  if (state === "no") {
    return (
      <form className="dx-fb-more" onSubmit={(e) => { e.preventDefault(); send(false, comment.trim()); setState("sent"); }}>
        <label htmlFor="fb">O que faltou? (opcional, sem dados pessoais)</label>
        <textarea id="fb" rows={3} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} />
        <div className="dx-row"><button className="dx-btn dark sm">Enviar</button>
          <button type="button" className="dx-btn ghost sm" onClick={() => { send(false); setState("sent"); }}>Pular</button></div>
      </form>
    );
  }
  return (
    <div className="dx-row">
      <button type="button" className="dx-btn ghost sm" onClick={() => { send(true); setState("yes"); }}><DIcon name="thumb" size={15} />Sim</button>
      <button type="button" className="dx-btn ghost sm" onClick={() => setState("no")}>Não muito</button>
    </div>
  );
}

export function HomeAsk() {
  const [q, setQ] = useState("");
  return (
    <form role="search" className="dx-hero-f" onSubmit={(e) => {
      e.preventDefault();
      window.dispatchEvent(new CustomEvent("docs:search", { detail: { q, ask: true } }));
    }}>
      <DIcon name="search" size={20} />
      <label className="dx-sr" htmlFor="hero-q">Buscar ou perguntar</label>
      <input id="hero-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ex.: dá para gerar escala com folga em domingos alternados?" />
      <button className="dx-btn"><DIcon name="spark" size={16} />Perguntar</button>
    </form>
  );
}

export function Chip({ q, children }: { q: string; children: React.ReactNode }) {
  return <button type="button" className="dx-pop" onClick={() => window.dispatchEvent(new CustomEvent("docs:search", { detail: { q, ask: false } }))}>{children}</button>;
}

export function StatusCard() {
  const [st, setSt] = useState<{ status: string; database?: string; redis?: string } | null>(null);
  const [ai, setAi] = useState<boolean | null>(null);
  useEffect(() => {
    fetch("/api/health").then((r) => r.json()).then(setSt).catch(() => setSt({ status: "down" }));
    fetch("/api/help/status").then((r) => r.json()).then((d) => setAi(!!d.ai)).catch(() => setAi(false));
  }, []);
  const ok = st?.status === "ok";
  return (
    <div className={`dx-status ${st ? (ok ? "ok" : "bad") : ""}`}>
      <span className="dx-status-dot" />
      <div>
        <b>{!st ? "Verificando…" : ok ? "Tudo funcionando" : st.status === "down" ? "API fora do ar" : "Funcionando com falhas"}</b>
        <small>App, API, banco{st?.redis ? `, fila (${st.redis === "ok" ? "ok" : "falha"})` : ""}{ai === null ? "" : ` · IA ${ai ? "ligada" : "desligada"}`}</small>
      </div>
    </div>
  );
}

/** No celular o chat vira um botão flutuante. */
export function ChatFab({ page }: { page: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="dx-fab" onClick={() => setOpen(true)}><DIcon name="spark" size={16} />Pergunte à IA</button>
      {open && (
        <div className="dx-modal" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) setOpen(false); }}>
          <div className="dx-sheet" role="dialog" aria-modal="true" aria-label="Pergunte à IA">
            <button type="button" className="dx-ibtn dx-sheet-x" aria-label="Fechar" onClick={() => setOpen(false)}><DIcon name="x" /></button>
            <DocsChat page={page} compact />
          </div>
        </div>
      )}
    </>
  );
}
