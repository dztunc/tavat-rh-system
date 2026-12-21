"use client";

// Cliente da API. A sessão (tokens do Supabase Auth) fica no localStorage do app.
const KEY = "tavat.session";

export type Session = { access_token: string; refresh_token: string; expires_at?: number };

export class ApiError extends Error {
  constructor(public status: number, message: string, public data?: unknown) {
    super(message);
  }
}

export function getSession(): Session | null {
  if (typeof window === "undefined") return null;
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "null");
  } catch {
    return null;
  }
}

export function setSession(s: Session | null) {
  if (s) localStorage.setItem(KEY, JSON.stringify(s));
  else localStorage.removeItem(KEY);
}

let refreshing: Promise<boolean> | null = null;

async function refresh(): Promise<boolean> {
  const s = getSession();
  if (!s?.refresh_token) return false;
  refreshing ??= fetch("/api/auth/refresh", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ refresh_token: s.refresh_token }),
  })
    .then(async (r) => {
      if (!r.ok) return false;
      setSession(await r.json());
      return true;
    })
    .finally(() => (refreshing = null));
  return refreshing;
}

function message(data: unknown, status: number): string {
  const d = (data as { detail?: unknown })?.detail;
  if (typeof d === "string") return d;
  if (d && typeof d === "object" && typeof (d as { message?: unknown }).message === "string")
    return (d as { message: string }).message;
  if (Array.isArray(d)) return "Dados inválidos. Confira os campos.";
  if (status >= 500) return "O servidor não respondeu como esperado. Tente novamente.";
  return "Não foi possível concluir.";
}

export async function api<T = unknown>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const s = getSession();
  const headers = new Headers(init.headers);
  if (s) headers.set("Authorization", `Bearer ${s.access_token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("content-type", "application/json");

  let r: Response;
  try {
    r = await fetch(`/api${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "Sem conexão com o servidor.");
  }
  if (r.status === 401 && retry && s && (await refresh())) return api<T>(path, init, false);
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : null;
  if (!r.ok) {
    if (r.status === 401 && !path.startsWith("/auth/")) setSession(null);
    throw new ApiError(r.status, message(data, r.status), data);
  }
  return data as T;
}

/** Resposta final de um chat com IA (o evento "done" do streaming). */
export type ChatDone<A = unknown> = { reply: string; actions: A[]; conversation_id: string | null; refused: boolean };

/** Pergunta a um chat com IA em streaming (SSE): o texto chega aos pedaços em onText, cada ferramenta consultada em
 * onTool, e a promessa devolve a resposta final, que substitui o texto transmitido. */
export async function askStream<A = unknown>(
  path: string,
  body: Record<string, unknown>,
  on: { onText?: (chunk: string) => void; onTool?: (label: string) => void },
  retry = true,
): Promise<ChatDone<A>> {
  const s = getSession();
  const headers = new Headers({ "content-type": "application/json", accept: "text/event-stream" });
  if (s) headers.set("Authorization", `Bearer ${s.access_token}`);
  let r: Response;
  try {
    r = await fetch(`/api${path}`, { method: "POST", headers, body: JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "Sem conexão com o servidor.");
  }
  if (r.status === 401 && retry && s && (await refresh())) return askStream<A>(path, body, on, false);
  if (!r.ok || !r.body) {
    const data = r.headers.get("content-type")?.includes("json") ? await r.json() : null;
    if (r.status === 401) setSession(null);
    throw new ApiError(r.status, message(data, r.status), data);
  }
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const event = /^event: (.*)$/m.exec(block)?.[1];
      const raw = /^data: (.*)$/m.exec(block)?.[1];
      if (!event || raw === undefined) continue;
      const data = JSON.parse(raw);
      if (event === "text") on.onText?.(data.text);
      else if (event === "tool") on.onTool?.(data.label);
      else if (event === "done") return data as ChatDone<A>;
      else if (event === "error") throw new ApiError(data.status, message(data, data.status), data);
    }
  }
  throw new ApiError(502, "A resposta foi interrompida. Tente de novo.");
}

export const onlyDigits =(v: string) => v.replace(/\D/g, "");

export function maskCpf(v: string) {
  const d = onlyDigits(v).slice(0, 11);
  return d
    .replace(/^(\d{3})(\d)/, "$1.$2")
    .replace(/^(\d{3})\.(\d{3})(\d)/, "$1.$2.$3")
    .replace(/\.(\d{3})(\d{1,2})$/, ".$1-$2");
}
