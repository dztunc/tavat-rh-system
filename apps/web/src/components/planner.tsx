"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { Alert, brl, errMsg, fmtDate, nextMonth, useApi, WD, weekday } from "./ui";

type Team = { id: string; name: string; job_role: string | null; people: number; daily_rate: number | null };
type Branch = { id: string; name: string; teams: Team[] };
type DayM = { date: string; need: number; have: number; gap: number; surplus: number };
type Check = { rule: string; ok: boolean; detail: string; violations: string[] };
type Scen = { need_shifts: number; covered_shifts: number; gap_shifts: number; gap_hours: number;
  gap_shifts_per_week: number; coverage_pct: number; gap_by_weekday: Record<string, number>; days: DayM[];
  grid: { id: string; name: string; days: Record<string, "work" | "off" | "absence"> }[]; checks: Check[]; valid: boolean };
type Covered = { vacancies: { date: string; slots: number; hours: number }[]; vacancy_shifts: number;
  vacancy_hours: number; valid: boolean };
/** Custo de cobrir as pendências com as formas internas (o marketplace não fecha o mês planejado). */
type Closing = { gap_shifts: number; gap_hours: number; people_now: number;
  hire: { people: number; cost: number | null }; intermittent: { hours: number; cost: number | null };
  overtime: { hours: number; uncovered_hours: number; cost: number | null; habitual: boolean } };
type Role = { key: string; name: string; people: number; daily_rate: number | null; monthly_salary?: number | null;
  engine_status: string; scenarios: { simple: Scen; rotation: Scen; covered: Covered; closing?: Closing } };
type Totals = { need_shifts: number; gap_shifts: number; gap_hours: number; coverage_pct: number };
type Plan = { id: string; status?: string; valid: boolean; roles: Role[];
  totals: { simple: Totals; rotation: Totals; covered: Totals };
  closing?: { hire: number; intermittent: number; overtime: number; hire_people: number; complete: boolean };
  assumptions?: { charges_pct: number };
  hours_per_person: { before_6x1: number; after_5x2: number };
  params: { shift_start: string; shift_end: string; shift_hours: number; simple_closed_day: number; preferred_gap_days: number[] } };
type Cand = { id: string; full_name: string; team: string; branch: string; schedule_status: string; spare: number };
type Decision = { source: "marketplace" | "internal" | "none"; slots: number; employee_ids: string[] };

const SCEN = [["simple", "5x2 simples"], ["rotation", "Revezamento"], ["covered", "Custo de fechar a escala"]] as const;
const RULE: Record<string, string> = {
  "5x2": "Duas folgas por semana", jornada_semanal: "Jornada semanal", jornada_diaria: "Jornada diária",
  intervalo: "Intervalo de almoço", interjornada: "Descanso entre turnos (11 h)", dias_seguidos: "Dias seguidos",
  domingos: "Folga aos domingos", ausencias: "Férias e loja fechada",
};

