"use client";

import { useMemo, useState } from "react";
import { api } from "@/lib/api";
import { Icon, Kpi, PageHead } from "./shell";
import { Alert, errMsg, Modal, useApi } from "./ui";

/** Central do projeto (backoffice): decisões pendentes, riscos, ADRs e consolidações da equipe Tavat. */

type Kind = "decision" | "risk" | "adr" | "note";
type Status = "open" | "in_progress" | "decided" | "resolved" | "accepted" | "superseded" | "archived";
type Priority = "critical" | "high" | "medium" | "low";
type Option = { key: string; label: string; description?: string | null; recommended?: boolean };
type Item = { id: string; code: string; kind: Kind; area: string; title: string; summary: string | null;
  impact: string | null; blocks: string | null; options: Option[]; status: Status; priority: Priority;
  decision_option: string | null; decided_at: string | null; related: string[]; source: string | null;
  created_at: string; updated_at: string; comments: number };
type Comment = { id: string; body: string; created_at: string; author_name: string };
type Detail = Item & { body_md: string | null; decision_md: string | null; decided_by_name: string | null; comments_list: Comment[] };

const KIND: Record<Kind, string> = { decision: "Decisão", risk: "Risco", adr: "ADR", note: "Consolidação" };
const STATUS: Record<Kind, Partial<Record<Status, [string, string]>>> = {
  decision: { open: ["Pendente", "warn"], in_progress: ["Em discussão", "acc"], decided: ["Decidida", "ok"],
    superseded: ["Substituída", ""], archived: ["Arquivada", ""] },
  risk: { open: ["Aberto", "bad"], in_progress: ["Em correção", "warn"], resolved: ["Resolvido", "ok"],
    accepted: ["Aceito", ""], archived: ["Arquivado", ""] },
  adr: { open: ["Proposta", "warn"], in_progress: ["Em discussão", "acc"], accepted: ["Aceita", "ok"],
    superseded: ["Substituída", ""], archived: ["Arquivada", ""] },
  note: { open: ["Vigente", "ok"], archived: ["Arquivada", ""] },
};
const PRIO: Record<Priority, [string, string]> = { critical: ["Crítica", "bad"], high: ["Alta", "warn"],
  medium: ["Média", "acc"], low: ["Baixa", ""] };
const OPEN: Status[] = ["open", "in_progress"];
const isPending = (i: Item) => (i.kind === "decision" || i.kind === "adr") && OPEN.includes(i.status) ||
  (i.kind === "risk" && OPEN.includes(i.status) && (i.priority === "critical" || i.priority === "high"));
const dt = (iso: string) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });

type Tab = "pend" | Kind | "all";
const TABS: [Tab, string][] = [["pend", "Pendências"], ["decision", "Decisões"], ["risk", "Riscos"], ["adr", "ADRs"],
  ["note", "Consolidações"], ["all", "Tudo"]];

