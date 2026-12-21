"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { getSession } from "@/lib/api";
import { AiText, appOrigin, askDocs, loginHref, registerRequest, RequestBox, sourcesOf, useAiState, type Msg } from "./ai";
import { DIcon } from "./icons";

type Entry = { href: string; title: string; description: string; section: string; headings: { id: string; text: string }[]; text: string };
type Endpoint = { method: string; path: string; summary: string; tag: string };

const LINKS = [
  { href: "/docs/comecar", label: "Guias", match: ["/docs/comecar", "/docs/rh", "/docs/colaboradores"] },
  { href: "/docs/marketplace", label: "Marketplace", match: ["/docs/marketplace", "/docs/profissionais"] },
  { href: "/docs/api", label: "API", match: ["/docs/api"] },
  { href: "/docs/ia", label: "IA na Tavat", match: ["/docs/ia"] },
  { href: "/docs/novidades", label: "Novidades", match: ["/docs/novidades"] },
];

const norm = (s: string) => s.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

export function DocsHeader() {
  const path = usePathname();
  const [open, setOpen] = useState<{ q: string; ask: boolean } | null>(null);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [logged, setLogged] = useState(false);
  const [cta, setCta] = useState("/login");

  useEffect(() => {
    const has = !!getSession();
    setLogged(has);
    setCta(has ? `${appOrigin()}/` : loginHref());
    setTheme((document.documentElement.dataset.docsTheme as "dark") ?? "light");
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen({ q: "", ask: false }); }
      else if (e.key === "/" && !/input|textarea|select/i.test((e.target as HTMLElement).tagName)) { e.preventDefault(); setOpen({ q: "", ask: false }); }
    };
    const ev = (e: Event) => setOpen((e as CustomEvent<{ q: string; ask: boolean }>).detail);
    window.addEventListener("keydown", key);
    window.addEventListener("docs:search", ev);
    return () => { window.removeEventListener("keydown", key); window.removeEventListener("docs:search", ev); };
  }, []);

  function toggleTheme() {
    const t = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.docsTheme = t;
    localStorage.setItem("tavat.docs.theme", t);
    setTheme(t);
  }

  return (
    <header className="dx-top">
      <button type="button" className="dx-ibtn dx-menu" aria-label="Abrir menu da documentação"
        onClick={() => window.dispatchEvent(new Event("docs:nav"))}><DIcon name="menu" /></button>
      <Link href="/docs" className="dx-brand"><span>TAVAT</span><em>Docs</em></Link>
      <nav aria-label="Seções" className="dx-top-nav">
        {LINKS.map((l) => {
          const on = l.match.some((m) => path?.startsWith(m));
          return <Link key={l.href} href={l.href} className={on ? "on" : ""} aria-current={on ? "page" : undefined}>{l.label}</Link>;
        })}
      </nav>
      <span className="dx-sp" />
      <button type="button" className="dx-search-btn" onClick={() => setOpen({ q: "", ask: false })}>
        <DIcon name="search" size={16} /><span>Buscar na documentação</span><kbd>Ctrl K</kbd>
      </button>
      <a href="/api/reference" className="dx-top-api"><DIcon name="code" size={16} /><span>Referência da API</span></a>
      <button type="button" className="dx-ibtn" onClick={toggleTheme} aria-label={theme === "dark" ? "Usar tema claro" : "Usar tema escuro"}>
        <DIcon name={theme === "dark" ? "sun" : "moon"} size={17} />
      </button>
      <a href={cta} className="dx-btn dark sm dx-top-cta">{logged ? "Abrir o app" : "Entrar"}</a>
      {open && <SearchModal initial={open} onClose={() => setOpen(null)} />}
    </header>
  );
}

// ---------------------------------------------------------------- busca
let indexCache: Entry[] | null = null;
let apiCache: Endpoint[] | null = null;

