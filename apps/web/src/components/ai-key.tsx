"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Panel } from "@/components/shell";
import { Alert, errMsg, useApi } from "@/components/ui";

type KeyInfo = {
  configured: boolean; last4: string | null; updated_at: string | null; readable: boolean;
  in_use: "empresa" | "plataforma" | "env" | null;
};

const IN_USE: Record<NonNullable<KeyInfo["in_use"]>, string> = {
  empresa: "a chave da empresa",
  plataforma: "a chave da Tavat",
  env: "a chave do arquivo .env da API",
};

/** Chave do Claude (Anthropic): a da empresa, posta pelo admin dela, ou a da plataforma, posta no backoffice.
 *  A chave é testada na Anthropic e guardada cifrada; a tela só vê os 4 últimos caracteres. */
export function AiKeyPanel({ path, scope, canEdit = true }: { path: string; scope: "empresa" | "plataforma"; canEdit?: boolean }) {
  const r = useApi<KeyInfo>(path);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const k = r.data;

  async function send(method: "PUT" | "DELETE") {
    if (method === "DELETE" && !confirm(scope === "empresa"
      ? "Remover a chave da empresa? O assistente volta a usar a da Tavat, com os limites do plano."
      : "Remover a chave da plataforma? Sem ela, a IA usa a chave do .env da API, se houver.")) return;
    setBusy(true); setMsg(null);
    try {
      const out = await api<KeyInfo>(path, method === "PUT"
        ? { method, body: JSON.stringify({ api_key: value.trim() }) } : { method });
      r.setData(out); setValue("");
      setMsg({ kind: "ok", text: method === "PUT" ? "Chave testada e guardada." : "Chave removida." });
    } catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
    finally { setBusy(false); }
  }

  const sub = scope === "empresa"
    ? "Com a chave da empresa, o assistente usa a conta dela na Anthropic e os limites de perguntas do plano deixam de valer. Sem ela, usa a da Tavat."
    : "Usada pelas empresas sem chave própria e pelos chats da documentação, do cadastro e do backoffice.";

  return (
    <Panel title="Chave do Claude (Anthropic)" sub={sub}>
      {!k && <p className="muted">{r.error || "Carregando…"}</p>}
      {k && <>
        <p style={{ margin: "0 0 12px" }}>
          {k.configured
            ? <>Chave {scope === "empresa" ? "da empresa" : "da plataforma"}: <code>sk-ant-…{k.last4}</code>
                {k.updated_at && <span className="muted"> · trocada em {new Date(k.updated_at).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}</span>}</>
            : <span className="muted">Nenhuma chave {scope === "empresa" ? "da empresa" : "posta pela tela"}.</span>}
          <br />
          <span className="small">Em uso agora: <b>{k.in_use ? IN_USE[k.in_use] : "nenhuma (a IA está desligada)"}</b>.</span>
        </p>
        {k.configured && !k.readable && (
          <Alert kind="err">A chave guardada não pode mais ser lida (o segredo da API mudou). Coloque a chave de novo.</Alert>
        )}
        {canEdit ? (
          <form className="row" style={{ gap: 8, flexWrap: "wrap" }} onSubmit={(e) => { e.preventDefault(); if (value.trim()) send("PUT"); }}>
            <input className="input" type="password" autoComplete="off" spellCheck={false} style={{ flex: 1, minWidth: 260 }}
              placeholder="sk-ant-…" aria-label="Chave da API da Anthropic" value={value} onChange={(e) => setValue(e.target.value)} />
            <button className="btn" disabled={busy || !value.trim()}>{busy ? "Testando…" : k.configured ? "Trocar chave" : "Salvar chave"}</button>
            {k.configured && <button type="button" className="btn ghost" disabled={busy} onClick={() => send("DELETE")}>Remover</button>}
          </form>
        ) : <p className="muted small">Só a equipe com permissão troca esta chave.</p>}
        {msg && <div style={{ marginTop: 12 }}><Alert kind={msg.kind}>{msg.text}</Alert></div>}
        <p className="muted small" style={{ marginTop: 12 }}>
          Crie a chave no Console da Anthropic (console.anthropic.com → API Keys). Antes de guardar, a Tavat testa a chave
          sem custo. Ela fica cifrada e ninguém consegue vê-la de novo, nem a equipe Tavat: para trocar, cole uma nova.
        </p>
      </>}
    </Panel>
  );
}