export function AdminProject({ canEdit, canDecide }: { canEdit: boolean; canDecide: boolean }) {
  const list = useApi<Item[]>("/admin/project/items");
  const [tab, setTab] = useState<Tab>("pend");
  const [area, setArea] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [form, setForm] = useState<Partial<Detail> | null>(null);
  const items = list.data ?? [];
  const byCode = useMemo(() => Object.fromEntries(items.map((i) => [i.code, i.id])), [items]);
  const areas = useMemo(() => [...new Set(items.map((i) => i.area))].sort(), [items]);
  const shown = items.filter((i) => (tab === "pend" ? isPending(i) : tab === "all" || i.kind === tab) && (!area || i.area === area));
  const count = (f: (i: Item) => boolean) => items.filter(f).length;

  return (
    <>
      <PageHead eyebrow="GERAL" title="Central do projeto"
        desc="O que precisa de decisão, o que cada decisão afeta no que já foi feito, os caminhos possíveis, os riscos e as análises consolidadas.">
        {canEdit && <button className="btn" onClick={() => setForm({ kind: "decision", priority: "medium", status: "open", area: "geral", options: [] })}>
          <Icon name="plus" size={16} />Novo item</button>}
      </PageHead>
      <div className="kpis">
        <Kpi icon="inbox" label="Decisões pendentes" value={count((i) => i.kind === "decision" && OPEN.includes(i.status))} tone="amber" />
        <Kpi icon="spark" label="Riscos críticos abertos" value={count((i) => i.kind === "risk" && i.priority === "critical" && OPEN.includes(i.status))} tone="violet" />
        <Kpi icon="log" label="Riscos abertos" value={count((i) => i.kind === "risk" && OPEN.includes(i.status))} />
        <Kpi icon="book" label="ADRs aceitas" value={`${count((i) => i.kind === "adr" && i.status === "accepted")} de ${count((i) => i.kind === "adr")}`} tone="green" />
      </div>
      <div className="row" style={{ margin: "16px 0 8px", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
        <div className="seg sm" role="group" aria-label="Tipo de item">
          {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>)}
        </div>
        <div className="chips">
          <button className={`chip${!area ? " on" : ""}`} onClick={() => setArea("")}>Todas as áreas</button>
          {areas.map((a) => <button key={a} className={`chip${area === a ? " on" : ""}`} onClick={() => setArea(a)}>{a}</button>)}
        </div>
      </div>
      <div className="card scroll">
        {!list.data ? <p className="muted">{list.error || "Carregando…"}</p> : (
          <table className="tbl">
            <thead><tr><th>Código</th><th>Item</th><th>Área</th><th>Prioridade</th><th>Status</th><th className="r">Comentários</th></tr></thead>
            <tbody>
              {shown.map((i) => (
                <tr key={i.id} onClick={() => setOpen(i.id)} style={{ cursor: "pointer" }}>
                  <td className="small"><b>{i.code}</b><div className="muted">{KIND[i.kind]}</div></td>
                  <td style={{ maxWidth: 520 }}><b>{i.title}</b>{i.summary && <div className="small muted">{i.summary}</div>}
                    {i.blocks && OPEN.includes(i.status) && <div className="small" style={{ marginTop: 4 }}>Trava: {i.blocks}</div>}</td>
                  <td className="small">{i.area}</td>
                  <td><span className={`tag ${PRIO[i.priority][1]}`}>{PRIO[i.priority][0]}</span></td>
                  <td><StatusTag item={i} /></td>
                  <td className="r">{i.comments || "—"}</td>
                </tr>))}
              {shown.length === 0 && <tr><td colSpan={6} className="muted">Nada aqui.</td></tr>}
            </tbody>
          </table>
        )}
      </div>
      {open && <ItemModal id={open} canEdit={canEdit} canDecide={canDecide} byCode={byCode}
        onOpen={setOpen} onEdit={(d) => { setOpen(null); setForm(d); }} onClose={() => { setOpen(null); list.reload(); }} />}
      {form && <ItemForm initial={form} onClose={(id) => { setForm(null); list.reload(); if (id) setOpen(id); }} />}
    </>
  );
}

function StatusTag({ item }: { item: Pick<Item, "kind" | "status"> }) {
  const s = STATUS[item.kind][item.status];
  return <span className={`tag ${s?.[1] ?? ""}`}>{s?.[0] ?? item.status}</span>;
}

function ItemModal({ id, canEdit, canDecide, byCode, onOpen, onEdit, onClose }: {
  id: string; canEdit: boolean; canDecide: boolean; byCode: Record<string, string>;
  onOpen: (id: string) => void; onEdit: (d: Detail) => void; onClose: () => void;
}) {
  const d = useApi<Detail>(`/admin/project/items/${id}`);
  const [msg, setMsg] = useState("");
  const [comment, setComment] = useState("");
  const [pick, setPick] = useState<string>("");
  const [why, setWhy] = useState("");
  const it = d.data;
  async function send(path: string, body: unknown, method = "POST") {
    setMsg("");
    try { await api(path, { method, body: JSON.stringify(body) }); d.reload(); return true; }
    catch (e) { setMsg(errMsg(e)); return false; }
  }
  const decidable = it && (it.kind === "decision" || it.kind === "adr") && OPEN.includes(it.status);
  return (
    <Modal title={it ? `${it.code} · ${it.title}` : "Carregando…"} onClose={onClose} wide>
      {!it ? <p className="muted">{d.error || "Carregando…"}</p> : (
        <div className="project-item">
          <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <span className="tag">{KIND[it.kind]}</span><StatusTag item={it} />
            <span className={`tag ${PRIO[it.priority][1]}`}>{PRIO[it.priority][0]}</span>
            <span className="muted small">{it.area} · atualizado em {dt(it.updated_at)}</span>
            <span style={{ flex: 1 }} />
            {canEdit && <select className="input" style={{ height: 34, width: 160 }} aria-label="Status" value={it.status}
              onChange={(e) => send(`/admin/project/items/${it.id}`, { status: e.target.value }, "PATCH")}>
              {Object.entries(STATUS[it.kind]).filter(([k]) => k !== "decided").map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
              {it.status === "decided" && <option value="decided">Decidida</option>}
            </select>}
            {canEdit && <button className="btn ghost sm" onClick={() => onEdit(it)}>Editar</button>}
          </div>
          <Alert>{msg}</Alert>
          {it.summary && <p>{it.summary}</p>}
          {it.impact && <Section title="O que isso afeta no que já foi feito"><p className="small">{it.impact}</p></Section>}
          {it.blocks && <Section title="O que fica parado enquanto não se decide"><p className="small">{it.blocks}</p></Section>}
          {it.decision_md && (
            <Section title="Decisão registrada">
              <div className="alert ok" role="status">
                {it.decision_option && <b>{it.options.find((o) => o.key === it.decision_option)?.label ?? it.decision_option}. </b>}
                {it.decision_md}
                <div className="small muted" style={{ marginTop: 4 }}>{it.decided_by_name ?? "Equipe Tavat"}{it.decided_at && ` · ${dt(it.decided_at)}`}</div>
              </div>
            </Section>)}
          {it.options.length > 0 && (
            <Section title="Caminhos possíveis">
              <div style={{ display: "grid", gap: 8 }}>
                {it.options.map((o) => (
                  <label key={o.key} className="card" style={{ padding: 12, display: "block", cursor: decidable && canDecide ? "pointer" : "default",
                    borderColor: it.decision_option === o.key || pick === o.key ? "var(--acc)" : undefined }}>
                    {decidable && canDecide && <input type="radio" name="opt" checked={pick === o.key} onChange={() => setPick(o.key)} style={{ marginRight: 8 }} />}
                    <b>{o.label}</b>
                    {o.recommended && <span className="tag acc" style={{ marginLeft: 8 }}>Recomendado</span>}
                    {it.decision_option === o.key && <span className="tag ok" style={{ marginLeft: 8 }}>Escolhido</span>}
                    {o.description && <div className="small muted" style={{ marginTop: 4 }}>{o.description}</div>}
                  </label>))}
              </div>
            </Section>)}
          {decidable && canDecide && (
            <Section title="Registrar decisão">
              <textarea className="input" rows={3} placeholder="O que foi decidido e por quê" value={why} onChange={(e) => setWhy(e.target.value)} />
              <div className="row" style={{ justifyContent: "flex-end", marginTop: 8 }}>
                <button className="btn" disabled={why.trim().length < 3 || (it.options.length > 0 && !pick)}
                  onClick={async () => { if (await send(`/admin/project/items/${it.id}/decide`, { option: pick || null, decision_md: why.trim() })) { setWhy(""); setPick(""); } }}>
                  Registrar decisão</button>
              </div>
            </Section>)}
          {it.body_md && <Section title="Detalhes"><Md text={it.body_md} /></Section>}
          {(it.related.length > 0 || it.source) && (
            <Section title="Relacionados">
              <div className="chips">
                {it.related.map((c) => byCode[c]
                  ? <button key={c} className="chip" onClick={() => onOpen(byCode[c])}>{c}</button>
                  : <span key={c} className="chip">{c}</span>)}
              </div>
              {it.source && <p className="small muted" style={{ marginTop: 6 }}>Origem: {it.source}</p>}
            </Section>)}
          <Section title={`Comentários (${it.comments_list.length})`}>
            {it.comments_list.map((c) => (
              <div key={c.id} style={{ borderLeft: "3px solid var(--line)", padding: "4px 10px", margin: "8px 0" }}>
                <div className="small"><b>{c.author_name}</b> <span className="muted">{dt(c.created_at)}</span></div>
                <div style={{ whiteSpace: "pre-wrap" }}>{c.body}</div>
              </div>))}
            <textarea className="input" rows={2} placeholder="Comente, sugira um caminho ou registre uma informação" value={comment}
              onChange={(e) => setComment(e.target.value)} />
            <div className="row" style={{ justifyContent: "flex-end", marginTop: 8 }}>
              <button className="btn ghost" disabled={!comment.trim()}
                onClick={async () => { if (await send(`/admin/project/items/${it.id}/comments`, { body: comment.trim() })) setComment(""); }}>Comentar</button>
            </div>
          </Section>
        </div>
      )}
    </Modal>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <section style={{ marginTop: 16 }}><h3 style={{ fontSize: 14, margin: "0 0 6px" }}>{title}</h3>{children}</section>;
}

function ItemForm({ initial, onClose }: { initial: Partial<Detail>; onClose: (id?: string) => void }) {
  const isNew = !initial.id;
  const [f, setF] = useState({
    code: initial.code ?? "", kind: (initial.kind ?? "decision") as Kind, area: initial.area ?? "geral", title: initial.title ?? "",
    summary: initial.summary ?? "", impact: initial.impact ?? "", blocks: initial.blocks ?? "", body_md: initial.body_md ?? "",
    priority: (initial.priority ?? "medium") as Priority, related: (initial.related ?? []).join(", "), source: initial.source ?? "",
    options: (initial.options ?? []).map((o) => ({ ...o, description: o.description ?? "" })),
  });
  const [msg, setMsg] = useState("");
  const set = (k: keyof typeof f, v: unknown) => setF({ ...f, [k]: v });
  async function save(e: React.FormEvent) {
    e.preventDefault(); setMsg("");
    const opts = f.options.filter((o) => o.label.trim()).map((o, n) => ({
      key: o.key || `op-${n + 1}`, label: o.label.trim(), description: o.description?.trim() || null, recommended: !!o.recommended }));
    const body = { area: f.area, title: f.title, summary: f.summary || null, impact: f.impact || null, blocks: f.blocks || null,
      body_md: f.body_md || null, priority: f.priority, source: f.source || null, options: opts,
      related: f.related.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean) };
    try {
      const out = isNew
        ? await api<Detail>("/admin/project/items", { method: "POST", body: JSON.stringify({ ...body, code: f.code.trim().toUpperCase(), kind: f.kind }) })
        : await api<Detail>(`/admin/project/items/${initial.id}`, { method: "PATCH", body: JSON.stringify(body) });
      onClose(out.id);
    } catch (err) { setMsg(errMsg(err)); }
  }
  return (
    <Modal title={isNew ? "Novo item" : `Editar ${initial.code}`} onClose={() => onClose()} wide>
      <form onSubmit={save}>
        <Alert>{msg}</Alert>
        {isNew && <div className="two">
          <label className="field"><span className="lbl">Código (ex.: DEC-FIN-F)</span>
            <input className="input" required pattern="[A-Za-z0-9][A-Za-z0-9-]{1,29}" value={f.code} onChange={(e) => set("code", e.target.value)} /></label>
          <label className="field"><span className="lbl">Tipo</span>
            <select className="input" value={f.kind} onChange={(e) => set("kind", e.target.value)}>
              {Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        </div>}
        <div className="two">
          <label className="field"><span className="lbl">Área</span>
            <input className="input" required minLength={2} maxLength={40} value={f.area} onChange={(e) => set("area", e.target.value)} /></label>
          <label className="field"><span className="lbl">Prioridade</span>
            <select className="input" value={f.priority} onChange={(e) => set("priority", e.target.value)}>
              {Object.entries(PRIO).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select></label>
        </div>
        <label className="field"><span className="lbl">Título</span>
          <input className="input" required minLength={3} maxLength={200} value={f.title} onChange={(e) => set("title", e.target.value)} /></label>
        <label className="field"><span className="lbl">Resumo</span>
          <textarea className="input" rows={2} maxLength={800} value={f.summary} onChange={(e) => set("summary", e.target.value)} /></label>
        <label className="field"><span className="lbl">O que isso afeta no que já foi feito</span>
          <textarea className="input" rows={2} maxLength={3000} value={f.impact} onChange={(e) => set("impact", e.target.value)} /></label>
        <label className="field"><span className="lbl">O que fica parado enquanto não se decide</span>
          <input className="input" maxLength={800} value={f.blocks} onChange={(e) => set("blocks", e.target.value)} /></label>
        <div className="field"><span className="lbl">Caminhos possíveis</span>
          {f.options.map((o, n) => (
            <div key={n} className="row" style={{ gap: 8, marginBottom: 6, alignItems: "center" }}>
              <input className="input" placeholder="Caminho" value={o.label} style={{ flex: 1 }}
                onChange={(e) => set("options", f.options.map((x, j) => j === n ? { ...x, label: e.target.value } : x))} />
              <input className="input" placeholder="Explicação" value={o.description ?? ""} style={{ flex: 2 }}
                onChange={(e) => set("options", f.options.map((x, j) => j === n ? { ...x, description: e.target.value } : x))} />
              <label className="small" style={{ whiteSpace: "nowrap" }}><input type="checkbox" checked={!!o.recommended}
                onChange={(e) => set("options", f.options.map((x, j) => j === n ? { ...x, recommended: e.target.checked } : x))} /> Recomendado</label>
              <button type="button" className="btn ghost sm" aria-label="Remover caminho"
                onClick={() => set("options", f.options.filter((_, j) => j !== n))}><Icon name="x" size={14} /></button>
            </div>))}
          <button type="button" className="btn ghost sm" onClick={() => set("options", [...f.options, { key: "", label: "", description: "" }])}>
            <Icon name="plus" size={14} />Adicionar caminho</button>
        </div>
        <label className="field"><span className="lbl">Detalhes (markdown: # título, - lista, | tabela |, **negrito**)</span>
          <textarea className="input" rows={8} maxLength={60000} value={f.body_md} onChange={(e) => set("body_md", e.target.value)} /></label>
        <div className="two">
          <label className="field"><span className="lbl">Relacionados (códigos separados por vírgula)</span>
            <input className="input" value={f.related} onChange={(e) => set("related", e.target.value)} /></label>
          <label className="field"><span className="lbl">Origem</span>
            <input className="input" maxLength={300} value={f.source} onChange={(e) => set("source", e.target.value)} /></label>
        </div>
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn">{isNew ? "Criar" : "Salvar"}</button></div>
      </form>
    </Modal>
  );
}

/** Markdown simples sem HTML vindo do servidor: títulos, listas, tabelas, **negrito** e `código`. */
function Md({ text }: { text: string }) {
  const inline = (s: string) => s.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g).map((p, i) => {
    if (p.startsWith("**") && p.endsWith("**")) return <b key={i}>{p.slice(2, -2)}</b>;
    if (p.startsWith("`") && p.endsWith("`")) return <code key={i}>{p.slice(1, -1)}</code>;
    const link = /^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/.exec(p);   // só http(s): nada de javascript:
    return link ? <a key={i} href={link[2]} target="_blank" rel="noreferrer noopener">{link[1]}</a> : p;
  });
  const lines = text.replace(/\r/g, "").split("\n");
  const out: React.ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    const h = l.match(/^(#{1,4})\s+(.*)$/);
    if (h) { out.push(<h4 key={i} style={{ margin: "12px 0 4px" }}>{inline(h[2])}</h4>); i++; continue; }
    if (l.trim().startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        const cells = lines[i].trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        if (!cells.every((c) => /^:?-{2,}:?$/.test(c))) rows.push(cells);
        i++;
      }
      const [head, ...body] = rows;
      out.push(<div key={i} className="scroll"><table className="tbl"><thead><tr>{head.map((c, j) => <th key={j}>{inline(c)}</th>)}</tr></thead>
        <tbody>{body.map((r, j) => <tr key={j}>{r.map((c, k) => <td key={k}>{inline(c)}</td>)}</tr>)}</tbody></table></div>);
      continue;
    }
    const li = /^\s*([-*]|\d+[.)])\s+/;
    if (li.test(l)) {
      const ordered = /^\s*\d/.test(l);
      const items: string[] = [];
      while (i < lines.length && li.test(lines[i])) items.push(lines[i++].replace(li, ""));
      const L = ordered ? "ol" : "ul";
      out.push(<L key={i}>{items.map((t, j) => <li key={j}>{inline(t)}</li>)}</L>);
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|\s*\||\s*([-*]|\d+[.)])\s+)/.test(lines[i])) para.push(lines[i++]);
    out.push(<p key={i}>{inline(para.join(" "))}</p>);
  }
  return <>{out}</>;
}