function score(e: Entry, terms: string[]) {
  let s = 0;
  const t = norm(e.title), d = norm(e.description), h = norm(e.headings.map((x) => x.text).join(" ")), b = norm(e.text);
  for (const w of terms) {
    if (t.includes(w)) s += 10;
    if (h.includes(w)) s += 5;
    if (d.includes(w)) s += 4;
    if (b.includes(w)) s += 1 + Math.min(3, b.split(w).length - 2);
    else if (!t.includes(w) && !d.includes(w) && !h.includes(w)) s -= 4;
  }
  return s;
}

function SearchModal({ initial, onClose }: { initial: { q: string; ask: boolean }; onClose: () => void }) {
  const router = useRouter();
  const st = useAiState();
  const [q, setQ] = useState(initial.q);
  const [idx, setIdx] = useState<Entry[]>(indexCache ?? []);
  const [eps, setEps] = useState<Endpoint[]>(apiCache ?? []);
  const [sel, setSel] = useState(0);
  const [answer, setAnswer] = useState<{ q: string; msg?: Msg; err?: string; busy: boolean } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const asked = useRef(false);

  useEffect(() => {
    input.current?.focus();
    if (!indexCache) fetch("/docs/search-index.json").then((r) => r.json()).then((d) => { indexCache = d; setIdx(d); }).catch(() => {});
    if (!apiCache) fetch("/api/openapi.json").then((r) => r.json()).then((spec) => {
      const list: Endpoint[] = [];
      for (const [p, ops] of Object.entries<Record<string, { summary?: string; tags?: string[] }>>(spec.paths ?? {}))
        for (const [m, op] of Object.entries(ops)) if (!op.tags?.includes("admin")) list.push({ method: m.toUpperCase(), path: p, summary: op.summary ?? "", tag: op.tags?.[0] ?? "" });
      apiCache = list; setEps(list);
    }).catch(() => {});
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = prev; };
  }, []);

  const terms = useMemo(() => norm(q).split(/\s+/).filter((w) => w.length > 1), [q]);
  const pages = useMemo(() => !terms.length ? idx.slice(0, 6)
    : idx.map((e) => ({ e, s: score(e, terms) })).filter((x) => x.s > 0).sort((a, b) => b.s - a.s).slice(0, 7).map((x) => x.e), [idx, terms]);
  const apis = useMemo(() => !terms.length ? []
    : eps.filter((e) => terms.every((w) => norm(`${e.method} ${e.path} ${e.summary} ${e.tag}`).includes(w))).slice(0, 4), [eps, terms]);
  const items = [...pages.map((p) => ({ href: p.href, ext: false })), ...apis.map((a) => ({ href: `/api/reference#tag/${a.tag}/${a.method}${a.path}`, ext: true }))];

  async function ask(text: string) {
    const t = text.trim();
    if (!t) return;
    setAnswer({ q: t, busy: true });
    try {
      const r = await askDocs(t, null, location.pathname,
        (soFar) => setAnswer({ q: t, msg: { role: "assistant", text: soFar }, busy: true }));
      setAnswer({ q: t, msg: r.msg, busy: false });
    }
    catch (e) { setAnswer({ q: t, err: (e as Error).message || "A IA não respondeu.", busy: false }); }
  }

  useEffect(() => {
    if (initial.ask && initial.q && st.ready && st.ai && st.logged && !asked.current) { asked.current = true; ask(initial.q); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [st.ready]);

  function go(i: number) {
    const it = items[i];
    if (!it) return;
    onClose();
    if (it.ext) window.open(it.href, "_blank", "noreferrer");
    else router.push(it.href);
  }

  const canAsk = st.ai && st.logged;
  return (
    <div className="dx-modal" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <section role="dialog" aria-modal="true" aria-label="Buscar na documentação" className="dx-search"
        onKeyDown={(e) => {
          if (e.key === "Escape") onClose();
          else if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, items.length - 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
          else if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && canAsk) { e.preventDefault(); ask(q); }
          else if (e.key === "Enter" && (e.target as HTMLElement).tagName === "INPUT") { e.preventDefault(); go(sel); }
        }}>
        <div className="dx-search-in">
          <DIcon name="search" size={20} />
          <input ref={input} aria-label="Buscar ou perguntar" placeholder="Busque ou pergunte, ex.: como importar colaboradores"
            value={q} onChange={(e) => { setQ(e.target.value); setSel(0); }} />
          <kbd>Esc</kbd>
        </div>

        {q.trim().length > 2 && canAsk && !answer && (
          <button type="button" className="dx-ask-row" onClick={() => ask(q)}>
            <DIcon name="spark" size={16} /><span>Perguntar à IA: <b>{q}</b></span><kbd>Ctrl Enter</kbd>
          </button>
        )}
        {answer && (
          <div className="dx-ai-card">
            <div className="dx-ai-card-h"><DIcon name="spark" size={16} />Resposta da IA</div>
            {answer.busy && <span className="dx-typing" aria-label="A IA está respondendo"><i /><i /><i /></span>}
            {answer.err && <div className="dx-ai-err" role="alert">{answer.err}</div>}
            {answer.msg && <>
              <AiText text={answer.msg.text} />
              {answer.msg.request && <RequestBox m={answer.msg} onRegister={async () => {
                await registerRequest(answer.msg!, answer.q, location.pathname);
                setAnswer((a) => a && a.msg ? { ...a, msg: { ...a.msg, registered: true } } : a);
              }} />}
              <div className="dx-srcs"><span>Fontes:</span>
                {sourcesOf(answer.msg.text).map((s) => <Link key={s.href} href={s.href} onClick={onClose}>{s.label}</Link>)}
                <span className="dx-sp" />
                <button type="button" className="dx-link-btn" onClick={() => setAnswer(null)}>Nova pergunta</button>
              </div>
            </>}
          </div>
        )}

        <div className="dx-results">
          {pages.length > 0 && <div className="dx-res-g">{terms.length ? "GUIAS" : "COMECE POR AQUI"}</div>}
          {pages.map((p, i) => (
            <Link key={p.href} href={p.href} className={`dx-res${sel === i ? " on" : ""}`} onClick={onClose} onMouseEnter={() => setSel(i)}>
              <span className="dx-res-ic"><DIcon name="book" size={16} /></span>
              <span className="dx-res-b"><b>{p.title}</b><small>{p.section} · {p.description}</small></span>
              {sel === i && <DIcon name="chev" size={16} />}
            </Link>
          ))}
          {apis.length > 0 && <div className="dx-res-g">API</div>}
          {apis.map((a, j) => {
            const i = pages.length + j;
            return (
              <a key={a.method + a.path} href={`/api/reference#tag/${a.tag}/${a.method}${a.path}`} target="_blank" rel="noreferrer"
                className={`dx-res${sel === i ? " on" : ""}`} onClick={onClose} onMouseEnter={() => setSel(i)}>
                <span className={`dx-method ${a.method.toLowerCase().replace("delete", "del")}`}>{a.method}</span>
                <span className="dx-res-b"><code>/api{a.path}</code><small>{a.summary}</small></span>
              </a>
            );
          })}
          {terms.length > 0 && !pages.length && !apis.length && (
            <p className="dx-res-none">Nada encontrado para “{q}”.{canAsk ? " Pergunte à IA acima." : ""}</p>
          )}
        </div>
        <div className="dx-search-f">
          <span><kbd>↑</kbd> <kbd>↓</kbd> navegar</span><span><kbd>Enter</kbd> abrir</span>
          <span className="dx-sp" />
          {st.ready && (!st.ai ? <span>IA desligada neste ambiente: só a busca.</span>
            : !st.logged ? <span>Sem login: só a busca. <a href={loginHref()}>Entre</a> para ver a resposta da IA.</span>
              : <span>A IA responde com base nesta documentação.</span>)}
        </div>
      </section>
    </div>
  );
}