/** Planejamento da loja na 5x2: cenários, pendências e cobertura (interna ou marketplace). */
export function Planner({ tenantId }: { tenantId: string }) {
  const branches = useApi<Branch[]>(`/tenants/${tenantId}/planner/branches`);
  const [branchId, setBranchId] = useState("");
  const [f, setF] = useState({ month: nextMonth(), open: new Set([1, 2, 3, 4, 5, 6]), shift_start: "09:00",
    shift_hours: 8, break_minutes: 60, weekly_hours_limit: 44, previous_weekly_hours: 44, simple_closed_day: 6,
    preferred: new Set<number>() });
  const [demand, setDemand] = useState<Record<string, number>>({});
  const [salaries, setSalaries] = useState<Record<string, number | "">>({});
  const [charges, setCharges] = useState(70);
  const [result, setResult] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const branch = branches.data?.find((b) => b.id === branchId);
  useEffect(() => {
    if (!branchId && branches.data?.length) {
      const big = [...branches.data].sort((a, b) => b.teams.reduce((s, t) => s + t.people, 0) - a.teams.reduce((s, t) => s + t.people, 0))[0];
      setBranchId(big.id);
    }
  }, [branches.data, branchId]);
  useEffect(() => {
    if (!branch) return;
    setDemand(Object.fromEntries(branch.teams.map((t) => [t.id, t.people])));
    setSalaries(Object.fromEntries(branch.teams.map((t) => [t.id, ""])));
    setResult(null);
  }, [branch]);

  async function simulate() {
    if (!branch) return;
    setBusy(true); setMsg("");
    try {
      const open = [...f.open];
      const r = await api<Plan>(`/tenants/${tenantId}/branches/${branch.id}/plans`, { method: "POST", body: JSON.stringify({
        month: f.month, open_weekdays: open, shift_start: f.shift_start, shift_hours: f.shift_hours,
        break_minutes: f.break_minutes, weekly_hours_limit: f.weekly_hours_limit,
        previous_weekly_hours: f.previous_weekly_hours, simple_closed_day: f.simple_closed_day,
        preferred_gap_days: [...f.preferred],
        demand: Object.fromEntries(branch.teams.filter((t) => t.people).map((t) => [t.id, Object.fromEntries(open.map((d) => [d, demand[t.id] ?? t.people]))])),
        monthly_salary: Object.fromEntries(Object.entries(salaries).filter(([, v]) => v !== "" && v > 0)),
        charges_pct: charges,
      }) });
      setResult(r);
    } catch (e) { setMsg(errMsg(e)); } finally { setBusy(false); }
  }

  const toggle = (k: "open" | "preferred", d: number) => {
    const s = new Set(f[k]); if (s.has(d)) s.delete(d); else s.add(d); setF({ ...f, [k]: s });
  };

  if (branches.error) return <Alert>{branches.error}</Alert>;
  if (!branches.data) return <p className="muted">Carregando…</p>;
  return (
    <>
      <div className="card">
        <h2>Planejar a loja na 5x2</h2>
        <p className="muted small" style={{ marginBottom: 12 }}>
          Informe como a loja atendia na 6x1. O motor compara os cenários, monta os rascunhos de escala e mostra o que fica descoberto. Você decide como resolver cada lacuna.
        </p>
        <div className="two">
          <label className="field"><span className="lbl">Unidade</span>
            <select className="input" value={branchId} onChange={(e) => setBranchId(e.target.value)}>
              {branches.data.map((b) => <option key={b.id} value={b.id}>{b.name} ({b.teams.reduce((s, t) => s + t.people, 0)} pessoas)</option>)}
            </select></label>
          <label className="field"><span className="lbl">Mês</span>
            <input className="input" type="month" value={f.month} onChange={(e) => setF({ ...f, month: e.target.value })} /></label>
        </div>
        <span className="lbl">Dias em que a loja atende</span>
        <div className="chips" style={{ margin: "6px 0 12px" }}>
          {WD.map((d, i) => <button key={d} type="button" className={`chip ${f.open.has(i) ? "on" : ""}`} onClick={() => toggle("open", i)}>{d}</button>)}
        </div>
        <div className="row" style={{ alignItems: "flex-end" }}>
          <label className="field" style={{ flex: "1 1 110px" }}><span className="lbl">Entrada</span>
            <input className="input" type="time" value={f.shift_start} onChange={(e) => setF({ ...f, shift_start: e.target.value })} /></label>
          <label className="field" style={{ flex: "1 1 110px" }}><span className="lbl">Horas por dia</span>
            <input className="input" type="number" step="0.5" min={1} max={12} value={f.shift_hours} onChange={(e) => setF({ ...f, shift_hours: +e.target.value })} /></label>
          <label className="field" style={{ flex: "1 1 110px" }}><span className="lbl">Intervalo (min)</span>
            <input className="input" type="number" min={0} value={f.break_minutes} onChange={(e) => setF({ ...f, break_minutes: +e.target.value })} /></label>
          <label className="field" style={{ flex: "1 1 130px" }}><span className="lbl">Limite semanal (h)</span>
            <input className="input" type="number" min={1} value={f.weekly_hours_limit} onChange={(e) => setF({ ...f, weekly_hours_limit: +e.target.value })} /></label>
          <label className="field" style={{ flex: "1 1 150px" }}><span className="lbl">5x2 simples: todos folgam</span>
            <select className="input" value={f.simple_closed_day} onChange={(e) => setF({ ...f, simple_closed_day: +e.target.value })}>
              {WD.map((d, i) => <option key={d} value={i}>{d}</option>)}
            </select></label>
        </div>
        <span className="lbl">Onde prefere concentrar as lacunas</span>
        <div className="chips" style={{ margin: "6px 0 12px" }}>
          <button type="button" className={`chip ${f.preferred.size === 0 ? "on" : ""}`} onClick={() => setF({ ...f, preferred: new Set() })}>Espalhar na semana</button>
          {WD.map((d, i) => f.open.has(i) && <button key={d} type="button" className={`chip ${f.preferred.has(i) ? "on" : ""}`} onClick={() => toggle("preferred", i)}>{d}</button>)}
        </div>
        {branch && (
          <div className="scroll">
            <table className="tbl">
              <thead><tr><th>Função</th><th>Pessoas</th><th>Precisa por dia</th><th>Salário mensal (R$)</th></tr></thead>
              <tbody>{branch.teams.filter((t) => t.people).map((t) => (
                <tr key={t.id}>
                  <td><b>{t.name}</b></td><td>{t.people}</td>
                  <td><input className="input" style={{ width: 90 }} type="number" min={0} value={demand[t.id] ?? t.people}
                    onChange={(e) => setDemand({ ...demand, [t.id]: +e.target.value })} aria-label={`Pessoas por dia em ${t.name}`} /></td>
                  <td><input className="input" style={{ width: 120 }} type="number" min={0} step="50" value={salaries[t.id] ?? ""}
                    placeholder="opcional"
                    onChange={(e) => setSalaries({ ...salaries, [t.id]: e.target.value === "" ? "" : +e.target.value })} aria-label={`Salário mensal de ${t.name}`} /></td>
                </tr>))}
              </tbody>
            </table>
            <div className="row small muted" style={{ marginTop: 8, alignItems: "center" }}>
              <span>O salário é usado só para estimar o custo de fechar a escala (contratar, intermitente ou hora extra).</span>
              <label className="row" style={{ gap: 6, alignItems: "center" }}>Encargos e benefícios na contratação (%)
                <input className="input" style={{ width: 80 }} type="number" min={0} max={200} value={charges}
                  onChange={(e) => setCharges(+e.target.value)} /></label>
            </div>
          </div>
        )}
        <Alert>{msg}</Alert>
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
          <button className="btn" onClick={simulate} disabled={busy || !branch}>{busy ? "Calculando cenários…" : "Simular cenários"}</button>
        </div>
      </div>
      {result && <PlanResult tenantId={tenantId} plan={result} onApplied={() => setResult({ ...result, status: "applied" })} />}
    </>
  );
}

