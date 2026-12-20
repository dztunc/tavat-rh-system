"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { Alert, errMsg, Modal } from "./ui";

/* Sino de avisos (todas as telas), ativação do push neste aparelho e preferências.
   Push = Web Push com o service worker /sw.js. No iPhone só funciona com a Tavat adicionada à tela de início. */

type Item = { id: string; kind: string; title: string; body: string; path: string | null; read_at: string | null; created_at: string };
type Prefs = { push: boolean; email: boolean; whatsapp: boolean; quiet_start: string | null; quiet_end: string | null; devices: number };

function ago(iso: string) {
  const m = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
  if (m < 1) return "agora";
  if (m < 60) return `${m} min`;
  if (m < 24 * 60) return `${Math.round(m / 60)} h`;
  return new Date(iso).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
}

function b64ToBytes(s: string) {
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  const raw = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

const supported = () => typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const isIos = () => typeof navigator !== "undefined" && /iphone|ipad|ipod/i.test(navigator.userAgent);
const standalone = () => typeof window !== "undefined" &&
  (window.matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true);

/** Liga o push neste aparelho. Devolve uma mensagem de erro, ou "" quando deu certo. */
export async function enablePush(): Promise<string> {
  if (!supported()) return isIos() && !standalone()
    ? "No iPhone, adicione a Tavat à tela de início (Compartilhar › Adicionar à Tela de Início) e ative por lá."
    : "Este navegador não recebe notificações.";
  const cfg = await api<{ enabled: boolean; public_key: string | null }>("/push/config");
  if (!cfg.enabled || !cfg.public_key) return "As notificações no celular ainda não foram configuradas neste ambiente.";
  const perm = await Notification.requestPermission();
  if (perm !== "granted") return "Você bloqueou as notificações. Libere nas configurações do navegador para este site.";
  const reg = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(cfg.public_key) });
  await api("/me/push/subscriptions", { method: "POST", body: JSON.stringify(sub.toJSON()) });
  return "";
}

/** Se o push já estava ligado neste aparelho, reconfirma a inscrição para a pessoa logada (troca de login). */
async function refreshPush() {
  if (!supported() || Notification.permission !== "granted") return;
  const reg = await navigator.serviceWorker.getRegistration("/sw.js");
  const sub = await reg?.pushManager.getSubscription();
  if (sub) await api("/me/push/subscriptions", { method: "POST", body: JSON.stringify(sub.toJSON()) }).catch(() => {});
}

