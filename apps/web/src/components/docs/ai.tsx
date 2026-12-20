"use client";

// IA da documentação: estado de login, chamada ao agente, texto da resposta e o chat da lateral.
import Link from "next/link";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, getSession } from "@/lib/api";
import { highlight } from "./code";
import { DIcon } from "./icons";

export type Msg = { role: "user" | "assistant"; text: string; request?: { title: string; description: string }; registered?: boolean };

/** Endereço do app (a sessão mora lá). docs.x -> app.x; localhost -> app.localhost. */
export function appOrigin(): string {
  const { protocol, host } = window.location;
  if (host.startsWith("app.")) return `${protocol}//${host}`;
  return `${protocol}//app.${host.replace(/^docs\./, "")}`;
}

export function loginHref(): string {
  if (typeof window === "undefined") return "/login";
  const here = window.location.pathname.startsWith("/docs") ? window.location.pathname : `/docs${window.location.pathname}`;
  return `${appOrigin()}/login?next=${encodeURIComponent(here)}`;
}

/** ai: chave do Claude configurada na API; logged: há sessão neste endereço. */
export function useAiState() {
  const [st, setSt] = useState<{ ai: boolean; logged: boolean; ready: boolean }>({ ai: false, logged: false, ready: false });
  useEffect(() => {
    const logged = !!getSession();
    fetch("/api/help/status").then((r) => (r.ok ? r.json() : { ai: false }))
      .catch(() => ({ ai: false }))
      .then((d) => setSt({ ai: !!d.ai, logged, ready: true }));
  }, []);
  return st;
}

export async function askDocs(messages: Msg[], page?: string): Promise<Msg> {
  const r = await api<{ reply: string; actions: { type: string; title: string; description: string }[] }>("/help/assistant", {
    method: "POST",
    body: JSON.stringify({ messages: messages.slice(-12).map((m) => ({ role: m.role, text: m.text })), page }),
  });
  const req = r.actions.find((a) => a.type === "request");
  return { role: "assistant", text: r.reply, request: req ? { title: req.title, description: req.description } : undefined };
}

export async function registerRequest(m: Msg, question: string, page?: string) {
  await api("/help/requests", {
    method: "POST",
    body: JSON.stringify({ title: m.request!.title, description: m.request!.description, question: question.slice(0, 2000), page }),
  });
}

/** Links da documentação citados numa resposta (viram as "fontes"). */
export function sourcesOf(text: string) {
  const seen = new Map<string, string>();
  for (const m of text.matchAll(/\[([^\]]+)\]\((\/docs[^)\s#]*)(?:#[^)]*)?\)/g)) if (!seen.has(m[2])) seen.set(m[2], m[1]);
  return [...seen].map(([href, label]) => ({ href, label }));
}

// ---------------------------------------------------------------- texto da resposta (markdown simples)
function inl(t: string, k: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\([^)\s]+\))/g;
  let last = 0, n = 0;
  for (const m of t.matchAll(re)) {
    const i = m.index ?? 0;
    if (i > last) out.push(t.slice(last, i));
    const kk = `${k}${n++}`;
    if (m[1]) out.push(<code key={kk}>{m[1].slice(1, -1)}</code>);
    else if (m[2]) out.push(<strong key={kk}>{m[2].slice(2, -2)}</strong>);
    else {
      const [, label, href] = m[3].match(/^\[([^\]]+)\]\(([^)\s]+)\)$/)!;
      out.push(href.startsWith("/docs") ? <Link key={kk} href={href}>{label}</Link>
        : <a key={kk} href={href} target="_blank" rel="noreferrer">{label}</a>);
    }
    last = i + m[0].length;
  }
  out.push(t.slice(last));
  return out;
}

