"use client";

import { useEffect, useState } from "react";
import { api, ApiError, setSession, type Session } from "@/lib/api";
import { Alert, errMsg, Modal } from "./ui";

/* Peças da conta: segunda etapa do login, ativação do aplicativo autenticador, termos pendentes. */

export type LoginResult = Session & { mfa_required?: boolean; factor_id?: string };

/** Depois de senha ou código: se a conta tem 2 etapas, a tela pede o código; senão, entra. */
export function MfaStep({ session, onDone, onCancel }: { session: LoginResult; onDone: () => void; onCancel: () => void }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const s = await api<Session>("/auth/mfa/verify", {
        method: "POST", body: JSON.stringify({ factor_id: session.factor_id, code }),
        headers: { Authorization: `Bearer ${session.access_token}` },
      });
      setSession(s);
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível confirmar.");
      setCode("");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="box" onSubmit={submit}>
      <img className="logo" src="/assets/logo-blue.png" alt="Tavat" />
      <h1>Verificação em duas etapas</h1>
      <p className="sub">Abra o aplicativo autenticador no celular e digite o código de 6 dígitos da Tavat.</p>
      {error && <div className="alert err" role="alert">{error}</div>}
      <div className="field">
        <label htmlFor="otp">Código do aplicativo</label>
        <input id="otp" className="input code-input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} autoFocus
          value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required />
      </div>
      <button className="btn full" disabled={busy || code.length !== 6}>{busy ? "Confirmando…" : "Confirmar e entrar"}</button>
      <p className="alt">Perdeu o celular? Peça a um administrador para redefinir a sua verificação.{" "}
        <a href="#" onClick={(e) => { e.preventDefault(); setSession(null); onCancel(); }}>Voltar</a></p>
    </form>
  );
}

/** Guarda a sessão e decide se ainda falta a segunda etapa. Devolve true quando já pode entrar. */
export function startSession(s: LoginResult): boolean {
  if (s.mfa_required) {
    setSession(null);     // a sessão aal1 só serve para confirmar o código
    return false;
  }
  setSession(s);
  return true;
}

type MfaStatus = { enabled: boolean; aal: string; required: boolean; recommended: boolean;
  factors: { id: string; name: string | null; created_at: string }[] };

/** Ativar, conferir ou desligar o aplicativo autenticador. */
export function TwoFactorPanel({ onEnabled, compact }: { onEnabled?: () => void; compact?: boolean }) {
  const [st, setSt] = useState<MfaStatus | null>(null);
  const [enroll, setEnroll] = useState<{ factor_id: string; qr_code: string; secret: string } | null>(null);
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => api<MfaStatus>("/auth/mfa").then(setSt).catch((e) => setMsg({ kind: "err", text: errMsg(e) }));
  useEffect(() => { load(); }, []);

  async function start() {
    setMsg(null);
    setBusy(true);
    try { setEnroll(await api("/auth/mfa/enroll", { method: "POST" })); }
    catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
    finally { setBusy(false); }
  }
  async function confirm(e: React.FormEvent) {
    e.preventDefault();
    if (!enroll) return;
    setBusy(true);
    setMsg(null);
    try {
      setSession(await api<Session>("/auth/mfa/verify", { method: "POST",
        body: JSON.stringify({ factor_id: enroll.factor_id, code }) }));
      setEnroll(null);
      setCode("");
      setMsg({ kind: "ok", text: "Pronto. A partir de agora, o login pede o código do aplicativo." });
      await load();
      onEnabled?.();
    } catch (err) { setMsg({ kind: "err", text: errMsg(err) }); setCode(""); }
    finally { setBusy(false); }
  }
  async function disable(id: string) {
    if (!confirm_("Desligar a verificação em duas etapas? O login volta a pedir só a senha.")) return;
    try { await api(`/auth/mfa/${id}`, { method: "DELETE" }); setMsg({ kind: "ok", text: "Verificação desligada." }); load(); }
    catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }

  if (!st) return <p className="muted">{msg?.text ?? "Carregando…"}</p>;
  return (
    <div className="mfa">
      {!compact && (
        <p className="muted" style={{ marginBottom: 12 }}>
          Além da senha, o login pede um código que muda a cada 30 segundos no seu celular. Funciona com Google Authenticator,
          Microsoft Authenticator, 1Password e outros aplicativos autenticadores.
        </p>
      )}
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {st.enabled ? (
        <div className="row">
          <span className="tag ok">Ativa</span>
          <span className="muted small" style={{ flex: 1 }}>desde {new Date(st.factors[0].created_at).toLocaleDateString("pt-BR")}</span>
          {!st.required && st.aal === "aal2" && (
            <button className="btn ghost sm" onClick={() => disable(st.factors[0].id)}>Desligar</button>
          )}
          {st.required && <span className="muted small">Obrigatória para a equipe Tavat</span>}
        </div>
      ) : enroll ? (
        <form onSubmit={confirm} className="mfa-enroll">
          <ol className="steps">
            <li>No aplicativo autenticador, toque em <b>adicionar</b> e leia o QR code.</li>
            <li>Sem câmera? Digite a chave: <code className="secret">{enroll.secret}</code></li>
            <li>Digite abaixo o código de 6 dígitos que aparece para a Tavat.</li>
          </ol>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className="qr" src={enroll.qr_code} alt="QR code para o aplicativo autenticador" width={180} height={180} />
          <div className="row">
            <input className="input code-input" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
              aria-label="Código do aplicativo" placeholder="000000" value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} style={{ maxWidth: 160 }} />
            <button className="btn" disabled={busy || code.length !== 6}>Confirmar</button>
            <button type="button" className="btn ghost" onClick={() => setEnroll(null)}>Cancelar</button>
          </div>
        </form>
      ) : (
        <div className="row">
          <span className={`tag ${st.required ? "bad" : "warn"}`}>Desligada</span>
          <span className="muted small" style={{ flex: 1 }}>
            {st.required ? "Obrigatória para usar o backoffice." : st.recommended ? "Recomendada para quem administra a empresa." : "Opcional."}
          </span>
          <button className="btn" disabled={busy} onClick={start}>Ativar</button>
        </div>
      )}
    </div>
  );
}

