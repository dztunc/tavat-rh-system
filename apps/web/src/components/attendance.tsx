"use client";

// Ponto dos colaboradores: controle de presença ligado à escala publicada. Não é ponto oficial (REP-P):
// a empresa segue com o ponto dela. O colaborador marca no app; o gerente compara com a escala.
import { useState } from "react";
import { api, getSession } from "@/lib/api";
import { Alert, errMsg, fmtDate, Modal, useApi, weekday } from "./ui";

type PunchRow = { id: string; kind: string; at: string; source: string; status: string; receipt: string };
type DayRow = { date: string; planned_kind: string | null; planned_start: string | null; planned_end: string | null;
  planned_min: number; first_in: string | null; last_out: string | null; break_min: number; worked_min: number;
  late_min: number; early_min: number; extra_min: number; pending: number; status: string; status_label: string;
  punches: PunchRow[] };
type Totals = { planned_min: number; worked_min: number; late_min: number; early_min: number; extra_min: number;
  absent_days: number; worked_days: number; pending: number };
type Mine = { tenant_id: string; company: string; radius_m: number; today: DayRow; next: string[];
  punches: { id: string; kind: string; kind_label: string; at: string; status: string; reason: string | null;
    receipt: string; distance_m: number | null; source: string; superseded: boolean }[];
  adjustments: { id: string; date: string; kind_label: string; at: string; reason: string; status: string; note: string | null }[] };
type Mirror = { month: string; days: DayRow[]; totals: Totals; signed_at: string | null; changed_since_signature: boolean; notice: string };
type Receipt = { code: string; company: string; employee: string; branch: string | null; date: string; time: string };

export const KIND: Record<string, string> = { in: "Entrada", break_start: "Saída para o intervalo", break_end: "Volta do intervalo", out: "Saída" };
const ST_TAG: Record<string, string> = { ok: "ok", late: "warn", early: "warn", extra: "acc", absent: "bad", missing: "warn",
  incomplete: "warn", unplanned: "acc", off: "", absence: "", pending: "warn", none: "" };
export const hmin = (m: number) => `${Math.floor(m / 60)}h${String(m % 60).padStart(2, "0")}`;
const thisMonth = () => new Date().toLocaleDateString("sv-SE").slice(0, 7);
const NOTICE = "Controle de presença da empresa. Não substitui o registro de ponto oficial.";

/* ================================================================ colaborador */
/** Lista de empresas com o ponto ligado; vazia quando nenhuma ligou. */
export function useMyAttendance() {
  return useApi<Mine[]>("/me/attendance");
}

export function MyAttendance({ data, reload }: { data: Mine[]; reload: () => void }) {
  return <>{data.map((m) => <AttendanceCard key={m.tenant_id} m={m} reload={reload} multi={data.length > 1} />)}</>;
}

