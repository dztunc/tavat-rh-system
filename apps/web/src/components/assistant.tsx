"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { errMsg } from "./ui";

type Msg = { role: "user" | "assistant"; text: string };
type Action = { type: string; version_id: string; month: string; version_no: number };

const SUGGESTIONS = [
  "Monte uma sugestão de escala do próximo mês para a minha equipe",
  "Quais dias do próximo mês vão ficar sem gente suficiente?",
  "Quem está de férias no próximo mês e como isso afeta a escala?",
];

/** Assistente de escalas (Claude + motor). Cria só rascunhos; publicar é na tela de Escalas. */
export function Assistant({ tenantId, onOpenVersion }: { tenantId: string; onOpenVersion: (id: string) => void }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [actions, setActions] = useState<Action[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [off, setOff] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), [msgs, busy]);

  async function send(t: string) {
    const q = t.trim();
    if (!q || busy) return;
    const next = [...msgs, { role: "user" as const, text: q }];
    setMsgs(next); setText(""); setBusy(true); setError("");
    try {
      const r = await api<{ reply: string; actions: Action[] }>(`/tenants/${tenantId}/assistant`,
        { method: "POST", body: JSON.stringify({ messages: next.slice(-20) }) });
      setMsgs([...next, { role: "assistant", text: r.reply || "Pronto." }]);
      if (r.actions.length) setActions((a) => [...r.actions, ...a]);
    } catch (e) {
      if (e instanceof ApiError && e.status === 503) setOff(true);
      setError(errMsg(e));
      setMsgs(msgs);
      setText(q);
    } finally { setBusy(false); }
  }

  return (
    <div className="assist card">
      <p className="muted small">
        O assistente usa o motor de escalas e só cria <b>rascunhos</b>. Revise e publique na aba Escalas.
      </p>
      <div className="chat" aria-live="polite">
        {!msgs.length && (
          <div className="sugs">
            {SUGGESTIONS.map((s) => <button key={s} className="chip" onClick={() => send(s)} disabled={busy || off}>{s}</button>)}
          </div>
        )}
        {msgs.map((m, i) => <div key={i} className={`msg ${m.role === "user" ? "me" : "bot"}`}>{m.text}</div>)}
        {busy && <div className="msg bot typing">Pensando e consultando a escala…</div>}
        <div ref={end} />
      </div>
      {actions.length > 0 && (
        <div className="chips" style={{ margin: "8px 0" }}>
          {actions.map((a) => (
            <button key={a.version_id} className="chip on" onClick={() => onOpenVersion(a.version_id)}>
              Abrir rascunho v{a.version_no} ({a.month})
            </button>
          ))}
        </div>
      )}
      {error && <div className="alert err">{error}</div>}
      <form className="row" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <input className="input" style={{ flex: 1 }} value={text} onChange={(e) => setText(e.target.value)}
          placeholder={off ? "Assistente desligado (sem chave do Claude)" : "Pergunte sobre a escala da sua equipe…"}
          disabled={busy || off} aria-label="Mensagem para o assistente" />
        <button className="btn" disabled={busy || off || !text.trim()}>Enviar</button>
      </form>
    </div>
  );
}
