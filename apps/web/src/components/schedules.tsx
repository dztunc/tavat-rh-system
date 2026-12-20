"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { Alert, errMsg, fmtDate, Modal, nextMonth, useApi, WD, weekday } from "./ui";

type Team = { id: string; name: string; department_id: string; employees: number };
type Org = { teams: Team[]; departments: { id: string; name: string; branch_id: string }[];
  branches: { id: string; name: string }[] };
type VersionRow = { id: string; version_no: number; status: string; source: string; notes: string | null;
  total_deficit: number | null; period_start: string; period_end: string };
type Cell = { kind: "work" | "off" | "absence"; start: string | null; end: string | null };
type Conflict = { severity: "error" | "warning"; employee: string | null; date: string | null; message: string };
export type Grid = {
  version: { id: string; version_no: number; status: string; source: string; notes: string | null; team_name: string;
    period_start: string; period_end: string; team_id: string };
  employees: { id: string; name: string; days: Record<string, Cell> }[];
  days: { date: string; need: number; have: number; deficit: number;
    peak?: { extra: number; reason: string }; gap?: Record<GapKind, number> }[];
  conflicts: Conflict[]; acknowledged: number; shift: { start: string; end: string } | null;
};
type Settings = { default_shift_id: string | null; work_days_per_week: number; max_consecutive_days: number;
  sunday_off_every_weeks: number; marketplace_area_id: number | null; marketplace_daily_rate: number | null;
  coverage: Record<string, number> };

const STATUS: Record<string, [string, string]> = {
  draft: ["Rascunho", "warn"], published: ["Publicada", "ok"], superseded: ["Substituída", ""], discarded: ["Descartada", ""],
};
const SOURCE: Record<string, string> = { engine: "motor", assistant: "assistente", manual: "manual" };

// Tipo de lacuna (docs/estudo-escala-e-marketplace.md, 5.3).
export type GapKind = "unforeseen" | "peak" | "structural";
export const GAP_KIND: Record<GapKind, { label: string; short: string; tag: string; help: string }> = {
  unforeseen: { label: "Imprevista", short: "I", tag: "info",
    help: "Surgiu depois de a escala ser publicada: falta, atestado, afastamento." },
  peak: { label: "Pico", short: "P", tag: "warn", help: "Dia de pico declarado pela empresa." },
  structural: { label: "Estrutural", short: "E", tag: "bad",
    help: "Já nasce na escala planejada. Vai ao marketplace por no máximo 3 semanas seguidas no mesmo dia da semana." },
};
const KINDS: GapKind[] = ["unforeseen", "peak", "structural"];
const gapText = (g?: Record<GapKind, number>) =>
  g ? KINDS.filter((k) => g[k] > 0).map((k) => `${g[k]} ${GAP_KIND[k].label.toLowerCase()}`).join(", ") : "";