function PlanResult({ tenantId, plan, onApplied }: { tenantId: string; plan: Plan; onApplied: () => void }) {
  const [scen, setScen] = useState<"simple" | "rotation" | "covered">("rotation");
  const [roleKey, setRoleKey] = useState(plan.roles[0]?.key);
  const role = plan.roles.find((r) => r.key === roleKey) ?? plan.roles[0];
  const t = plan.totals;
  const closed = WD[plan.params.simple_closed_day];
  return (
    <>
      <div className="scen-cards">
        <ScenCard title="5x2 simples" sub={`Todos folgam ${closed} e domingo`} t={t.simple} active={scen === "simple"} onClick={() => setScen("simple")} />
        <ScenCard title="Revezamento" sub={plan.params.preferred_gap_days.length ? `Lacunas em ${plan.params.preferred_gap_days.map((d) => WD[d]).join(", ")}` : "Folgas distribuídas na semana"} t={t.rotation} active={scen === "rotation"} onClick={() => setScen("rotation")} />
        <div className={`scen ${scen === "covered" ? "on" : ""}`} onClick={() => setScen("covered")} role="button" tabIndex={0}>
          <span className="lbl">Custo de fechar a escala</span>
          <b className="big">{t.rotation.gap_shifts}</b>
          <small>turnos sem cobertura · {t.rotation.gap_hours.toLocaleString("pt-BR")} h</small>
          {plan.closing && plan.closing.hire ? (
            <small>Contratar {plan.closing.hire_people}: {brl(plan.closing.hire)} · intermitente: {brl(plan.closing.intermittent)} ·
              hora extra: {brl(plan.closing.overtime)}{plan.closing.complete ? "" : " (sem o salário de alguma função)"}</small>
          ) : <small>Informe o salário das funções para comparar contratar, intermitente e hora extra</small>}
        </div>
      </div>
      <div className="card">
        <div className="row" style={{ marginBottom: 8 }}>
          <span className={`tag ${plan.valid ? "ok" : "bad"}`}>{plan.valid ? "✓ Escalas válidas pela CLT" : "Há regras violadas"}</span>
          <span className="muted small">Jornada por pessoa: {plan.hours_per_person.before_6x1} h na 6x1 → {plan.hours_per_person.after_5x2} h na 5x2 · turno {plan.params.shift_start}–{plan.params.shift_end}</span>
        </div>
        <div className="chips" style={{ marginBottom: 10 }}>
          {plan.roles.map((r) => (
            <button key={r.key} className={`chip ${r.key === role.key ? "on" : ""}`} onClick={() => setRoleKey(r.key)}>
              {r.name} <small>{r.people} pessoas{r.scenarios.rotation.gap_shifts ? ` · ${r.scenarios.rotation.gap_shifts} faltas` : ""}</small>
            </button>
          ))}
        </div>
        <nav className="seg" style={{ maxWidth: 460 }}>
          {SCEN.map(([k, l]) => <button key={k} className={scen === k ? "on" : ""} onClick={() => setScen(k)}>{l}</button>)}
        </nav>
        <RoleGrid role={role} scen={scen} />
        <Checks checks={role.scenarios[scen === "simple" ? "simple" : "rotation"].checks} />
      </div>
      {plan.status !== "applied"
        ? <ApplyPanel tenantId={tenantId} plan={plan} onApplied={onApplied} />
        : <div className="card"><Alert kind="ok">Planejamento aplicado. Revise os rascunhos na aba Escalas e publique.</Alert></div>}
    </>
  );
}