export function NotificationBell({ onNavigate, dark = false }: { onNavigate?: (path: string) => void; dark?: boolean }) {
  const [items, setItems] = useState<Item[]>([]);
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const [prefs, setPrefs] = useState(false);
  const [pushState, setPushState] = useState<"on" | "off" | "na">("na");
  const [pushMsg, setPushMsg] = useState("");
  const box = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const r = await api<{ items: Item[]; unread: number }>("/me/notifications?limit=20");
      setItems(r.items); setUnread(r.unread);
    } catch { /* sem conexão: tenta na próxima */ }
  }, []);

  useEffect(() => {
    load();
    const t = window.setInterval(load, 60000);
    const onFocus = () => load();
    window.addEventListener("focus", onFocus);
    // veio de um toque na notificação: marca como lida
    const aviso = new URLSearchParams(window.location.search).get("aviso");
    if (aviso) api("/me/notifications/read", { method: "POST", body: JSON.stringify({ ids: [aviso] }) }).then(load).catch(() => {});
    refreshPush();
    if (supported()) setPushState(Notification.permission === "granted" ? "on" : "off");
    else setPushState(isIos() && !standalone() ? "off" : "na");
    return () => { window.clearInterval(t); window.removeEventListener("focus", onFocus); };
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  async function go(n: Item) {
    if (!n.read_at) {
      const r = await api<{ unread: number }>("/me/notifications/read", { method: "POST", body: JSON.stringify({ ids: [n.id] }) }).catch(() => null);
      if (r) setUnread(r.unread);
      setItems((xs) => xs.map((x) => (x.id === n.id ? { ...x, read_at: new Date().toISOString() } : x)));
    }
    setOpen(false);
    if (n.path) (onNavigate ?? ((p: string) => window.location.assign(p)))(n.path);
  }
  async function readAll() {
    const r = await api<{ unread: number }>("/me/notifications/read", { method: "POST", body: JSON.stringify({ all: true }) });
    setUnread(r.unread);
    setItems((xs) => xs.map((x) => ({ ...x, read_at: x.read_at ?? new Date().toISOString() })));
  }
  async function turnOn() {
    setPushMsg("");
    try {
      const err = await enablePush();
      if (err) setPushMsg(err);
      else { setPushState("on"); await api("/me/push/test", { method: "POST" }); setTimeout(load, 1500); }
    } catch (e) { setPushMsg(errMsg(e)); }
  }

  return (
    <div className={`bell${dark ? " dark" : ""}`} ref={box}>
      <button type="button" className="bell-btn" onClick={() => { setOpen((o) => !o); if (!open) load(); }}
        aria-label={unread ? `Avisos: ${unread} não lidos` : "Avisos"} aria-expanded={open}>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0" />
        </svg>
        {unread > 0 && <span className="bell-n">{unread > 99 ? "99+" : unread}</span>}
      </button>
      {open && (
        <div className="bell-pop" role="dialog" aria-label="Avisos">
          <div className="bell-h">
            <b>Avisos</b>
            {unread > 0 && <button type="button" className="linkbtn small" onClick={readAll}>Marcar todos como lidos</button>}
          </div>
          {pushState === "off" && (
            <div className="bell-push">
              <span>Receba os avisos no celular, mesmo com o app fechado.</span>
              <button type="button" className="btn sm" onClick={turnOn}>Ativar</button>
              {pushMsg && <small>{pushMsg}</small>}
            </div>
          )}
          <ul className="bell-list">
            {items.length === 0 && <li className="bell-empty">Nenhum aviso por enquanto.</li>}
            {items.map((n) => (
              <li key={n.id}>
                <button type="button" className={n.read_at ? "" : "new"} onClick={() => go(n)}>
                  <b>{n.title}</b><span>{n.body}</span><small>{ago(n.created_at)}</small>
                </button>
              </li>
            ))}
          </ul>
          <div className="bell-f"><button type="button" className="linkbtn small" onClick={() => { setOpen(false); setPrefs(true); }}>Preferências de aviso</button></div>
        </div>
      )}
      {prefs && <PrefsModal onClose={() => setPrefs(false)} onPush={turnOn} pushState={pushState} />}
    </div>
  );
}

function PrefsModal({ onClose, onPush, pushState }: { onClose: () => void; onPush: () => void; pushState: string }) {
  const [p, setP] = useState<Prefs | null>(null);
  const [quiet, setQuiet] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  useEffect(() => {
    api<Prefs>("/me/notification-preferences").then((x) => { setP(x); setQuiet(!!x.quiet_start); }).catch((e) => setMsg({ kind: "err", text: errMsg(e) }));
  }, []);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!p) return;
    try {
      await api("/me/notification-preferences", { method: "PUT", body: JSON.stringify({
        push: p.push, email: p.email, whatsapp: p.whatsapp,
        quiet_start: quiet ? p.quiet_start || "22:00" : null, quiet_end: quiet ? p.quiet_end || "07:00" : null }) });
      setMsg({ kind: "ok", text: "Preferências salvas." });
    } catch (x) { setMsg({ kind: "err", text: errMsg(x) }); }
  }
  return (
    <Modal title="Preferências de aviso" onClose={onClose}>
      {!p ? <p className="muted">{msg?.text || "Carregando…"}</p> : (
        <form className="form" onSubmit={save}>
          <p className="muted small">Avisos de segurança, cobrança e verificação chegam sempre. Tudo continua no sino do app.</p>
          <label className="check"><input type="checkbox" checked={p.push} onChange={(e) => setP({ ...p, push: e.target.checked })} /> Notificações no celular e no navegador
            <span className="muted small"> · {p.devices ? `${p.devices} aparelho${p.devices > 1 ? "s" : ""}` : "nenhum aparelho ativado"}</span></label>
          {pushState !== "on" && <button type="button" className="btn ghost sm" style={{ alignSelf: "flex-start" }} onClick={onPush}>Ativar neste aparelho</button>}
          <label className="check"><input type="checkbox" checked={p.email} onChange={(e) => setP({ ...p, email: e.target.checked })} /> E-mail</label>
          <label className="check"><input type="checkbox" checked={p.whatsapp} onChange={(e) => setP({ ...p, whatsapp: e.target.checked })} /> WhatsApp</label>
          <label className="check"><input type="checkbox" checked={quiet} onChange={(e) => setQuiet(e.target.checked)} /> Silêncio à noite (sem notificação no celular)</label>
          {quiet && (
            <div className="two">
              <label className="field"><span className="lbl">Das</span><input className="input" type="time" value={p.quiet_start ?? "22:00"} onChange={(e) => setP({ ...p, quiet_start: e.target.value })} /></label>
              <label className="field"><span className="lbl">Até</span><input className="input" type="time" value={p.quiet_end ?? "07:00"} onChange={(e) => setP({ ...p, quiet_end: e.target.value })} /></label>
            </div>
          )}
          {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
          <div className="row"><button className="btn">Salvar</button><button type="button" className="btn ghost" onClick={onClose}>Fechar</button></div>
        </form>
      )}
    </Modal>
  );
}