export function AiText({ text }: { text: string }) {
  const parts: ReactNode[] = [];
  const blocks = text.split(/```/);
  blocks.forEach((b, i) => {
    if (i % 2) {
      const [first, ...rest] = b.split("\n");
      parts.push(<pre key={i} className="dx-ai-pre"><code>{highlight(rest.join("\n").trim(), first.trim()).map((x, j) => <Fragment key={j}>{x}</Fragment>)}</code></pre>);
      return;
    }
    b.split(/\n{2,}/).forEach((para, j) => {
      const lines = para.split("\n").filter((l) => l.trim());
      if (!lines.length) return;
      if (lines.every((l) => /^\s*([-*]|\d+[.)])\s+/.test(l))) {
        parts.push(<ul key={`${i}-${j}`}>{lines.map((l, x) => <li key={x}>{inl(l.replace(/^\s*([-*]|\d+[.)])\s+/, ""), `${i}${j}${x}`)}</li>)}</ul>);
      } else parts.push(<p key={`${i}-${j}`}>{inl(lines.join(" "), `${i}${j}`)}</p>);
    });
  });
  return <div className="dx-ai-text">{parts}</div>;
}

export function RequestBox({ m, onRegister }: { m: Msg; onRegister: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  return (
    <div className="dx-ai-req">
      <b>Ainda não é possível hoje.</b>
      <span>{m.request!.title}</span>
      {m.registered
        ? <span className="dx-ai-ok"><DIcon name="check" size={14} />Pedido registrado. A equipe Tavat recebeu.</span>
        : <button type="button" className="dx-btn dark sm" disabled={busy} onClick={async () => {
          setBusy(true); setErr("");
          try { await onRegister(); } catch (e) { setErr(e instanceof ApiError ? e.message : "Não foi possível registrar."); }
          finally { setBusy(false); }
        }}>{busy ? "Registrando…" : "Registrar como sugestão"}</button>}
      {err && <span className="dx-ai-err">{err}</span>}
    </div>
  );
}

// ---------------------------------------------------------------- chat da lateral
const STORE = "tavat.docs.chat";

export function DocsChat({ page, compact }: { page: string; compact?: boolean }) {
  const st = useAiState();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const ref = useRef<{ msgs: Msg[]; busy: boolean }>({ msgs: [], busy: false });
  ref.current.msgs = msgs;

  useEffect(() => {
    try { setMsgs(JSON.parse(sessionStorage.getItem(STORE) ?? "[]")); } catch { /* vazio */ }
    const onAsk = (e: Event) => send((e as CustomEvent<string>).detail);
    window.addEventListener("docs:ask", onAsk);
    return () => window.removeEventListener("docs:ask", onAsk);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    sessionStorage.setItem(STORE, JSON.stringify(msgs.slice(-20)));
    end.current?.scrollIntoView({ block: "nearest" });
  }, [msgs]);

  async function send(text: string) {
    const t = text.trim();
    if (!t || ref.current.busy) return;
    setErr(""); setQ(""); setBusy(true);
    ref.current.busy = true;
    const next: Msg[] = [...ref.current.msgs, { role: "user", text: t }];
    setMsgs(next);
    try {
      const reply = await askDocs(next, page);
      setMsgs((cur) => [...cur, reply]);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "A IA não respondeu. Tente de novo.");
    } finally {
      setBusy(false);
      ref.current.busy = false;
    }
  }

  const head = (
    <div className="dx-chat-h">
      <span className="dx-chat-ic"><DIcon name="spark" size={15} /></span>
      <div><b>Pergunte à IA</b><small>Responde com base na documentação</small></div>
      {msgs.length > 0 && <button type="button" className="dx-link-btn" onClick={() => setMsgs([])}>Limpar</button>}
    </div>
  );

  if (st.ready && !st.ai) {
    return (
      <section className={`dx-chat${compact ? " compact" : ""}`} aria-label="Pergunte à IA">
        {head}
        <div className="dx-chat-empty"><p>A IA da documentação está desligada neste ambiente. Use a busca: <kbd>Ctrl K</kbd></p></div>
      </section>
    );
  }
  if (st.ready && !st.logged) {
    return (
      <section className={`dx-chat${compact ? " compact" : ""}`} aria-label="Pergunte à IA">
        {head}
        <div className="dx-chat-empty">
          <p><DIcon name="lock" size={14} /> Entre com seu CPF para perguntar à IA. A leitura e a busca são abertas.</p>
          <a className="dx-btn dark sm" href={loginHref()}>Entrar para perguntar</a>
        </div>
      </section>
    );
  }

  const lastQuestion = (i: number) => [...msgs.slice(0, i)].reverse().find((m) => m.role === "user")?.text ?? "";
  return (
    <section className={`dx-chat${compact ? " compact" : ""}`} aria-label="Pergunte à IA">
      {head}
      <div className="dx-chat-body" aria-live="polite">
        {msgs.length === 0 && (
          <div className="dx-chat-hint">
            <p>Pergunte sobre esta página ou sobre o que a Tavat faz. Se algo ainda não existir, a IA diz e você pode registrar o pedido.</p>
            {["O que preciso antes de gerar a escala?", "Dá para o colaborador trocar folga pelo app?", "Como autenticar na API?"].map((s) => (
              <button key={s} type="button" className="dx-chip" onClick={() => send(s)}>{s}</button>
            ))}
          </div>
        )}
        {msgs.map((m, i) => m.role === "user"
          ? <div key={i} className="dx-msg me">{m.text}</div>
          : (
            <div key={i} className="dx-msg ai">
              <AiText text={m.text} />
              {m.request && <RequestBox m={m} onRegister={async () => {
                await registerRequest(m, lastQuestion(i), page);
                setMsgs((cur) => cur.map((x, j) => (j === i ? { ...x, registered: true } : x)));
              }} />}
              {sourcesOf(m.text).length > 0 && (
                <div className="dx-srcs">{sourcesOf(m.text).map((s) => <Link key={s.href} href={s.href}>{s.label}</Link>)}</div>
              )}
            </div>
          ))}
        {busy && <div className="dx-msg ai"><span className="dx-typing" aria-label="A IA está respondendo"><i /><i /><i /></span></div>}
        {err && <div className="dx-ai-err" role="alert">{err}</div>}
        <div ref={end} />
      </div>
      <form className="dx-chat-f" onSubmit={(e) => { e.preventDefault(); send(q); }}>
        <label className="dx-sr" htmlFor="dx-chat-q">Pergunta</label>
        <input id="dx-chat-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Pergunte sobre esta página…" maxLength={2000} disabled={!st.ready} />
        <button type="submit" aria-label="Enviar pergunta" disabled={busy || !q.trim()}><DIcon name="send" size={16} /></button>
      </form>
    </section>
  );
}