function ScenCard({ title, sub, t, active, onClick }: { title: string; sub: string; t: Totals; active: boolean; onClick: () => void }) {
  return (
    <div className={`scen ${active ? "on" : ""}`} onClick={onClick} role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && onClick()}>
      <span className="lbl">{title}</span>
      <b className="big">{t.coverage_pct.toLocaleString("pt-BR")}%</b>
      <small>{sub}</small>
      <small><b>{t.gap_shifts}</b> turnos pendentes · <b>{t.gap_hours.toLocaleString("pt-BR")} h</b> no mês</small>
    </div>
  );
}

function RoleGrid({ role, scen }: { role: Role; scen: "simple" | "rotation" | "covered" }) {
  const s = role.scenarios[scen === "simple" ? "simple" : "rotation"];
  const covered = scen === "covered";
  const byWd = Object.entries(s.gap_by_weekday);
  return (
    <>
      <p className="muted small" style={{ margin: "10px 0" }}>
        {covered
          ? `${role.scenarios.covered.vacancy_shifts} turnos sem cobertura (${role.scenarios.covered.vacancy_hours.toLocaleString("pt-BR")} h). Abaixo, quanto custa fechá-los com a equipe.`
          : s.gap_shifts
            ? `${s.gap_shifts} turnos pendentes (${s.gap_hours.toLocaleString("pt-BR")} h), ${s.gap_shifts_per_week} por semana: ${byWd.map(([d, n]) => `${d} ${n}`).join(" · ")}.`
            : "Atendimento completo, sem pendências."}
      </p>
      {covered && <ClosingTable c={role.scenarios.closing} />}
      <div className="scroll">
        <table className="grid">
          <thead><tr><th className="name">{role.name}</th>{s.days.map((d) => <th key={d.date} className={weekday(d.date) === "Dom" ? "sun" : ""}><small>{weekday(d.date)}</small>{d.date.slice(8)}</th>)}</tr></thead>
          <tbody>
            {s.grid.map((e) => (
              <tr key={e.id}><td className="name">{e.name}</td>
                {s.days.map((d) => { const k = e.days[d.date]; return <td key={d.date}><span className={`cell ${k}`}>{k === "work" ? "T" : k === "absence" ? "A" : "F"}</span></td>; })}
              </tr>
            ))}
            {covered && (
              <tr><td className="name tv">Lacunas</td>
                {s.days.map((d) => <td key={d.date}>{d.gap ? <span className="cell vac" title={`${d.gap} turno(s) sem cobertura`}>{d.gap}</span> : null}</td>)}
              </tr>
            )}
            <tr className="cov"><td className="name">Na loja / precisa</td>
              {s.days.map((d) => {
                const have = d.have + (covered ? d.gap : 0);
                return <td key={d.date} className={have < d.need ? "bad" : ""}>{d.need ? (have >= d.need ? "✓" : `−${d.need - have}`) : ""}</td>;
              })}
            </tr>
          </tbody>
        </table>
      </div>
      <p className="legend small muted"><span className="cell work">T</span> trabalha <span className="cell off">F</span> folga <span className="cell absence">A</span> férias {covered && <><span className="cell vac">n</span> turnos sem cobertura</>}</p>
    </>
  );
}

