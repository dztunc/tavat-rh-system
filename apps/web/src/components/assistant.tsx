"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError, askStream } from "@/lib/api";
import { errMsg } from "./ui";

type Msg = { role: "user" | "assistant"; text: string };
type Action = { type: string; version_id: string; month: string; version_no: number };
type Conversation = { id: string; title: string; updated_at: string };

const SUGGESTIONS = [
  "Monte uma sugestão de escala do próximo mês para a minha equipe",
  "Quais dias do próximo mês vão ficar sem gente suficiente?",
  "Como foi o ponto da equipe nesta semana?",
  "Por que não consigo publicar trabalhos no marketplace?",
];

/** Assistente da empresa (Claude): escalas, ponto, marketplace, faturas, conta e documentação, com as permissões de
 * quem pergunta. Só lê e cria rascunhos de escala; o resto se faz nas telas. A resposta chega em streaming e a
 * conversa fica guardada por 90 dias (só a própria pessoa vê). */
export function Assistant({ tenantId, onOpenVersion }: { tenantId: string; onOpenVersion: (id: string) => void }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [history, setHistory] = useState<Conversation[]>([]);
  const [actions, setActions] = useState<Action[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [off, setOff] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), [msgs, busy]);

  const loadHistory = () =>
    api<Conversation[]>(`/ai/conversations?use=assistant&tenant_id=${tenantId}`).then(setHistory).catch(() => {});
  useEffect(() => { loadHistory(); }, [tenantId]); // eslint-disable-line react-hooks/exhaustive-deps

  function setLast(t: string) {
    setMsgs((m) => [...m.slice(0, -1), { role: "assistant", text: t }]);
  }

  async function send(t: string) {
    const q = t.trim();
    if (!q || busy) return;
    const before = msgs;
    setMsgs([...before, { role: "user", text: q }, { role: "assistant", text: "" }]);
    setText(""); setBusy(true); setError(""); setStatus("Pensando…");
    let streamed = "";
    try {
      const r = await askStream<Action>(`/tenants/${tenantId}/assistant`, { message: q, conversation_id: conversationId, page: window.location.pathname.slice(0, 200) }, {
        onText: (c) => { streamed += c; setStatus(""); setLast(streamed); },
        // O texto antes de uma ferramenta é só preâmbulo: some, e a tela mostra o que está sendo consultado.
        onTool: (label) => { streamed = ""; setLast(""); setStatus(label); },
      });
      setLast(r.reply || "Pronto.");
      if (r.conversation_id && r.conversation_id !== conversationId) { setConversationId(r.conversation_id); loadHistory(); }
      if (r.actions.length) setActions((a) => [...r.actions, ...a]);
    } catch (e) {
      if (e instanceof ApiError && e.status === 503) setOff(true);
      setError(errMsg(e));
      setMsgs(before);
      setText(q);
    } finally { setBusy(false); setStatus(""); }
  }

  function newConversation() {
    setMsgs([]); setConversationId(null); setActions([]); setError("");
  }

  async function remove() {
    if (!conversationId || !confirm("Apagar esta conversa? Ela não poderá ser recuperada.")) return;
    try {
      await api(`/ai/conversations/${conversationId}`, { method: "DELETE" });
      newConversation(); loadHistory();
    } catch (e) { setError(errMsg(e)); }
  }

  async function open(id: string) {
    if (!id) return newConversation();
    try {
      const c = await api<{ id: string; messages: Msg[] }>(`/ai/conversations/${id}`);
      setMsgs(c.messages); setConversationId(c.id); setActions([]); setError("");
    } catch (e) { setError(errMsg(e)); }
  }

  return (
    <div className="assist card">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <p className="muted small" style={{ margin: 0 }}>
          O assistente consulta escalas, ponto, marketplace, faturas e a documentação, com as suas permissões. Ele só
          cria <b>rascunhos</b> de escala: revise e publique na aba Escalas.
        </p>
        <div className="row" style={{ gap: 8 }}>
          {history.length > 0 && (
            <select className="input" value={conversationId ?? ""} onChange={(e) => open(e.target.value)}
              disabled={busy} aria-label="Conversas anteriores">
              <option value="">Conversas anteriores</option>
              {history.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </select>
          )}
          {conversationId && <button className="btn ghost danger" onClick={remove} disabled={busy}>Apagar conversa</button>}
          {msgs.length > 0 && <button className="btn ghost" onClick={newConversation} disabled={busy}>Nova conversa</button>}
        </div>
      </div>
      <div className="chat" aria-live="polite">
        {!msgs.length && (
          <div className="sugs">
            {SUGGESTIONS.map((s) => <button key={s} className="chip" onClick={() => send(s)} disabled={busy || off}>{s}</button>)}
          </div>
        )}
        {msgs.map((m, i) => m.text && <div key={i} className={`msg ${m.role === "user" ? "me" : "bot"}`}>{m.text}</div>)}
        {busy && status && <div className="msg bot typing">{status}</div>}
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
          placeholder={off ? "Assistente desligado (sem chave do Claude)" : "Pergunte sobre escalas, ponto, marketplace ou faturas…"}
          disabled={busy || off} aria-label="Mensagem para o assistente" />
        <button className="btn" disabled={busy || off || !text.trim()}>Enviar</button>
      </form>
      <p className="muted small" style={{ marginTop: 6 }}>
        As conversas ficam guardadas por 90 dias e só você as vê. <a href="/docs/ia/dados">Como a IA trata os dados</a>
      </p>
    </div>
  );
}