export function SchedulesPanel({ tenantId, openVersion }: { tenantId: string; openVersion?: string | null }) {
  const org = useApi<Org>(`/tenants/${tenantId}/org`);
  const [teamId, setTeamId] = useState("");
  const [month, setMonth] = useState(nextMonth());
  const [versionId, setVersionId] = useState<string | null>(openVersion ?? null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [rules, setRules] = useState(false);
  const versions = useApi<VersionRow[]>(teamId ? `/tenants/${tenantId}/teams/${teamId}/schedules?month=${month}` : null);

  useEffect(() => { if (openVersion) setVersionId(openVersion); }, [openVersion]);
  useEffect(() => {
    if (!teamId && org.data?.teams.length) setTeamId(org.data.teams[0].id);
  }, [org.data, teamId]);

  const teamLabel = (t: Team) => {
    const d = org.data?.departments.find((x) => x.id === t.department_id);
    const b = org.data?.branches.find((x) => x.id === d?.branch_id);
    return [b?.name, d?.name, t.name].filter(Boolean).join(" · ");
  };

  async function generate() {
    setBusy(true); setMsg("");
    try {
      const r = await api<{ version_id: string }>(`/tenants/${tenantId}/teams/${teamId}/schedules/generate`,
        { method: "POST", body: JSON.stringify({ month }) });
      await versions.reload();
      setVersionId(r.version_id);
    } catch (e) { setMsg(errMsg(e)); } finally { setBusy(false); }
  }

  if (org.error) return <Alert>{org.error}</Alert>;
  if (!org.data) return <p className="muted">Carregando…</p>;
  if (!org.data.teams.length) return <div className="card muted">Nenhuma equipe disponível. Importe colaboradores com a coluna “equipe”.</div>;

  return (
    <>
      <div className="card">
        <div className="row">
          <label className="field" style={{ margin: 0, flex: "2 1 240px" }}>
            <span className="lbl">Equipe</span>
            <select className="input" value={teamId} onChange={(e) => { setTeamId(e.target.value); setVersionId(null); }}>
              {org.data.teams.map((t) => <option key={t.id} value={t.id}>{teamLabel(t)} ({t.employees})</option>)}
            </select>
          </label>
          <label className="field" style={{ margin: 0, flex: "1 1 140px" }}>
            <span className="lbl">Mês</span>
            <input className="input" type="month" value={month} onChange={(e) => { setMonth(e.target.value); setVersionId(null); }} />
          </label>
          <div className="row" style={{ alignSelf: "flex-end" }}>
            <button className="btn" onClick={generate} disabled={busy || !teamId}>
              {busy ? "Calculando a escala…" : "Gerar escala 5x2"}
            </button>
            <button className="btn ghost" onClick={() => setRules(true)} disabled={!teamId}>Regras da equipe</button>
          </div>
        </div>
        <Alert>{msg}</Alert>
        {versions.data && versions.data.length > 0 && (
          <div className="chips" style={{ marginTop: 14 }}>
            {versions.data.map((v) => (
              <button key={v.id} className={`chip ${versionId === v.id ? "on" : ""}`} onClick={() => setVersionId(v.id)}>
                v{v.version_no} · {STATUS[v.status]?.[0] ?? v.status}
                <small> {SOURCE[v.source] ?? v.source}{v.total_deficit ? ` · ${v.total_deficit} faltas` : ""}</small>
              </button>
            ))}
          </div>
        )}
        {versions.data && versions.data.length === 0 && (
          <p className="muted" style={{ marginTop: 12 }}>Nenhuma escala neste mês. Gere a primeira versão.</p>
        )}
      </div>
      {versionId && (
        <VersionView key={versionId} tenantId={tenantId} versionId={versionId}
          onChanged={(id) => { versions.reload(); if (id) setVersionId(id); }} />
      )}
      {rules && teamId && <TeamRules tenantId={tenantId} teamId={teamId} onClose={() => setRules(false)} />}
    </>
  );
}

const NEXT: Record<Cell["kind"], Cell["kind"]> = { work: "off", off: "work", absence: "absence" };

function VersionView({ tenantId, versionId, onChanged }:
  { tenantId: string; versionId: string; onChanged: (newId?: string) => void }) {
  const g = useApi<Grid>(`/tenants/${tenantId}/versions/${versionId}`);
  // Sem o marketplace ativado, a escala não mostra nenhuma chamada para ele (produtos separados).
  const mk = useApi<{ active: boolean }>(`/tenants/${tenantId}/marketplace`);
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [peaks, setPeaks] = useState(false);
  const grid = g.data;
  const draft = grid?.version.status === "draft";
  const errors = useMemo(() => grid?.conflicts.filter((c) => c.severity === "error") ?? [], [grid]);

  async function act(fn: () => Promise<void>) {
    setBusy(true); setMsg(null);
    try { await fn(); } catch (e) { setMsg({ kind: "err", text: errMsg(e) }); } finally { setBusy(false); }
  }

  const toggle = (empId: string, date: string, cell?: Cell) => draft && !busy && act(async () => {
    const kind = NEXT[cell?.kind ?? "off"];
    if (kind === cell?.kind) return;
    g.setData(await api<Grid>(`/tenants/${tenantId}/versions/${versionId}/assignments`,
      { method: "PATCH", body: JSON.stringify([{ employee_id: empId, work_date: date, kind }]) }));
  });

  const publish = () => act(async () => {
    const r = await api<{ warnings: Conflict[] }>(`/tenants/${tenantId}/versions/${versionId}/publish`, { method: "POST" });
    setMsg({ kind: "ok", text: `Escala publicada. A equipe já vê no app${r.warnings.length ? ` (${r.warnings.length} avisos)` : ""}.` });
    await g.reload(); onChanged();
  });
  const discard = () => act(async () => {
    await api(`/tenants/${tenantId}/versions/${versionId}/discard`, { method: "POST" });
    onChanged(); await g.reload();
  });
  const duplicate = () => act(async () => {
    const r = await api<{ version_id: string }>(`/tenants/${tenantId}/versions/${versionId}/duplicate`, { method: "POST" });
    onChanged(r.version_id);
  });
  const gaps = () => act(async () => {
    const r = await api<{ created: { date: string; slots: number }[]; blocked: { message: string }[] }>(
      `/tenants/${tenantId}/versions/${versionId}/opportunities`, { method: "POST", body: "{}" });
    const parts = [];
    if (r.created.length) parts.push(`${r.created.length} rascunho(s) de vaga criado(s) em Vagas (${
      [...new Set(r.created.map((c) => fmtDate(c.date)))].join(", ")}). Nada foi publicado: revise e publique cada um.`);
    if (r.blocked.length) parts.push(`${r.blocked.length} lacuna(s) não foram ao marketplace: ${r.blocked.map((b) => b.message).join(" ")}`);
    setMsg({ kind: r.blocked.length && !r.created.length ? "err" : "ok",
      text: parts.join(" ") || "Não há turnos sem cobertura em datas futuras." });
  });

  if (g.error) return <Alert>{g.error}</Alert>;
  if (!grid) return <p className="muted" style={{ marginTop: 14 }}>Carregando escala…</p>;
  const deficit = grid.days.reduce((s, d) => s + d.deficit, 0);
  const byKind = Object.fromEntries(KINDS.map((k) => [k, grid.days.reduce((s, d) => s + (d.gap?.[k] ?? 0), 0)])) as
    Record<GapKind, number>;

  return (
    <div className="card">
      <div className="row" style={{ marginBottom: 10 }}>
        <h2 style={{ flex: 1 }}>
          {grid.version.team_name} · v{grid.version.version_no}{" "}
          <span className={`tag ${STATUS[grid.version.status]?.[1]}`}>{STATUS[grid.version.status]?.[0]}</span>
        </h2>
        {draft && <button className="btn" onClick={publish} disabled={busy || errors.length > 0}>Publicar</button>}
        {draft && <button className="btn ghost" onClick={discard} disabled={busy}>Descartar</button>}
        {!draft && <button className="btn ghost" onClick={duplicate} disabled={busy}>Criar nova versão</button>}
        <button className="btn ghost" onClick={() => setPeaks(true)} disabled={busy}>Dias de pico</button>
        {deficit > 0 && mk.data?.active && <button className="btn ghost" onClick={gaps} disabled={busy}>Levar lacunas ao marketplace</button>}
      </div>
      <p className="muted small">
        {grid.version.notes ? `${grid.version.notes} · ` : ""}
        {grid.shift ? `Turno ${grid.shift.start}–${grid.shift.end} · ` : ""}
        {deficit ? `${deficit} turnos sem cobertura no mês (${gapText(byKind)})` : "Cobertura completa"}
        {grid.version.status === "published" ? ` · ${grid.acknowledged} colaboradores deram ciência` : ""}
        {draft ? " · Clique num dia para alternar trabalho/folga." : ""}
      </p>
      {msg && <div style={{ marginTop: 10 }}><Alert kind={msg.kind}>{msg.text}</Alert></div>}

      <div className="scroll" style={{ marginTop: 12 }}>
        <table className="grid">
          <thead>
            <tr>
              <th className="name">Colaborador</th>
              {grid.days.map((d) => (
                <th key={d.date} className={weekday(d.date) === "Dom" ? "sun" : ""}
                  title={d.peak ? `Pico: +${d.peak.extra} (${d.peak.reason})` : undefined}>
                  <small>{weekday(d.date)}</small>{d.date.slice(8)}{d.peak ? "▲" : ""}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {grid.employees.map((e) => (
              <tr key={e.id}>
                <td className="name">{e.name}</td>
                {grid.days.map((d) => {
                  const c = e.days[d.date];
                  const k = c?.kind ?? "off";
                  return (
                    <td key={d.date}>
                      <button className={`cell ${k}`} disabled={!draft || k === "absence"}
                        title={k === "work" ? `${c?.start}–${c?.end}` : k === "absence" ? "Ausência" : "Folga"}
                        aria-label={`${e.name} ${fmtDate(d.date)}: ${k === "work" ? "trabalho" : k === "absence" ? "ausência" : "folga"}`}
                        onClick={() => toggle(e.id, d.date, c)}>
                        {k === "work" ? "T" : k === "absence" ? "A" : "F"}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
            <tr className="cov">
              <td className="name">Na loja / mínimo</td>
              {grid.days.map((d) => (
                <td key={d.date} className={d.deficit ? "bad" : ""}
                  title={`${d.have} de ${d.need}${d.deficit ? ` · falta: ${gapText(d.gap)}` : ""}`}>
                  {d.have}/{d.need}
                </td>
              ))}
            </tr>
            {deficit > 0 && (
              <tr className="cov">
                <td className="name">Tipo da lacuna</td>
                {grid.days.map((d) => (
                  <td key={d.date} title={gapText(d.gap)}>
                    {KINDS.filter((k) => (d.gap?.[k] ?? 0) > 0).map((k) => GAP_KIND[k].short).join("+")}
                  </td>
                ))}
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="legend small muted"><span className="cell work">T</span> trabalho <span className="cell off">F</span> folga <span className="cell absence">A</span> férias/afastamento
        {deficit > 0 && <> · Lacuna: <b>I</b> imprevista, <b>P</b> pico, <b>E</b> estrutural{mk.data?.active ? " (vai ao marketplace por no máximo 3 semanas seguidas no mesmo dia da semana)" : ""}</>}
        {grid.days.some((d) => d.peak) && <> · ▲ dia de pico</>}</p>
      {peaks && <PeakDays tenantId={tenantId} teamId={grid.version.team_id} start={grid.version.period_start}
        end={grid.version.period_end} onClose={() => { setPeaks(false); g.reload(); }} />}

      {grid.conflicts.length > 0 && (
        <details open={errors.length > 0} style={{ marginTop: 12 }}>
          <summary><b>{errors.length} conflitos</b> e {grid.conflicts.length - errors.length} avisos</summary>
          <ul className="err-list">
            {grid.conflicts.map((c, i) => (
              <li key={i}><span className={`tag ${c.severity === "error" ? "bad" : "warn"}`}>{c.severity === "error" ? "Erro" : "Aviso"}</span>{" "}
                {[c.employee, c.date && fmtDate(c.date)].filter(Boolean).join(" · ")} — {c.message}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

type Peak = { peak_date: string; extra_staff: number; reason: string };

function PeakDays({ tenantId, teamId, start, end, onClose }:
  { tenantId: string; teamId: string; start: string; end: string; onClose: () => void }) {
  const base = `/tenants/${tenantId}/teams/${teamId}/peaks`;
  const list = useApi<Peak[]>(`${base}?start=${start}&end=${end}`);
  const [form, setForm] = useState({ peak_date: "", extra_staff: 1, reason: "" });
  const [msg, setMsg] = useState("");

  async function run(fn: () => Promise<unknown>) {
    setMsg("");
    try { await fn(); await list.reload(); } catch (e) { setMsg(errMsg(e)); }
  }
  const add = () => run(async () => {
    await api(base, { method: "PUT", body: JSON.stringify(form) });
    setForm({ peak_date: "", extra_staff: 1, reason: "" });
  });

  return (
    <Modal title="Dias de pico" onClose={onClose}>
      <p className="muted small">
        Data comemorativa, evento, inventário: dias em que a loja precisa de mais gente que o normal. O pico soma
        pessoas ao mínimo daquele dia, e o que faltar nele é lacuna de pico, não estrutural. Pico repetido no mesmo
        dia da semana por 4 semanas seguidas deixa de ser pico.
      </p>
      {list.data?.length ? (
        <ul className="err-list">
          {list.data.map((p) => (
            <li key={p.peak_date} className="row">
              <span style={{ flex: 1 }}><b>{fmtDate(p.peak_date)}</b> · +{p.extra_staff} · {p.reason}</span>
              <button className="btn ghost sm" onClick={() => run(() => api(`${base}/${p.peak_date}`, { method: "DELETE" }))}>
                Remover</button>
            </li>
          ))}
        </ul>
      ) : <p className="muted small">Nenhum dia de pico neste período.</p>}
      <div className="row" style={{ marginTop: 10 }}>
        <input className="input" type="date" min={start} max={end} value={form.peak_date} aria-label="Dia"
          onChange={(e) => setForm({ ...form, peak_date: e.target.value })} />
        <input className="input" style={{ maxWidth: 90 }} type="number" min={1} value={form.extra_staff}
          aria-label="Pessoas a mais" onChange={(e) => setForm({ ...form, extra_staff: +e.target.value })} />
        <input className="input" style={{ flex: 2 }} placeholder="Motivo (ex.: Dia das Mães)" value={form.reason}
          onChange={(e) => setForm({ ...form, reason: e.target.value })} />
        <button className="btn sm" onClick={add} disabled={!form.peak_date || form.reason.trim().length < 3}>Adicionar</button>
      </div>
      <p className="muted small">Para a escala considerar o pico ao distribuir as folgas, gere a escala de novo depois de cadastrar.</p>
      <Alert>{msg}</Alert>
    </Modal>
  );
}

function TeamRules({ tenantId, teamId, onClose }: { tenantId: string; teamId: string; onClose: () => void }) {
  const s = useApi<Settings>(`/tenants/${tenantId}/teams/${teamId}/settings`);
  const shifts = useApi<{ id: string; name: string; start_time: string; end_time: string }[]>(`/tenants/${tenantId}/shifts`);
  const areas = useApi<{ id: number; name: string }[]>(`/areas`);
  const [form, setForm] = useState<Settings | null>(null);
  const [msg, setMsg] = useState("");
  const [newShift, setNewShift] = useState({ name: "", start_time: "09:00", end_time: "18:00" });
  useEffect(() => { if (s.data) setForm(s.data); }, [s.data]);

  async function save() {
    setMsg("");
    try {
      await api(`/tenants/${tenantId}/teams/${teamId}/settings`, { method: "PUT", body: JSON.stringify(form) });
      onClose();
    } catch (e) { setMsg(errMsg(e)); }
  }
  async function addShift() {
    try {
      const r = await api<{ id: string }>(`/tenants/${tenantId}/shifts`, { method: "POST", body: JSON.stringify(newShift) });
      await shifts.reload();
      setForm((f) => f && { ...f, default_shift_id: r.id });
      setNewShift({ name: "", start_time: "09:00", end_time: "18:00" });
    } catch (e) { setMsg(errMsg(e)); }
  }

  return (
    <Modal title="Regras da equipe" onClose={onClose} wide>
      {!form ? <p className="muted">Carregando…</p> : (
        <>
          <div className="two">
            <label className="field"><span className="lbl">Turno padrão</span>
              <select className="input" value={form.default_shift_id ?? ""}
                onChange={(e) => setForm({ ...form, default_shift_id: e.target.value || null })}>
                <option value="">Escolha</option>
                {shifts.data?.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.start_time}–{x.end_time})</option>)}
              </select>
            </label>
            <label className="field"><span className="lbl">Domingo de folga a cada (semanas)</span>
              <input className="input" type="number" min={1} max={7} value={form.sunday_off_every_weeks}
                onChange={(e) => setForm({ ...form, sunday_off_every_weeks: +e.target.value })} />
            </label>
          </div>
          <details style={{ marginBottom: 12 }}>
            <summary className="small">Cadastrar outro turno</summary>
            <div className="row" style={{ marginTop: 8 }}>
              <input className="input" style={{ flex: 2 }} placeholder="Nome (ex.: Abertura)" value={newShift.name}
                onChange={(e) => setNewShift({ ...newShift, name: e.target.value })} />
              <input className="input" style={{ flex: 1 }} type="time" value={newShift.start_time}
                onChange={(e) => setNewShift({ ...newShift, start_time: e.target.value })} aria-label="Início" />
              <input className="input" style={{ flex: 1 }} type="time" value={newShift.end_time}
                onChange={(e) => setNewShift({ ...newShift, end_time: e.target.value })} aria-label="Fim" />
              <button className="btn ghost sm" onClick={addShift} disabled={newShift.name.length < 2}>Adicionar</button>
            </div>
          </details>
          <span className="lbl">Mínimo de pessoas por dia</span>
          <div className="week">
            {WD.map((d, i) => (
              <label key={d}><small>{d}</small>
                <input className="input" type="number" min={0} value={form.coverage[i] ?? 0}
                  onChange={(e) => setForm({ ...form, coverage: { ...form.coverage, [i]: +e.target.value } })} />
              </label>
            ))}
          </div>
          <div className="two" style={{ marginTop: 14 }}>
            <label className="field"><span className="lbl">Área das vagas (marketplace)</span>
              <select className="input" value={form.marketplace_area_id ?? ""}
                onChange={(e) => setForm({ ...form, marketplace_area_id: e.target.value ? +e.target.value : null })}>
                <option value="">Escolha</option>
                {areas.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select>
            </label>
            <label className="field"><span className="lbl">Diária oferecida (R$)</span>
              <input className="input" type="number" min={0} step="5" value={form.marketplace_daily_rate ?? ""}
                onChange={(e) => setForm({ ...form, marketplace_daily_rate: e.target.value ? +e.target.value : null })} />
            </label>
          </div>
          <p className="muted small">5 dias de trabalho por semana e no máximo {form.max_consecutive_days} dias seguidos (CLT).</p>
          <Alert>{msg}</Alert>
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 10 }}>
            <button className="btn ghost" onClick={onClose}>Cancelar</button>
            <button className="btn" onClick={save}>Salvar regras</button>
          </div>
        </>
      )}
    </Modal>
  );
}

/** Escala publicada do próprio colaborador (pode ter vínculo em mais de uma empresa). */
export function MySchedule() {
  const s = useApi<{ days: { date: string; company: string; kind: string; start: string | null; end: string | null; note: string | null }[];
    pending_acknowledgement: { tenant_id: string; version_id: string }[] }>("/me/schedule");
  const [msg, setMsg] = useState("");
  async function ack() {
    try {
      for (const p of s.data?.pending_acknowledgement ?? [])
        await api(`/me/schedule/${p.tenant_id}/${p.version_id}/acknowledge`, { method: "POST" });
      setMsg("Ciência registrada. Obrigado!");
      s.reload();
    } catch (e) { setMsg(errMsg(e)); }
  }
  if (s.error) return <Alert>{s.error}</Alert>;
  if (!s.data) return <p className="muted">Carregando…</p>;
  if (!s.data.days.length) return <div className="card muted">Quando o seu gerente publicar a escala, ela aparece aqui.</div>;
  return (
    <div className="card">
      {s.data.pending_acknowledgement.length > 0 && (
        <div className="alert info row">
          <span style={{ flex: 1 }}>Sua escala foi publicada. Confira e confirme que está ciente.</span>
          <button className="btn sm" onClick={ack}>Estou ciente</button>
        </div>
      )}
      <Alert kind="ok">{msg}</Alert>
      <ul className="days">
        {s.data.days.map((d) => (
          <li key={d.date + d.company} className={d.kind}>
            <b>{weekday(d.date)} {fmtDate(d.date)}</b>
            <span>{d.kind === "work" ? `${d.start}–${d.end}` : d.kind === "absence" ? "Férias/afastamento" : "Folga"}</span>
            <small className="muted">{d.note ?? d.company}</small>
          </li>
        ))}
      </ul>
    </div>
  );
}