function ClosingTable({ c }: { c?: Closing }) {
  if (!c) return <p className="muted small">Simule de novo para ver o custo de fechar a escala.</p>;
  if (!c.gap_shifts) return <Alert kind="ok">Sem pendências: a equipe atual fecha a escala.</Alert>;
  const v = (n: number | null) => (n == null ? "informe o salário" : brl(n));
  return (
    <div className="scroll" style={{ marginBottom: 10 }}>
      <table className="tbl">
        <thead><tr><th>Forma de fechar</th><th>Quanto</th><th>Custo no mês</th><th>Observação</th></tr></thead>
        <tbody>
          <tr><td><b>Contratar</b></td><td>{c.hire.people} pessoa(s) na 5x2</td><td>{v(c.hire.cost)}</td>
            <td className="small muted">Resolve de vez. Salário + encargos e benefícios.</td></tr>
          <tr><td><b>Módulo intermitente</b></td><td>{c.intermittent.hours.toLocaleString("pt-BR")} h convocadas</td><td>{v(c.intermittent.cost)}</td>
            <td className="small muted">CLT 452-A: paga só as horas convocadas, com 13º, férias + 1/3 e DSR proporcionais, INSS e FGTS.</td></tr>
          <tr><td><b>Hora extra</b></td><td>{c.overtime.hours.toLocaleString("pt-BR")} h</td><td>{v(c.overtime.cost)}</td>
            <td className="small muted">Até 2 h por pessoa por dia.{c.overtime.uncovered_hours ? ` ${c.overtime.uncovered_hours.toLocaleString("pt-BR")} h não cabem nesse limite.` : ""}
              {c.overtime.habitual ? " Toda semana vira hora extra habitual, com risco trabalhista." : ""}</td></tr>
        </tbody>
      </table>
      <p className="muted small" style={{ marginTop: 6 }}>Estimativa para comparar as formas; o cálculo da folha é do contador.
        Trabalho pontual no marketplace não entra aqui: ele é para o imprevisto, não para fechar o mês.</p>
    </div>
  );
}

function Checks({ checks }: { checks: Check[] }) {
  return (
    <details style={{ marginTop: 10 }}>
      <summary className="small"><b>Validação CLT</b> · {checks.filter((c) => c.ok).length}/{checks.length} regras ok</summary>
      <ul className="checks">
        {checks.map((c) => (
          <li key={c.rule} className={c.ok ? "ok" : "bad"}>
            <b>{c.ok ? "✓" : "✕"} {RULE[c.rule] ?? c.rule}</b> <span className="muted">{c.detail}</span>
            {c.violations.length > 0 && <ul>{c.violations.map((v) => <li key={v}>{v}</li>)}</ul>}
          </li>
        ))}
      </ul>
    </details>
  );
}