function AttendanceCard({ m, reload, multi }: { m: Mine; reload: () => void; multi: boolean }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [receipt, setReceipt] = useState<(Receipt & { kind: string; status: string; reason: string | null }) | null>(null);
  const [fix, setFix] = useState(false);
  const [mirror, setMirror] = useState(false);
  const t = m.today;

  function mark(kind: string) {
    setBusy(kind); setErr("");
    const send = async (coords?: GeolocationCoordinates) => {
      try {
        const r = await api<{ kind_label: string; status: string; reason: string | null; receipt: Receipt }>(
          `/me/attendance/${m.tenant_id}/punch`, { method: "POST", body: JSON.stringify({ kind,
            lat: coords?.latitude, lng: coords?.longitude, accuracy: coords ? Math.round(coords.accuracy) : undefined }) });
        setReceipt({ ...r.receipt, kind: r.kind_label, status: r.status, reason: r.reason });
        reload();
      } catch (e) { setErr(errMsg(e)); } finally { setBusy(""); }
    };
    if (!navigator.geolocation) return send();
    navigator.geolocation.getCurrentPosition((p) => send(p.coords), () => send(), { enableHighAccuracy: true, timeout: 15000 });
  }

  return (
    <section className="card" style={{ marginBottom: 14 }}>
      {multi && <h3 style={{ marginTop: 0 }}>{m.company}</h3>}
      <div className="row" style={{ alignItems: "baseline" }}>
        <b style={{ fontSize: "1.1em" }}>Hoje</b>
        <span className="muted">{t.planned_kind === "work" ? `escala ${t.planned_start}–${t.planned_end}`
          : t.planned_kind === "off" ? "folga na escala" : t.planned_kind === "absence" ? "ausência registrada" : "sem escala publicada"}</span>
        <span style={{ flex: 1 }} />
        {t.status !== "none" && <span className={`tag ${ST_TAG[t.status] ?? ""}`}>{t.status_label}</span>}
      </div>
      <div className="row" style={{ margin: "14px 0", flexWrap: "wrap" }}>
        {m.next.map((k) => (
          <button key={k} className={`btn${k === "out" || k === "break_start" ? " ghost" : ""}`} disabled={!!busy} onClick={() => mark(k)}>
            {busy === k ? "Registrando…" : KIND[k]}
          </button>
        ))}
      </div>
      <Alert>{err}</Alert>
      {receipt && (
        <div className={`alert ${receipt.status === "pending" ? "info" : "ok"}`} role="status">
          <b>{receipt.kind} às {receipt.time}</b> · {receipt.branch ?? receipt.company} · comprovante <b>{receipt.code}</b>
          {receipt.status === "pending" && <div className="small">Ficou para o gerente aprovar: {receipt.reason}. Dentro de {m.radius_m} m da unidade, vale na hora.</div>}
        </div>
      )}
      {m.punches.length > 0 && (
        <table className="tbl" style={{ marginTop: 8 }}>
          <thead><tr><th>Marcação</th><th>Hora</th><th>Comprovante</th><th /></tr></thead>
          <tbody>
            {m.punches.map((p) => (
              <tr key={p.id} className={p.superseded ? "muted" : ""}>
                <td>{p.kind_label}{p.source === "adjustment" && " (ajuste)"}</td>
                <td>{p.superseded ? <s>{p.at}</s> : p.at}</td>
                <td><code>{p.receipt}</code></td>
                <td>{p.superseded ? <span className="tag">Corrigida</span>
                  : p.status === "pending" ? <span className="tag warn" title={p.reason ?? ""}>Aguardando o gerente</span>
                  : p.status === "rejected" ? <span className="tag bad">Recusada</span> : null}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="row" style={{ marginTop: 12, flexWrap: "wrap" }}>
        <button className="btn ghost sm" onClick={() => setFix(true)}>Pedir correção</button>
        <button className="btn ghost sm" onClick={() => setMirror(true)}>Espelho do mês</button>
      </div>
      {m.adjustments.length > 0 && (
        <ul className="small" style={{ marginTop: 10, paddingLeft: 18 }}>
          {m.adjustments.map((a) => (
            <li key={a.id}>{fmtDate(a.date)} · {a.kind_label} às {a.at}: {a.status === "pending" ? "aguardando o gerente"
              : a.status === "approved" ? "aprovado" : "recusado"}{a.note ? ` (${a.note})` : ""}</li>
          ))}
        </ul>
      )}
      <p className="muted small" style={{ marginTop: 10 }}>{NOTICE} A hora vale a do servidor, não a do celular. Só a
        distância até a unidade é guardada, nunca a sua localização.</p>
      {fix && <FixForm m={m} onClose={(ok) => { setFix(false); if (ok) reload(); }} />}
      {mirror && <MirrorModal path={`/me/attendance/${m.tenant_id}/mirror`} signPath={`/me/attendance/${m.tenant_id}/mirror/sign`}
        title={`Espelho de ponto · ${m.company}`} onClose={() => setMirror(false)} />}
    </section>
  );
}

function FixForm({ m, onClose }: { m: Mine; onClose: (ok?: boolean) => void }) {
  const today = new Date().toLocaleDateString("sv-SE");
  const [f, setF] = useState({ work_date: today, kind: "in", time: "08:00", reason: "", punch_id: "" });
  const [err, setErr] = useState("");
  async function send() {
    setErr("");
    try {
      await api(`/me/attendance/${m.tenant_id}/adjustments`, { method: "POST", body: JSON.stringify({
        ...f, punch_id: f.punch_id || null }) });
      onClose(true);
    } catch (e) { setErr(errMsg(e)); }
  }
  const todays = m.punches.filter((p) => !p.superseded);
  return (
    <Modal title="Pedir correção do ponto" onClose={() => onClose()}>
      <p className="muted small" style={{ marginBottom: 12 }}>O gerente aprova ou recusa. A marcação original nunca é apagada: a correção fica ao lado dela.</p>
      <div className="two">
        <label className="field"><span className="lbl">Dia</span>
          <input className="input" type="date" max={today} value={f.work_date} onChange={(e) => setF({ ...f, work_date: e.target.value, punch_id: "" })} /></label>
        <label className="field"><span className="lbl">Horário certo</span>
          <input className="input" type="time" value={f.time} onChange={(e) => setF({ ...f, time: e.target.value })} /></label>
      </div>
      <label className="field"><span className="lbl">Marcação</span>
        <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          {Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select></label>
      {f.work_date === today && todays.length > 0 && (
        <label className="field"><span className="lbl">Corrige qual marcação de hoje? (opcional)</span>
          <select className="input" value={f.punch_id} onChange={(e) => setF({ ...f, punch_id: e.target.value })}>
            <option value="">Nenhuma: faltou marcar</option>
            {todays.map((p) => <option key={p.id} value={p.id}>{p.kind_label} às {p.at}</option>)}
          </select></label>
      )}
      <label className="field"><span className="lbl">Motivo</span>
        <input className="input" maxLength={300} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })}
          placeholder="Ex.: esqueci de marcar na chegada" /></label>
      <Alert>{err}</Alert>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button className="btn" disabled={f.reason.trim().length < 5} onClick={send}>Enviar ao gerente</button>
      </div>
    </Modal>
  );
}

/** Espelho do mês, para o colaborador (com assinatura) e para o gerente (só leitura). */
export function MirrorModal({ path, signPath, title, onClose }: { path: string; signPath?: string; title: string; onClose: () => void }) {
  const [month, setMonth] = useState(thisMonth());
  const d = useApi<Mirror>(`${path}?month=${month}`);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  async function sign() {
    setMsg(null);
    try { await api(signPath!, { method: "POST", body: JSON.stringify({ month }) }); setMsg({ kind: "ok", text: "Espelho assinado." }); d.reload(); }
    catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }
  const rows = d.data?.days.filter((x) => x.planned_kind || x.punches.length) ?? [];
  return (
    <Modal title={title} onClose={onClose} wide>
      <div className="row">
        <input className="input" type="month" style={{ width: "auto" }} value={month} max={thisMonth()} onChange={(e) => setMonth(e.target.value)} />
        <span style={{ flex: 1 }} />
        {d.data && (d.data.signed_at
          ? <span className={`tag ${d.data.changed_since_signature ? "warn" : "ok"}`}>
              {d.data.changed_since_signature ? "Mudou depois da assinatura" : `Assinado em ${new Date(d.data.signed_at).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}`}</span>
          : <span className="tag">Não assinado</span>)}
      </div>
      {!d.data ? <p className="muted">{d.error || "Carregando…"}</p> : (
        <>
          <div className="row small" style={{ margin: "10px 0", flexWrap: "wrap", gap: 16 }}>
            <span>Previsto <b>{hmin(d.data.totals.planned_min)}</b></span>
            <span>Realizado <b>{hmin(d.data.totals.worked_min)}</b></span>
            <span>Atrasos <b>{hmin(d.data.totals.late_min)}</b></span>
            <span>A mais <b>{hmin(d.data.totals.extra_min)}</b></span>
            <span>Faltas <b>{d.data.totals.absent_days}</b></span>
          </div>
          <div className="scroll">
            <table className="tbl">
              <thead><tr><th>Dia</th><th>Escala</th><th>Entrada</th><th>Saída</th><th>Intervalo</th><th>Realizado</th><th>Situação</th></tr></thead>
              <tbody>
                {rows.map((x) => (
                  <tr key={x.date}>
                    <td>{weekday(x.date)} {fmtDate(x.date)}</td>
                    <td>{x.planned_kind === "work" ? `${x.planned_start}–${x.planned_end}` : x.planned_kind === "off" ? "Folga" : x.planned_kind === "absence" ? "Ausência" : "—"}</td>
                    <td>{x.first_in ?? "—"}</td><td>{x.last_out ?? "—"}</td>
                    <td>{x.break_min ? hmin(x.break_min) : "—"}</td><td>{x.worked_min ? hmin(x.worked_min) : "—"}</td>
                    <td><span className={`tag ${ST_TAG[x.status] ?? ""}`}>{x.status_label}</span></td>
                  </tr>
                ))}
                {!rows.length && <tr><td colSpan={7} className="muted">Nada neste mês.</td></tr>}
              </tbody>
            </table>
          </div>
          <p className="muted small">{d.data.notice}</p>
          {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
          {signPath && (!d.data.signed_at || d.data.changed_since_signature) && rows.length > 0 && (
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="btn" onClick={sign}>Conferi e assino</button>
            </div>
          )}
        </>
      )}
    </Modal>
  );
}

/* ================================================================ empresa */
type Report = { enabled: boolean; tolerance_min: number; can_register_absence: boolean; counts: Record<string, number>;
  employees: { employee_id: string; name: string; team: string | null; days: DayRow[]; totals: Totals }[] };
type Pending = { punches: { id: string; date: string; name: string; kind_label: string; at: string; branch: string | null; reason: string | null; distance_m: number | null }[];
  adjustments: { id: string; date: string; name: string; kind_label: string; at: string; original_at: string | null; reason: string }[] };

const iso = (d: Date) => d.toLocaleDateString("sv-SE");
function range(k: "today" | "yesterday" | "week"): [string, string] {
  const d = new Date();
  if (k === "yesterday") { d.setDate(d.getDate() - 1); return [iso(d), iso(d)]; }
  if (k === "week") { const e = iso(d); d.setDate(d.getDate() - 6); return [iso(d), e]; }
  return [iso(d), iso(d)];
}

export function CompanyAttendance({ tenantId, canConfigure }: { tenantId: string; canConfigure: boolean }) {
  const cfg = useApi<{ enabled: boolean; radius_m: number; tolerance_min: number; branches: number; branches_located: number }>(
    `/tenants/${tenantId}/attendance/settings`);
  const org = useApi<{ teams: { id: string; name: string }[] }>(`/tenants/${tenantId}/org`);
  const [period, setPeriod] = useState<"today" | "yesterday" | "week">("today");
  const [team, setTeam] = useState("");
  const [start, end] = range(period);
  const rep = useApi<Report>(`/tenants/${tenantId}/attendance/report?start=${start}&end=${end}${team ? `&team_id=${team}` : ""}`);
  const pend = useApi<Pending>(`/tenants/${tenantId}/attendance/pending`);
  const [open, setOpen] = useState<Report["employees"][number] | null>(null);
  const [mirror, setMirror] = useState<{ id: string; name: string } | null>(null);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [setup, setSetup] = useState(false);
  const [month, setMonth] = useState(thisMonth());

  async function decide(kind: "punches" | "adjustments", id: string, approve: boolean) {
    setMsg(null);
    try {
      await api(`/tenants/${tenantId}/attendance/${kind}/${id}/decide`, { method: "POST", body: JSON.stringify({ approve }) });
      pend.reload(); rep.reload();
    } catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }
  async function exportCsv() {
    setMsg(null);
    const r = await fetch(`/api/tenants/${tenantId}/attendance/export.csv?month=${month}${team ? `&team_id=${team}` : ""}`,
      { headers: { Authorization: `Bearer ${getSession()?.access_token ?? ""}` } });
    if (!r.ok) return setMsg({ kind: "err", text: "Não foi possível exportar." });
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a"); a.href = url; a.download = `ponto-${month}.csv`; a.click();
    URL.revokeObjectURL(url);
  }

  if (!cfg.data) return <p className="muted">{cfg.error || "Carregando…"}</p>;
  if (!cfg.data.enabled) return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>O ponto está desligado</h3>
      <p>Com o ponto ligado, o colaborador marca entrada, intervalo e saída no app, a até {cfg.data.radius_m} m da unidade,
        e você compara o realizado com a escala publicada: atrasos, saídas antecipadas, faltas e tempo a mais.</p>
      <p className="muted small">{NOTICE} {cfg.data.branches_located} de {cfg.data.branches} unidades têm endereço no mapa;
        nas outras, a marcação vale sem conferir a distância.</p>
      {canConfigure ? <button className="btn" onClick={() => setSetup(true)}>Ligar o ponto</button>
        : <p className="muted small">Peça ao RH ou ao administrador para ligar.</p>}
      {setup && <SetupModal tenantId={tenantId} cur={cfg.data} onClose={() => { setSetup(false); cfg.reload(); rep.reload(); }} />}
    </div>
  );

  const c = rep.data?.counts ?? {};
  const pendingN = (pend.data?.punches.length ?? 0) + (pend.data?.adjustments.length ?? 0);
  return (
    <>
      <div className="row" style={{ marginBottom: 12, flexWrap: "wrap" }}>
        {(["today", "yesterday", "week"] as const).map((k) => (
          <button key={k} className={`chip${period === k ? " on" : ""}`} onClick={() => setPeriod(k)}>
            {k === "today" ? "Hoje" : k === "yesterday" ? "Ontem" : "Últimos 7 dias"}</button>))}
        <select className="input sm" style={{ width: "auto" }} value={team} onChange={(e) => setTeam(e.target.value)} aria-label="Equipe">
          <option value="">Todas as equipes</option>
          {org.data?.teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
        <span style={{ flex: 1 }} />
        {canConfigure && <>
          <input className="input sm" type="month" style={{ width: "auto" }} value={month} max={thisMonth()} onChange={(e) => setMonth(e.target.value)} aria-label="Mês da exportação" />
          <button className="btn ghost sm" onClick={exportCsv}>Exportar para a folha</button>
          <button className="btn ghost sm" onClick={() => setSetup(true)}>Configurar</button>
        </>}
      </div>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <div className="row small" style={{ gap: 16, flexWrap: "wrap", marginBottom: 12 }}>
        <span><b>{c.ok ?? 0}</b> no horário</span><span><b>{c.late ?? 0}</b> com atraso</span>
        <span><b>{c.early ?? 0}</b> saídas antecipadas</span><span><b>{c.absent ?? 0}</b> faltas sem marcação</span>
        <span><b>{(c.missing ?? 0) + (c.incomplete ?? 0)}</b> sem marcação ou sem saída</span><span><b>{c.extra ?? 0}</b> com tempo a mais</span>
      </div>

      {pendingN > 0 && pend.data && (
        <div className="card" style={{ marginBottom: 12 }}>
          <h3 style={{ marginTop: 0 }}>Para aprovar ({pendingN})</h3>
          <ul className="people">
            {pend.data.punches.map((p) => (
              <li key={p.id}>
                <div style={{ flex: 1 }}><b>{p.name}</b> · {p.kind_label} em {fmtDate(p.date)} às {p.at}
                  <div className="small muted">{p.reason}{p.distance_m != null ? ` (${p.distance_m.toLocaleString("pt-BR")} m de ${p.branch})` : ""}</div></div>
                <button className="btn sm" onClick={() => decide("punches", p.id, true)}>Aprovar</button>
                <button className="btn ghost sm" onClick={() => decide("punches", p.id, false)}>Recusar</button>
              </li>
            ))}
            {pend.data.adjustments.map((a) => (
              <li key={a.id}>
                <div style={{ flex: 1 }}><b>{a.name}</b> · ajuste: {a.kind_label} em {fmtDate(a.date)} às {a.at}
                  {a.original_at && <span className="muted"> (marcou {a.original_at})</span>}
                  <div className="small muted">“{a.reason}”</div></div>
                <button className="btn sm" onClick={() => decide("adjustments", a.id, true)}>Aprovar</button>
                <button className="btn ghost sm" onClick={() => decide("adjustments", a.id, false)}>Recusar</button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="card scroll">
        {!rep.data ? <p className="muted">{rep.error || "Carregando…"}</p> : !rep.data.employees.length ? <p className="muted">Ninguém nas suas equipes.</p> : (
          <table className="tbl">
            <thead><tr><th>Colaborador</th>{period === "week" ? <><th>Previsto</th><th>Realizado</th><th>Atrasos</th><th>A mais</th><th>Faltas</th></>
              : <><th>Escala</th><th>Entrada</th><th>Saída</th><th>Realizado</th><th>Situação</th></>}<th /></tr></thead>
            <tbody>
              {rep.data.employees.map((e) => {
                const d = e.days[0];
                return (
                  <tr key={e.employee_id}>
                    <td><b>{e.name}</b><br /><span className="muted small">{e.team ?? "sem equipe"}</span></td>
                    {period === "week" ? <>
                      <td>{hmin(e.totals.planned_min)}</td><td>{hmin(e.totals.worked_min)}</td>
                      <td>{e.totals.late_min ? hmin(e.totals.late_min) : "—"}</td><td>{e.totals.extra_min ? hmin(e.totals.extra_min) : "—"}</td>
                      <td>{e.totals.absent_days || "—"}</td>
                    </> : <>
                      <td>{d.planned_kind === "work" ? `${d.planned_start}–${d.planned_end}` : d.planned_kind === "off" ? "Folga" : d.planned_kind === "absence" ? "Ausência" : "—"}</td>
                      <td>{d.first_in ?? "—"}{d.late_min ? <span className="muted small"> (+{d.late_min} min)</span> : null}</td>
                      <td>{d.last_out ?? "—"}</td><td>{d.worked_min ? hmin(d.worked_min) : "—"}</td>
                      <td><span className={`tag ${ST_TAG[d.status] ?? ""}`}>{d.status_label}</span></td>
                    </>}
                    <td className="row" style={{ flexWrap: "nowrap" }}>
                      <button className="btn ghost sm" onClick={() => setOpen(e)}>Dias</button>
                      <button className="btn ghost sm" onClick={() => setMirror({ id: e.employee_id, name: e.name })}>Espelho</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
      <p className="muted small" style={{ marginTop: 8 }}>{NOTICE} Tolerância de {rep.data?.tolerance_min ?? 5} min por marcação.</p>

      {open && <DaysModal tenantId={tenantId} e={open} canAbsence={!!rep.data?.can_register_absence}
        onClose={() => setOpen(null)} onChange={() => rep.reload()} />}
      {mirror && <MirrorModal path={`/tenants/${tenantId}/attendance/employees/${mirror.id}/mirror`} title={`Espelho · ${mirror.name}`}
        onClose={() => setMirror(null)} />}
      {setup && <SetupModal tenantId={tenantId} cur={cfg.data} onClose={() => { setSetup(false); cfg.reload(); rep.reload(); }} />}
    </>
  );
}

function DaysModal({ tenantId, e, canAbsence, onClose, onChange }: { tenantId: string; e: Report["employees"][number];
  canAbsence: boolean; onClose: () => void; onChange: () => void }) {
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [done, setDone] = useState<string[]>([]);
  async function absence(date: string) {
    setMsg(null);
    try {
      await api(`/tenants/${tenantId}/attendance/absence`, { method: "POST", body: JSON.stringify({ employee_id: e.employee_id, work_date: date }) });
      setDone([...done, date]); setMsg({ kind: "ok", text: "Ausência registrada." }); onChange();
    } catch (x) { setMsg({ kind: "err", text: errMsg(x) }); }
  }
  return (
    <Modal title={e.name} onClose={onClose} wide>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <table className="tbl">
        <thead><tr><th>Dia</th><th>Escala</th><th>Marcações</th><th>Realizado</th><th>Situação</th><th /></tr></thead>
        <tbody>
          {e.days.map((d) => (
            <tr key={d.date}>
              <td>{weekday(d.date)} {fmtDate(d.date)}</td>
              <td>{d.planned_kind === "work" ? `${d.planned_start}–${d.planned_end}` : d.planned_kind === "off" ? "Folga" : d.planned_kind === "absence" ? "Ausência" : "—"}</td>
              <td className="small">{d.punches.map((p) => `${KIND[p.kind]} ${p.at}${p.source === "adjustment" ? "*" : ""}`).join(" · ") || "—"}</td>
              <td>{d.worked_min ? hmin(d.worked_min) : "—"}</td>
              <td><span className={`tag ${ST_TAG[d.status] ?? ""}`}>{d.status_label}</span></td>
              <td>{d.status === "absent" && (canAbsence
                ? <button className="btn ghost sm" disabled={done.includes(d.date)} onClick={() => absence(d.date)}>Registrar ausência</button>
                : <span className="muted small">o RH registra</span>)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">* marcação que entrou por ajuste aprovado.</p>
    </Modal>
  );
}

function SetupModal({ tenantId, cur, onClose }: { tenantId: string; cur: { enabled: boolean; radius_m: number; tolerance_min: number };
  onClose: () => void }) {
  const [f, setF] = useState({ radius_m: cur.radius_m, tolerance_min: cur.tolerance_min });
  const [err, setErr] = useState("");
  async function save(enabled: boolean) {
    setErr("");
    try { await api(`/tenants/${tenantId}/attendance/settings`, { method: "PUT", body: JSON.stringify({ ...f, enabled }) }); onClose(); }
    catch (e) { setErr(errMsg(e)); }
  }
  return (
    <Modal title="Ponto dos colaboradores" onClose={onClose}>
      <div className="alert info">{NOTICE} A empresa continua com o ponto oficial dela; aqui é para acompanhar a escala.</div>
      <div className="two">
        <label className="field"><span className="lbl">Raio da unidade (m)</span>
          <input className="input" type="number" min={50} max={2000} step={50} value={f.radius_m} onChange={(e) => setF({ ...f, radius_m: +e.target.value })} /></label>
        <label className="field"><span className="lbl">Tolerância por marcação (min)</span>
          <input className="input" type="number" min={0} max={10} value={f.tolerance_min} onChange={(e) => setF({ ...f, tolerance_min: +e.target.value })} /></label>
      </div>
      <p className="muted small">Fora do raio, ou sem a localização do celular, a marcação fica para o gerente aprovar.
        A tolerância segue a CLT (art. 58, § 1º): até 5 min por marcação não contam como atraso nem como tempo a mais.</p>
      <Alert>{err}</Alert>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        {cur.enabled && <button className="btn ghost" onClick={() => save(false)}>Desligar o ponto</button>}
        <button className="btn" onClick={() => save(true)}>{cur.enabled ? "Salvar" : "Ligar o ponto"}</button>
      </div>
    </Modal>
  );
}