// window.confirm com nome que não colide com a função confirm do formulário
const confirm_ = (t: string) => window.confirm(t);

/** Tela "Segurança" do usuário: senha e verificação em duas etapas. */
export function SecurityModal({ onClose }: { onClose: () => void }) {
  return (
    <Modal title="Segurança da conta" onClose={onClose}>
      <h3 style={{ marginBottom: 8 }}>Verificação em duas etapas</h3>
      <TwoFactorPanel />
      <h3 style={{ margin: "20px 0 8px" }}>Senha</h3>
      <p className="muted small">Para trocar a senha, saia e use <a href="/esqueci-senha">Esqueci a senha</a>. O código chega no seu WhatsApp ou e-mail.</p>
    </Modal>
  );
}

export type PendingLegal = { id: string; kind: "terms" | "privacy"; version: string; title: string; summary: string | null };

/** Termos novos que a pessoa ainda não aceitou. Bloqueia o uso até aceitar. */
export function PendingTerms({ items, onDone, onLogout }: { items: PendingLegal[]; onDone: () => void; onLogout: () => void }) {
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function accept() {
    setBusy(true);
    try {
      await api("/me/legal/accept", { method: "POST", body: JSON.stringify({ document_ids: items.map((i) => i.id) }) });
      onDone();
    } catch (e) { setError(errMsg(e)); }
    finally { setBusy(false); }
  }
  return (
    <div className="modal" role="dialog" aria-modal="true" aria-label="Termos atualizados">
      <div className="card" style={{ maxWidth: 520 }}>
        <h2>Atualizamos nossos termos</h2>
        <p className="muted" style={{ margin: "6px 0 12px" }}>Para continuar usando a Tavat, leia e aceite as versões novas.</p>
        <ul className="legal-list">
          {items.map((i) => (
            <li key={i.id}>
              <a href={i.kind === "terms" ? "/termos" : "/privacidade"} target="_blank" rel="noreferrer"><b>{i.title}</b></a>
              <span className="muted small"> · versão {i.version}</span>
              {i.summary && <p className="small">{i.summary}</p>}
            </li>
          ))}
        </ul>
        <label className="check"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} /> Li e aceito</label>
        <Alert>{error}</Alert>
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
          <button className="btn ghost" onClick={onLogout}>Sair</button>
          <button className="btn" disabled={!ok || busy} onClick={accept}>Continuar</button>
        </div>
      </div>
    </div>
  );
}

/** Texto simples em markdown (títulos, listas, parágrafos, negrito) sem HTML vindo do servidor. */
export function SimpleMarkdown({ text }: { text: string }) {
  const inline = (s: string) => s.split(/(\*\*[^*]+\*\*)/g).map((p, i) =>
    p.startsWith("**") && p.endsWith("**") ? <b key={i}>{p.slice(2, -2)}</b> : p);
  const blocks = text.replace(/\r/g, "").split(/\n{2,}/);
  return (
    <>
      {blocks.map((b, i) => {
        const h = b.match(/^(#{1,3})\s+(.*)$/);
        if (h) { const T = (`h${Math.min(3, h[1].length + 1)}`) as "h2" | "h3"; return <T key={i}>{inline(h[2])}</T>; }
        const lines = b.split("\n");
        if (lines.every((l) => /^\s*([-*]|\d+\.)\s+/.test(l)))
          return <ul key={i}>{lines.map((l, j) => <li key={j}>{inline(l.replace(/^\s*([-*]|\d+\.)\s+/, ""))}</li>)}</ul>;
        return <p key={i}>{inline(b.replace(/\n/g, " "))}</p>;
      })}
    </>
  );
}

/** Página pública /termos ou /privacidade com a versão vigente. */
export function LegalPage({ kind }: { kind: "terms" | "privacy" }) {
  const [doc, setDoc] = useState<{ title: string; version: string; published_at: string; body_md: string } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<typeof doc>(`/legal/${kind}`).then(setDoc).catch((e) => setError(errMsg(e))); }, [kind]);
  return (
    <main className="wrap legal">
      <a href="/"><img src="/assets/logo-blue.png" alt="Tavat" style={{ height: 28 }} /></a>
      {error && <Alert>{error}</Alert>}
      {!doc ? !error && <p className="muted">Carregando…</p> : (
        <article>
          <h1>{doc.title}</h1>
          <p className="muted small">Versão {doc.version} · publicada em {new Date(doc.published_at).toLocaleDateString("pt-BR")}</p>
          <SimpleMarkdown text={doc.body_md} />
          <p className="muted small" style={{ marginTop: 24 }}>
            <a href={kind === "terms" ? "/privacidade" : "/termos"}>{kind === "terms" ? "Política de privacidade" : "Termos de uso"}</a>
          </p>
        </article>
      )}
    </main>
  );
}