function ApplyPanel({ tenantId, plan, onApplied }: { tenantId: string; plan: Plan; onApplied: () => void }) {
  const gaps = useMemo(() => plan.roles.flatMap((r) => r.scenarios.covered.vacancies.map((v) => ({ ...v, role: r }))), [plan]);
  const [dec, setDec] = useState<Record<string, Decision>>({});
  const [cands, setCands] = useState<Record<string, Cand[] | "loading">>({});
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const key = (team: string, date: string) => `${team}|${date}`;
  // Sem o marketplace ativado, ele não aparece como forma de resolver (produtos separados).
  const mk = useApi<{ active: boolean }>(`/tenants/${tenantId}/marketplace`);
  const market = !!mk.data?.active;
  const get = (k: string, slots: number): Decision => dec[k] ?? { source: market ? "marketplace" : "none", slots, employee_ids: [] };

  async function loadCands(team: string, date: string) {
    const k = key(team, date);
    setCands((c) => ({ ...c, [k]: "loading" }));
    try { const r = await api<Cand[]>(`/tenants/${tenantId}/plans/${plan.id}/internal?team_id=${team}&day=${date}`); setCands((c) => ({ ...c, [k]: r })); }
    catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }
  function setAll(source: Decision["source"]) {
    setDec(Object.fromEntries(gaps.map((g) => [key(g.role.key, g.date), { source, slots: g.slots, employee_ids: [] }])));
  }
  async function apply() {
    setBusy(true); setMsg(null);
    try {
      const vacancies = gaps.map((g) => { const d = get(key(g.role.key, g.date), g.slots); return { team_id: g.role.key, date: g.date, ...d,
        slots: d.source === "internal" ? Math.max(1, d.employee_ids.length) : d.slots }; })
        .filter((v) => v.source !== "internal" || v.employee_ids.length);
      const r = await api<{ drafts: unknown[]; transfers: unknown[]; opportunities: { slots: number }[];
        blocked: { message: string }[]; left_open: number }>(
        `/tenants/${tenantId}/plans/${plan.id}/apply`, { method: "POST", body: JSON.stringify({ scenario: "rotation", vacancies }) });
      setMsg({ kind: "ok", text: `${r.drafts.length} rascunhos de escala criados · ${r.transfers.length} remanejamentos · ${r.opportunities.length} rascunho(s) de vaga para revisar em Vagas${r.left_open ? ` · ${r.left_open} lacunas deixadas em aberto` : ""}.${
        r.blocked.length ? ` ${r.blocked.length} lacuna(s) não foram ao marketplace: ${r.blocked.map((b) => b.message).join(" ")}` : ""}` });
      onApplied();
    } catch (e) { setMsg({ kind: "err", text: errMsg(e) }); } finally { setBusy(false); }
  }

  if (!gaps.length) return <div className="card"><Alert kind="ok">Sem lacunas: o revezamento cobre todo o atendimento.</Alert></div>;
  const future = (d: string) => d >= new Date().toISOString().slice(0, 10);
  return (
    <div className="card">
      <div className="row" style={{ marginBottom: 8 }}>
        <h2 style={{ flex: 1 }}>Cobrir as lacunas</h2>
        {market && <button className="btn ghost sm" onClick={() => setAll("marketplace")}>Tudo no marketplace</button>}
        <button className="btn ghost sm" onClick={() => setAll("none")}>Deixar em aberto</button>
      </div>
      <p className="muted small">Para cada lacuna: <b>remanejamento interno</b> (alguém da empresa, da mesma função, que já trabalharia nesse dia numa equipe com sobra, sem dia extra) {market ? <> ou <b>vaga no marketplace</b></> : <> ou deixar em aberto para resolver por contratação ou hora extra</>}.</p>
      <div className="scroll" style={{ maxHeight: 440, marginTop: 10 }}>
        <table className="tbl">
          <thead><tr><th>Dia</th><th>Função</th><th>Faltam</th><th>Como cobrir</th><th /></tr></thead>
          <tbody>{gaps.map((g) => {
            const k = key(g.role.key, g.date), d = get(k, g.slots), c = cands[k];
            return (
              <tr key={k}>
                <td>{weekday(g.date)} {fmtDate(g.date)}</td>
                <td>{g.role.name}</td>
                <td>{g.slots} <span className="muted small">({g.hours} h)</span></td>
                <td>
                  <select className="input" style={{ width: 210 }} value={d.source} disabled={!future(g.date) && d.source === "marketplace"}
                    onChange={(e) => { const source = e.target.value as Decision["source"]; setDec({ ...dec, [k]: { ...d, source } }); if (source === "internal" && !c) loadCands(g.role.key, g.date); }}>
                    {market && <option value="marketplace">Vaga no marketplace{g.role.daily_rate ? ` (${brl(g.role.daily_rate)})` : ""}</option>}
                    <option value="internal">Remanejamento interno</option>
                    <option value="none">Deixar em aberto</option>
                  </select>
                  {d.source === "internal" && (
                    <div className="small" style={{ marginTop: 6 }}>
                      {c === "loading" || c === undefined ? "Buscando quem tem sobra nesse dia…" : !c.length
                        ? <span className="muted">Ninguém da mesma função com sobra nesse dia (é preciso ter escala gerada nas outras lojas).</span>
                        : c.map((p) => (
                          <label key={p.id} className="ck"><input type="checkbox" checked={d.employee_ids.includes(p.id)}
                            disabled={!d.employee_ids.includes(p.id) && d.employee_ids.length >= g.slots}
                            onChange={(e) => setDec({ ...dec, [k]: { ...d, employee_ids: e.target.checked ? [...d.employee_ids, p.id] : d.employee_ids.filter((x) => x !== p.id) } })} />
                            {p.full_name} <span className="muted">· {p.branch} · {p.team} (sobra {p.spare})</span></label>))}
                    </div>
                  )}
                </td>
                <td>{d.source === "marketplace" && <input className="input" style={{ width: 70 }} type="number" min={1} max={g.slots} value={d.slots}
                  onChange={(e) => setDec({ ...dec, [k]: { ...d, slots: Math.min(g.slots, Math.max(1, +e.target.value)) } })} aria-label="Quantas vagas" />}</td>
              </tr>
            );
          })}</tbody>
        </table>
      </div>
      {msg && <div style={{ marginTop: 10 }}><Alert kind={msg.kind}>{msg.text}</Alert></div>}
      <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
        <span className="muted small" style={{ flex: 1 }}>Cria rascunhos de escala (revezamento) para cada função. Publicar continua na aba Escalas.</span>
        <button className="btn" onClick={apply} disabled={busy}>{busy ? "Aplicando…" : "Aplicar planejamento"}</button>
      </div>
    </div>
  );
}

/** Aviso do plano da empresa (demonstração, limite de pessoas, validade). */
export function PlanBanner({ tenantId }: { tenantId: string }) {
  const e = useApi<{ plan_name: string; kind: string; max_employees: number | null; employees: number;
    ends_at: string | null; expired: boolean } | null>(`/tenants/${tenantId}/entitlements`);
  const d = e.data;
  if (!d) return null;
  if (d.expired) return <div className="alert err">O período do plano {d.plan_name} terminou. Fale com a Tavat para continuar usando a escala e o planejamento.</div>;
  if (d.kind !== "trial" && d.kind !== "poc") return null;
  const hours = d.ends_at ? Math.max(0, Math.round((new Date(d.ends_at).getTime() - Date.now()) / 36e5)) : null;
  return (
    <div className="alert info">
      <b>{d.plan_name}</b>{hours != null ? ` · termina em ${hours >= 48 ? `${Math.round(hours / 24)} dias` : `${hours} h`}` : ""}
      {d.max_employees ? ` · ${d.employees} de ${d.max_employees} pessoas` : ""}. Para mais pessoas ou mais tempo, fale com a gente.
    </div>
  );
}

