"use client";

/* Relatórios da empresa: catálogo conforme plano e papel, filtros, prévia, CSV e escala para imprimir. */

import { useMemo, useState } from "react";
import { getSession } from "@/lib/api";
import { Alert, brl, fmtDate, useApi } from "./ui";

type Item = { key: string; group: string; title: string; desc: string; available: boolean; reason: string | null };
type Catalog = { reports: Item[]; teams: { id: string; name: string; branch_id: string }[]; branches: { id: string; name: string }[] };
type Row = Record<string, string | number>;
type Result = {
  key: string; title: string; start: string; end: string; columns: { key: string; label: string }[]; rows: Row[];
  summary?: Record<string, number>; note?: string; money?: string[]; printable?: boolean;
};

const iso = (d: Date) => d.toLocaleDateString("sv-SE");
function monthRange(offset: number): [string, string] {
  const n = new Date();
  return [iso(new Date(n.getFullYear(), n.getMonth() + offset, 1)), iso(new Date(n.getFullYear(), n.getMonth() + offset + 1, 0))];
}
const PRESETS: [string, number][] = [["Mês passado", -1], ["Este mês", 0], ["Próximo mês", 1]];
const SUMMARY_LABEL: Record<string, string> = {
  gap: "dias-equipe abaixo do mínimo", covered: "cobertos pelo marketplace", open: "ainda descobertos",
  pending: "sem ciência", total: "registros", worked: "dias trabalhados",
};
const MAX_PREVIEW = 300;

export function CompanyReports({ tenantId }: { tenantId: string }) {
  const cat = useApi<Catalog>(`/tenants/${tenantId}/reports`);
  const [key, setKey] = useState<string | null>(null);
  const [[start, end], setRange] = useState<[string, string]>(monthRange(0));
  const [branch, setBranch] = useState("");
  const [team, setTeam] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const days = (Date.parse(end) - Date.parse(start)) / 86400000;
  const bad = !start || !end || days < 0 || days > 62;
  const qs = `start=${start}&end=${end}${branch ? `&branch_id=${branch}` : ""}${team ? `&team_id=${team}` : ""}`;
  const res = useApi<Result>(key && !bad ? `/tenants/${tenantId}/reports/${key}?${qs}` : null);
  const teams = useMemo(() => (cat.data?.teams ?? []).filter((t) => !branch || t.branch_id === branch), [cat.data, branch]);

  if (!cat.data) return <p className="muted">{cat.error || "Carregando…"}</p>;
  const groups = [...new Set(cat.data.reports.map((r) => r.group))];
  const sel = cat.data.reports.find((r) => r.key === key);

  async function exportCsv() {
    if (!key) return;
    setMsg(""); setBusy(true);
    try {
      const r = await fetch(`/api/tenants/${tenantId}/reports/${key}/export.csv?${qs}`,
        { headers: { Authorization: `Bearer ${getSession()?.access_token ?? ""}` } });
      if (!r.ok) throw new Error();
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement("a"); a.href = url; a.download = `${key}-${start}-${end}.csv`; a.click();
      URL.revokeObjectURL(url);
    } catch { setMsg("Não foi possível exportar."); } finally { setBusy(false); }
  }

  return (
    <>
      <div className="rep-cat">
        {groups.map((g) => (
          <section key={g}>
            <h4 className="muted small" style={{ margin: "0 0 6px", textTransform: "uppercase", letterSpacing: ".04em" }}>{g}</h4>
            <div className="rep-grid">
              {cat.data!.reports.filter((r) => r.group === g).map((r) => (
                <button key={r.key} type="button" disabled={!r.available}
                  className={`card rep-card${key === r.key ? " on" : ""}${r.available ? "" : " off"}`}
                  onClick={() => setKey(r.key)} title={r.reason ?? undefined}>
                  <b>{r.title}</b>
                  <span className="small muted">{r.available ? r.desc : r.reason}</span>
                </button>
              ))}
            </div>
          </section>
        ))}
      </div>

      {sel && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="row" style={{ flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
            <h3 style={{ margin: 0, marginRight: 8 }}>{sel.title}</h3>
            {PRESETS.map(([l, o]) => {
              const [a, b] = monthRange(o);
              return <button key={l} type="button" className={`chip${start === a && end === b ? " on" : ""}`} onClick={() => setRange([a, b])}>{l}</button>;
            })}
            <input className="input sm" type="date" style={{ width: "auto" }} value={start} onChange={(e) => setRange([e.target.value, end])} aria-label="Início" />
            <span className="muted small">a</span>
            <input className="input sm" type="date" style={{ width: "auto" }} value={end} onChange={(e) => setRange([start, e.target.value])} aria-label="Fim" />
            {sel.group !== "Marketplace" || sel.key === "custo_marketplace" ? <>
              {cat.data.branches.length > 1 && (
                <select className="input sm" style={{ width: "auto" }} value={branch} aria-label="Unidade"
                  onChange={(e) => { setBranch(e.target.value); setTeam(""); }}>
                  <option value="">Todas as unidades</option>
                  {cat.data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
                </select>)}
              {sel.group !== "Marketplace" && (
                <select className="input sm" style={{ width: "auto" }} value={team} onChange={(e) => setTeam(e.target.value)} aria-label="Equipe">
                  <option value="">Todas as equipes</option>
                  {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </select>)}
            </> : null}
            <span style={{ flex: 1 }} />
            {res.data?.printable && <button type="button" className="btn ghost sm" disabled={!res.data.rows.length}
              onClick={() => printSchedule(res.data!)}>Imprimir para o mural</button>}
            <button type="button" className="btn sm" onClick={exportCsv} disabled={busy || bad || !res.data}>
              {busy ? "Exportando…" : "Exportar CSV"}</button>
          </div>
          {bad && <Alert>Escolha um período de até 62 dias.</Alert>}
          {msg && <Alert>{msg}</Alert>}
          {!bad && <Preview res={res.data} error={res.error} />}
        </div>
      )}
      {!sel && <p className="muted small" style={{ marginTop: 12 }}>Escolha um relatório para ver a prévia e exportar.
        A exportação fica registrada no histórico da empresa.</p>}
    </>
  );
}

function Preview({ res, error }: { res: Result | null; error: string }) {
  if (!res) return <p className="muted">{error || "Carregando…"}</p>;
  const money = new Set(res.money ?? []);
  const fmt = (k: string, v: string | number | undefined) =>
    v === undefined || v === "" ? "—" : money.has(k) && typeof v === "number" ? brl(v)
      : typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) ? fmtDate(v, { day: "2-digit", month: "2-digit", year: "numeric" })
        : typeof v === "string" && /^\d{4}-\d{2}$/.test(v) ? `${v.slice(5)}/${v.slice(0, 4)}`
          : typeof v === "number" ? v.toLocaleString("pt-BR") : v;
  return (
    <>
      {res.summary && (
        <div className="row small" style={{ gap: 16, flexWrap: "wrap", marginBottom: 12 }}>
          {Object.entries(res.summary).map(([k, v]) => (
            <span key={k}><b>{k === "total" && money.size ? brl(v) : v.toLocaleString("pt-BR")}</b>{" "}
              {k === "total" && money.size ? "no período" : SUMMARY_LABEL[k] ?? k}</span>))}
        </div>
      )}
      {!res.rows.length ? <p className="muted">Nada neste período.</p> : (
        <div className="scroll">
          <table className="tbl">
            <thead><tr>{res.columns.map((c) => <th key={c.key}>{c.label}</th>)}</tr></thead>
            <tbody>
              {res.rows.slice(0, MAX_PREVIEW).map((r, i) => (
                <tr key={i}>{res.columns.map((c) => <td key={c.key}>{fmt(c.key, r[c.key])}</td>)}</tr>))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted small" style={{ marginTop: 8 }}>
        {res.rows.length > MAX_PREVIEW ? `Mostrando ${MAX_PREVIEW} de ${res.rows.length} linhas. O CSV traz todas. ` : ""}
        {res.note}</p>
    </>
  );
}

/* Escala em grade (colaborador × dia), uma página por equipe, numa janela só para imprimir. */
function printSchedule(res: Result) {
  const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
  const dates: string[] = [];
  for (let d = new Date(`${res.start}T12:00:00`); iso(d) <= res.end; d.setDate(d.getDate() + 1)) dates.push(iso(d));
  const byTeam = new Map<string, Map<string, Map<string, Row>>>();
  for (const r of res.rows) {
    const t = `${r.branch} · ${r.team}`;
    const people = byTeam.get(t) ?? new Map<string, Map<string, Row>>();
    const days = people.get(String(r.name)) ?? new Map<string, Row>();
    days.set(String(r.date), r); people.set(String(r.name), days); byTeam.set(t, people);
  }
  const wd = ["D", "S", "T", "Q", "Q", "S", "S"];
  const cell = (r?: Row) => !r ? "" : r.kind === "Trabalho" ? `${esc(String(r.start))}<br>${esc(String(r.end))}`
    : r.kind === "Folga" ? "<b>F</b>" : "<i>A</i>";
  const pages = [...byTeam.entries()].map(([t, people]) => `
    <section><h1>${esc(t)}</h1><p>Escala publicada de ${fmtDate(res.start, { day: "2-digit", month: "2-digit", year: "numeric" })}
      a ${fmtDate(res.end, { day: "2-digit", month: "2-digit", year: "numeric" })}. F = folga, A = ausência.</p>
    <table><thead><tr><th class="n">Colaborador</th>${dates.map((d) => {
      const x = new Date(`${d}T12:00:00`);
      return `<th class="${x.getDay() === 0 ? "sun" : ""}">${wd[x.getDay()]}<br>${x.getDate()}</th>`;
    }).join("")}</tr></thead>
    <tbody>${[...people.entries()].map(([n, days]) => `<tr><td class="n">${esc(n)}</td>${dates.map((d) =>
      `<td class="${new Date(`${d}T12:00:00`).getDay() === 0 ? "sun" : ""}">${cell(days.get(d))}</td>`).join("")}</tr>`).join("")}</tbody>
    </table></section>`).join("");
  const w = window.open("", "_blank");
  if (!w) return;
  w.document.write(`<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>${esc(res.title)}</title><style>
    @page { size: A4 landscape; margin: 10mm; }
    body { font: 10px/1.25 system-ui, sans-serif; color: #111; }
    section { page-break-after: always; } section:last-child { page-break-after: auto; }
    h1 { font-size: 15px; margin: 0 0 2px; } p { margin: 0 0 8px; color: #555; }
    table { border-collapse: collapse; width: 100%; table-layout: fixed; }
    th, td { border: 1px solid #bbb; padding: 2px; text-align: center; font-size: 8.5px; }
    th.n, td.n { width: 120px; text-align: left; font-size: 10px; white-space: nowrap; overflow: hidden; }
    .sun { background: #f1f1f1; }
  </style></head><body>${pages}<script>window.onload = () => window.print();</script></body></html>`);
  w.document.close();
}
