"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { SimpleMarkdown } from "./account";
import { GAP_KIND, type GapKind } from "./schedules";
import { Alert, brl, errMsg, fmtDate, Modal, useApi, WD, weekday } from "./ui";

type Area = { id: number; name: string };
type OppRow = { id: string; title: string; area: string; work_date: string; start_time: string; end_time: string;
  slots: number; daily_rate: number; city: string; status: string; source: string; pending: number; hired: number;
  fill_mode?: string; gap_kind?: GapKind | null };
type Applicant = { application_id: string; professional_id: string; status: string; display_name: string;
  phone: string | null; headline: string | null; daily_rate: number | null; avg_rating: number | null; jobs_done: number;
  message: string | null; engagement_id: string | null; engagement_status: string | null;
  check_in_at?: string | null; check_in_method?: string | null; late?: boolean | null; check_out_at?: string | null;
  worked_minutes?: number | null; company_owes?: number | null; no_show_by?: string | null; cancelled_by?: string | null;
  no_show_from?: string; free_cancel_until?: string; company_late_cancel_pct?: number };
type ReserveRow = { id: string; status: string; fee: number; fee_due: number; display_name: string; activated_at: string | null };
const RES_STATUS: Record<string, [string, string]> = {
  reserved: ["De reserva", "acc"], activation_pending: ["Acionada, aguardando", "warn"], activated: ["Assumiu a vaga", "ok"],
  released: ["Liberou", ""], declined: ["Não atendeu", ""], expired: ["Não precisou", ""],
};
const hhmm = (iso: string) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
type Candidate = { professional_id: string; display_name: string; headline: string | null; daily_rate: number | null;
  distance_km: number | null; avg_rating: number | null; jobs_done: number; applied: boolean };

const OPP_STATUS: Record<string, [string, string]> = {
  draft: ["Rascunho", "warn"], open: ["Aberta", "acc"], filled: ["Preenchida", "ok"], cancelled: ["Cancelada", ""], closed: ["Encerrada", ""],
};
const ENG_STATUS: Record<string, string> = {
  confirmed: "Confirmado", checked_in: "Em trabalho", completed: "Concluído", no_show: "Não compareceu", cancelled: "Cancelado",
};
const stars = (r: number | null) => (r == null ? "novo" : `★ ${r.toFixed(1)}`);

/* ============================================================ ativação (o marketplace é outro produto) */
export type MarketplaceState = { active: boolean; activated_at: string | null; activated_by: string | null;
  deactivated_at: string | null; accepted_version: string | null; terms_outdated: boolean; verified: boolean;
  can_manage: boolean; terms: { id: string; version: string; title: string; summary: string | null } | null };

/** Estado do marketplace da empresa. Sem ativar, a escala e o planejamento não mostram nenhuma chamada para ele. */
export function useMarketplace(tenantId: string) {
  return useApi<MarketplaceState>(`/tenants/${tenantId}/marketplace`);
}

function MarketplaceActivation({ tenantId, st, onChange }:
  { tenantId: string; st: MarketplaceState; onChange: (s: MarketplaceState) => void }) {
  const [doc, setDoc] = useState<{ id: string; version: string; title: string; body_md: string } | null>(null);
  const [read, setRead] = useState(false);
  const [ok, setOk] = useState(false);
  const [msg, setMsg] = useState("");
  const renewing = st.active && st.terms_outdated;

  async function openTerms() {
    setMsg("");
    try { setDoc(await api(`/legal/marketplace`)); setRead(true); } catch (e) { setMsg(errMsg(e)); }
  }
  async function activate() {
    setMsg("");
    try {
      const r = await api<MarketplaceState>(`/tenants/${tenantId}/marketplace/activate`,
        { method: "POST", body: JSON.stringify({ document_id: doc!.id }) });
      onChange({ ...st, ...r });
    } catch (e) { setMsg(errMsg(e)); }
  }

  return (
    <div className="card" style={{ marginBottom: 12 }}>
      <h2>{renewing ? "Nova versão dos termos do marketplace" : "Marketplace de profissionais"}</h2>
      {renewing ? (
        <p className="muted">Os termos do marketplace mudaram (você aceitou a versão {st.accepted_version}). Vagas já
          publicadas continuam; para publicar novas, o admin da empresa aceita a versão {st.terms?.version}.</p>
      ) : (
        <>
          <p className="muted">O marketplace é um produto à parte da escala: aproxima a sua empresa de profissionais
            autônomos verificados para <b>trabalhos pontuais</b>. Não tem mensalidade; a Tavat cobra uma comissão por
            trabalho realizado. Sua escala funciona igual com ou sem ele.</p>
          {st.deactivated_at && <p className="muted small">Desativado em {fmtDate(st.deactivated_at.slice(0, 10))}.</p>}
        </>
      )}
      {!st.can_manage ? (
        <Alert kind="info">Só o admin da empresa pode {renewing ? "aceitar a nova versão" : "ativar o marketplace"}.</Alert>
      ) : !read ? (
        <button className="btn" onClick={openTerms}>Ler os termos do marketplace</button>
      ) : doc && (
        <>
          <div className="scroll" style={{ maxHeight: 320, border: "1px solid var(--line, #e7eaee)", borderRadius: 8,
            padding: "4px 14px", margin: "10px 0" }}>
            <h3>{doc.title} · versão {doc.version}</h3>
            <SimpleMarkdown text={doc.body_md} />
          </div>
          <label className="row small" style={{ gap: 8, marginBottom: 10 }}>
            <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />
            Li e aceito os termos do marketplace em nome da empresa.
          </label>
          <button className="btn" disabled={!ok} onClick={activate}>
            {renewing ? "Aceitar a nova versão" : "Ativar o marketplace"}</button>
        </>
      )}
      {!st.verified && !renewing && (
        <p className="muted small" style={{ marginTop: 10 }}>Para publicar vagas, a empresa também precisa ser
          verificada pela Tavat (página Verificação).</p>
      )}
      <Alert>{msg}</Alert>
    </div>
  );
}

/* ============================================================ empresa */
export function CompanyOpportunities({ tenantId }: { tenantId: string }) {
  const list = useApi<OppRow[]>(`/tenants/${tenantId}/opportunities`);
  const mk = useMarketplace(tenantId);
  const [open, setOpen] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const st = mk.data;
  async function deactivate() {
    if (!window.confirm("Desativar o marketplace? Nada novo será publicado. Vagas já publicadas continuam até serem concluídas ou canceladas.")) return;
    try { mk.setData({ ...st!, ...(await api<MarketplaceState>(`/tenants/${tenantId}/marketplace/deactivate`, { method: "POST" })) }); }
    catch (e) { window.alert(errMsg(e)); }
  }
  if (mk.error) return <Alert>{mk.error}</Alert>;
  if (!st) return <p className="muted">Carregando…</p>;
  if (!st.active && !list.data?.length) return <MarketplaceActivation tenantId={tenantId} st={st} onChange={mk.setData} />;
  return (
    <>
      {(!st.active || st.terms_outdated) && <MarketplaceActivation tenantId={tenantId} st={st} onChange={mk.setData} />}
      <div className="row" style={{ marginBottom: 12 }}>
        <p className="muted" style={{ flex: 1 }}>Vagas avulsas para demandas pontuais. No aceite imediato, quem aceitar primeiro leva; nas outras, você escolhe entre os candidatos.</p>
        {st.active && !st.terms_outdated && <button className="btn" onClick={() => setCreating(true)}>Nova vaga</button>}
      </div>
      <Alert>{list.error}</Alert>
      {!!list.data?.filter((o) => o.status === "draft").length && (
        <div className="alert info" style={{ marginBottom: 12 }}>
          <b>{list.data.filter((o) => o.status === "draft").length} rascunho(s) para revisar.</b> Vieram da escala e ainda
          não foram publicados: ninguém foi avisado. Abra cada um, confira o serviço, o valor e as orientações e publique
          só o que fizer sentido.
        </div>
      )}
      <div className="card scroll">
        {!list.data ? <p className="muted">Carregando…</p> : !list.data.length ? (
          <p className="muted">Nenhuma vaga ainda. Crie uma ou abra vagas a partir das lacunas de uma escala.</p>
        ) : (
          <table className="tbl">
            <thead><tr><th>Vaga</th><th>Data</th><th>Diária</th><th>Vagas</th><th>Candidatos</th><th>Status</th></tr></thead>
            <tbody>
              {list.data.map((o) => (
                <tr key={o.id} className="click" onClick={() => setOpen(o.id)}>
                  <td><b>{o.title}</b><br /><span className="muted small">{o.area} · {o.city}{o.source === "coverage_gap" ? ` · da escala${o.gap_kind ? ` (${GAP_KIND[o.gap_kind].label.toLowerCase()})` : ""}` : ""}</span></td>
                  <td>{weekday(o.work_date)} {fmtDate(o.work_date)}<br /><span className="muted small">{o.start_time}–{o.end_time}</span></td>
                  <td>{brl(o.daily_rate)}</td>
                  <td>{o.hired}/{o.slots}</td>
                  <td>{o.status === "draft" ? "—" : o.pending ? <span className="tag acc">{o.pending} novos</span> : "—"}</td>
                  <td><span className={`tag ${OPP_STATUS[o.status]?.[1]}`}>{OPP_STATUS[o.status]?.[0]}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {st.active && (
        <p className="muted small" style={{ marginTop: 10 }}>
          Marketplace ativado{st.activated_at ? ` em ${fmtDate(st.activated_at.slice(0, 10))}` : ""}
          {st.activated_by ? ` por ${st.activated_by}` : ""} · termos versão {st.accepted_version}
          {st.can_manage && <> · <button className="btn ghost sm" onClick={deactivate}>Desativar o marketplace</button></>}
        </p>
      )}
      {open && <OpportunityDetail tenantId={tenantId} id={open} onClose={() => { setOpen(null); list.reload(); }} />}
      {creating && <NewOpportunity tenantId={tenantId} onClose={(id) => { setCreating(false); list.reload(); if (id) setOpen(id); }} />}
    </>
  );
}

function NewOpportunity({ tenantId, onClose }: { tenantId: string; onClose: (id?: string) => void }) {
  const areas = useApi<Area[]>("/areas");
  const org = useApi<{ branches: { id: string; name: string; city: string | null }[] }>(`/tenants/${tenantId}/org`);
  const [f, setF] = useState({ title: "", area_id: "", work_date: "", start_time: "10:00", end_time: "18:00",
    slots: 1, daily_rate: 150, branch_id: "", description: "", site_notes: "", fill_mode: "instant" as "instant" | "review",
    reserve_slots: 0 });
  const [msg, setMsg] = useState("");
  useEffect(() => { if (org.data?.branches[0] && !f.branch_id) setF((x) => ({ ...x, branch_id: org.data!.branches[0].id })); },
    [org.data, f.branch_id]);
  async function save(e: React.FormEvent) {
    e.preventDefault(); setMsg("");
    try {
      const r = await api<{ id: string; compatible_professionals: number }>(`/tenants/${tenantId}/opportunities`, {
        method: "POST", body: JSON.stringify({ ...f, area_id: +f.area_id, branch_id: f.branch_id || null,
          description: f.description || null, site_notes: f.site_notes.trim() || null }) });
      onClose(r.id);
    } catch (err) { setMsg(errMsg(err)); }
  }
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setF({ ...f, [k]: e.target.type === "number" ? +e.target.value : e.target.value });
  return (
    <Modal title="Nova vaga" onClose={() => onClose()} wide>
      <form onSubmit={save}>
        <label className="field"><span className="lbl">Título</span>
          <input className="input" required minLength={3} value={f.title} onChange={set("title")} placeholder="Ex.: Vendedora para sábado" /></label>
        <div className="two">
          <label className="field"><span className="lbl">Área</span>
            <select className="input" required value={f.area_id} onChange={set("area_id")}>
              <option value="">Escolha</option>{areas.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select></label>
          <label className="field"><span className="lbl">Unidade</span>
            <select className="input" value={f.branch_id} onChange={set("branch_id")}>
              {org.data?.branches.map((b) => <option key={b.id} value={b.id}>{b.name}{b.city ? ` · ${b.city}` : ""}</option>)}
            </select></label>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">Data</span>
            <input className="input" type="date" required value={f.work_date} onChange={set("work_date")} /></label>
          <div className="two">
            <label className="field"><span className="lbl">Início</span><input className="input" type="time" value={f.start_time} onChange={set("start_time")} /></label>
            <label className="field"><span className="lbl">Fim</span><input className="input" type="time" value={f.end_time} onChange={set("end_time")} /></label>
          </div>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">Quantas pessoas</span><input className="input" type="number" min={1} value={f.slots} onChange={set("slots")} /></label>
          <label className="field"><span className="lbl">Diária (R$)</span><input className="input" type="number" min={5} step="5" value={f.daily_rate} onChange={set("daily_rate")} /></label>
        </div>
        <label className="field"><span className="lbl">Profissionais de reserva (opcional)</span>
          <input className="input" type="number" min={0} max={20} value={f.reserve_slots} onChange={set("reserve_slots")} />
          <small className="muted">Ficam disponíveis no horário e assumem se alguém cancelar ou faltar. Cada reserva custa uma parte da diária, paga mesmo sem acionamento.</small></label>
        <label className="field"><span className="lbl">O que precisa ser feito (opcional)</span>
          <input className="input" value={f.description} onChange={set("description")} maxLength={500}
            placeholder="Ex.: atendimento no balcão e reposição de vitrine" /></label>
        <label className="field"><span className="lbl">Orientações do local (opcional)</span>
          <input className="input" value={f.site_notes} onChange={set("site_notes")} maxLength={1000}
            placeholder="Ex.: apresentar-se na recepção; sapato fechado por norma de segurança" /></label>
        <p className="muted small">Descreva o serviço e o local. A vaga não leva metas, pausas impostas nem a quem a
          pessoa se reporta: o profissional é autônomo.</p>
        <fieldset className="fill-mode">
          <legend className="lbl">Como preencher</legend>
          <label className={f.fill_mode === "instant" ? "on" : ""}><input type="radio" name="fill" checked={f.fill_mode === "instant"} onChange={() => setF({ ...f, fill_mode: "instant" })} />
            <b>Aceite imediato</b><span>Os profissionais mais bem avaliados recebem primeiro; quem aceitar leva. Costuma preencher em minutos.</span></label>
          <label className={f.fill_mode === "review" ? "on" : ""}><input type="radio" name="fill" checked={f.fill_mode === "review"} onChange={() => setF({ ...f, fill_mode: "review" })} />
            <b>Escolher entre candidatos</b><span>Você recebe candidaturas e escolhe quem vai. Mais lento.</span></label>
        </fieldset>
        <p className="muted small">A Tavat retém 15% de comissão sobre a diária na conclusão do trabalho.</p>
        <Alert>{msg}</Alert>
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn">Publicar vaga</button></div>
      </form>
    </Modal>
  );
}

function OpportunityDetail({ tenantId, id, onClose }: { tenantId: string; id: string; onClose: () => void }) {
  const d = useApi<{ opportunity: OppRow & { description: string | null; fill_mode?: string; site_notes?: string | null;
    checkin_code?: string | null; reserve_slots?: number }; applicants: Applicant[]; candidates: Candidate[]; reserves: ReserveRow[] }>(
    `/tenants/${tenantId}/opportunities/${id}`);
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  const [review, setReview] = useState<string | null>(null);
  const [rating, setRating] = useState(5);
  async function run(path: string, body: object, ok: string) {
    setMsg(null);
    try { await api(path, { method: "POST", body: JSON.stringify(body) }); setMsg({ kind: "ok", text: ok }); d.reload(); }
    catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }
  const eng = (a: Applicant, action: string, ok: string, ask?: string) => {
    if (ask && !window.confirm(ask)) return;
    run(`/tenants/${tenantId}/engagements/${a.engagement_id}`, { action }, ok);
  };
  const now = Date.now();
  if (!d.data) return <Modal title="Vaga" onClose={onClose}><p className="muted">{d.error || "Carregando…"}</p></Modal>;
  const o = d.data.opportunity;
  return (
    <Modal title={o.title} onClose={onClose} wide>
      <p className="muted">{o.area} · {weekday(o.work_date)} {fmtDate(o.work_date)} · {o.start_time}–{o.end_time} · {o.city} · <b>{brl(o.daily_rate)}</b> · {o.slots} vaga(s)</p>
      {msg && <div style={{ marginTop: 10 }}><Alert kind={msg.kind}>{msg.text}</Alert></div>}
      {o.status !== "draft" && o.checkin_code && (
        <p className="small" style={{ marginTop: 8 }}>Código de chegada: <b style={{ fontSize: "1.2em", letterSpacing: 3 }}>{o.checkin_code}</b>
          <span className="muted"> · mostre a quem chegar se a localização não funcionar. Chegada a até 200 m da unidade é registrada sozinha.</span></p>)}
      {o.status === "draft" && <DraftReview tenantId={tenantId} o={o} onDone={(text) => { setMsg({ kind: "ok", text }); d.reload(); }}
        onError={(text) => setMsg({ kind: "err", text })} />}
      {o.status === "draft" ? null : o.fill_mode === "instant"
        ? <p className="muted small" style={{ marginTop: 10 }}><b>Aceite imediato:</b> os 10 profissionais mais bem avaliados recebem primeiro; aos 2 min, todos os compatíveis; aos 10 min, o feed. Quem aceitar primeiro leva, e você recebe um aviso.</p>
        : <h3 style={{ margin: "16px 0 8px" }}>Candidaturas</h3>}
      {o.status !== "draft" && o.fill_mode === "instant" && d.data.applicants.some((a) => a.engagement_id) && <h3 style={{ margin: "16px 0 8px" }}>Quem vai</h3>}
      {o.status === "draft" || (o.fill_mode === "instant" && !d.data.applicants.some((a) => a.engagement_id)) ? null : !d.data.applicants.length ? <p className="muted small">Ninguém se candidatou ainda.</p> : (
        <ul className="people">
          {d.data.applicants.filter((a) => o.fill_mode !== "instant" || a.engagement_id).map((a) => (
            <li key={a.application_id}>
              <div style={{ flex: 1 }}>
                <b>{a.display_name}</b> <span className="muted small">{stars(a.avg_rating)} · {a.jobs_done} trabalhos</span>
                {a.headline && <div className="small">{a.headline}</div>}
                {a.message && <div className="small muted">“{a.message}”</div>}
                {a.phone && <div className="small">WhatsApp: {a.phone}</div>}
                {a.check_in_at && <div className="small">Chegou {hhmm(a.check_in_at)}{a.check_in_method === "code" ? " (código)" : a.check_in_method === "geo" ? " (localização)" : a.check_in_method === "company" ? " (confirmado por você)" : ""}{a.late ? " · com atraso" : ""}
                  {a.worked_minutes != null && ` · ${Math.floor(a.worked_minutes / 60)}h${String(a.worked_minutes % 60).padStart(2, "0")} no local`}</div>}
                {!!a.company_owes && <div className="small">Valor devido ao profissional: <b>{brl(a.company_owes)}</b></div>}
                {a.engagement_status === "no_show" && <div className="small muted">Falta registrada {a.no_show_by === "system" ? "automaticamente (60 min sem chegada)" : "por você"}.</div>}
              </div>
              {a.status === "applied" && o.status === "open" && (
                <>
                  <button className="btn sm" onClick={() => run(`/tenants/${tenantId}/applications/${a.application_id}`, { decision: "accept" }, "Profissional confirmado.")}>Aceitar</button>
                  <button className="btn ghost sm" onClick={() => run(`/tenants/${tenantId}/applications/${a.application_id}`, { decision: "reject" }, "Candidatura recusada.")}>Recusar</button>
                </>
              )}
              {a.status === "rejected" && <span className="tag">Recusada</span>}
              {a.status === "withdrawn" && <span className="tag">Desistiu</span>}
              {a.engagement_id && (
                <>
                  <span className="tag ok">{ENG_STATUS[a.engagement_status ?? ""] ?? a.engagement_status}</span>
                  {a.engagement_status === "confirmed" && (
                    <button className="btn sm" onClick={() => eng(a, "check_in", "Chegada confirmada.")}>Confirmar chegada</button>)}
                  {a.engagement_status === "checked_in" && (<>
                    <button className="btn sm" onClick={() => eng(a, "complete", "Trabalho concluído.")}>Concluir</button>
                    <button className="btn ghost sm" onClick={() => eng(a, "dismiss", "Dispensa registrada.",
                      `Dispensar ${a.display_name}? A pessoa já chegou: a diária é devida por inteiro.`)}>Dispensar</button>
                  </>)}
                  {a.engagement_status === "confirmed" && (
                    <button className="btn ghost sm" disabled={!!a.no_show_from && now < Date.parse(a.no_show_from)}
                      title={a.no_show_from ? `Disponível a partir de ${hhmm(a.no_show_from)} (60 min após o início)` : undefined}
                      onClick={() => eng(a, "no_show", "Falta registrada.")}>Não veio</button>)}
                  {a.engagement_status === "confirmed" && (
                    <button className="btn ghost sm" onClick={() => eng(a, "cancel", "Cancelado. A vaga volta a ser oferecida.",
                      a.free_cancel_until && now > Date.parse(a.free_cancel_until)
                        ? `Cancelar com menos de 24 h? Você paga ${a.company_late_cancel_pct ?? 50}% da diária ao profissional.`
                        : `Cancelar a participação de ${a.display_name}? Sem custo: faltam mais de 24 h.`)}>Cancelar</button>)}
                  {a.engagement_status === "completed" && (
                    <button className="btn ghost sm" onClick={() => setReview(a.engagement_id)}>Avaliar</button>)}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {review && (
        <div className="row card" style={{ marginTop: 10 }}>
          <span>Nota</span>
          <select className="input" style={{ width: 90 }} value={rating} onChange={(e) => setRating(+e.target.value)}>
            {[5, 4, 3, 2, 1].map((n) => <option key={n}>{n}</option>)}
          </select>
          <button className="btn sm" onClick={() => { run(`/tenants/${tenantId}/engagements/${review}`, { action: "review", rating }, "Avaliação enviada."); setReview(null); }}>Enviar</button>
        </div>
      )}
      {(o.reserve_slots ?? 0) > 0 && o.status !== "draft" && (
        <>
          <h3 style={{ margin: "16px 0 8px" }}>Reservas ({d.data.reserves.filter((r) => ["reserved", "activation_pending", "activated", "expired"].includes(r.status)).length}/{o.reserve_slots})</h3>
          {!d.data.reserves.length ? <p className="muted small">Nenhum profissional de reserva ainda.</p> : (
            <ul className="people">
              {d.data.reserves.map((r) => (
                <li key={r.id}>
                  <div style={{ flex: 1 }}><b>{r.display_name}</b> <span className="muted small">reserva de {brl(r.fee)}{r.fee_due ? "" : " · sem custo"}</span></div>
                  <span className={`tag ${RES_STATUS[r.status]?.[1] ?? ""}`}>{RES_STATUS[r.status]?.[0] ?? r.status}</span>
                </li>
              ))}
            </ul>
          )}
          {d.data.reserves.some((r) => r.status === "reserved") && (
            <div className="row" style={{ marginTop: 8 }}>
              <button className="btn sm" onClick={() => run(`/tenants/${tenantId}/opportunities/${id}/reserves/activate`, {}, "Reserva acionada. A pessoa tem 30 min para responder.")}>Acionar reserva</button>
              <span className="muted small">Use quando alguém avisar que não vem. Cancelamentos e faltas já acionam sozinhos.</span>
            </div>
          )}
        </>
      )}
      <h3 style={{ margin: "16px 0 8px" }}>Profissionais compatíveis na região</h3>
      {!d.data.candidates.length ? <p className="muted small">Nenhum profissional disponível com essa área, dia e distância.</p> : (
        <ul className="people">
          {d.data.candidates.map((c) => (
            <li key={c.professional_id}>
              <div style={{ flex: 1 }}><b>{c.display_name}</b> <span className="muted small">{stars(c.avg_rating)} · {c.jobs_done} trabalhos{c.distance_km != null ? ` · ${c.distance_km} km` : ""}</span>
                {c.headline && <div className="small">{c.headline}</div>}</div>
              {c.applied ? <span className="tag acc">Candidatou-se</span> : <span className="muted small">vê a vaga no app</span>}
            </li>
          ))}
        </ul>
      )}
      {o.status === "open" && (
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
          <button className="btn ghost sm" onClick={() => run(`/tenants/${tenantId}/opportunities/${id}/cancel`, {}, "Vaga cancelada.")}>Cancelar vaga</button>
        </div>
      )}
    </Modal>
  );
}

/* ============================================================ profissional (perfil; o app fica em pro.tsx) */
export type ProProfileData = Profile;
/* Rascunho vindo da escala: a empresa decide o valor e as orientações e escolhe publicar (ou descartar). */
function DraftReview({ tenantId, o, onDone, onError }: {
  tenantId: string; o: OppRow & { description: string | null; fill_mode?: string; site_notes?: string | null };
  onDone: (text: string) => void; onError: (text: string) => void;
}) {
  const [f, setF] = useState({ title: o.title, description: o.description ?? "", site_notes: o.site_notes ?? "",
    daily_rate: o.daily_rate, slots: o.slots, start_time: o.start_time.slice(0, 5), end_time: o.end_time.slice(0, 5),
    fill_mode: (o.fill_mode ?? "instant") as "instant" | "review", reserve_slots: (o as { reserve_slots?: number }).reserve_slots ?? 0 });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setF({ ...f, [k]: e.target.type === "number" ? +e.target.value : e.target.value });
  const base = `/tenants/${tenantId}/opportunities/${o.id}`;
  async function save() {
    await api(base, { method: "PATCH", body: JSON.stringify({ ...f, description: f.description.trim() || null,
      site_notes: f.site_notes.trim() || null }) });
  }
  async function run(kind: "save" | "publish" | "discard") {
    setBusy(true);
    try {
      if (kind === "discard") {
        await api(`${base}/cancel`, { method: "POST", body: "{}" });
        return onDone("Rascunho descartado. Nenhum profissional foi avisado.");
      }
      await save();
      if (kind === "save") return onDone("Rascunho salvo.");
      const r = await api<{ notified: number }>(`${base}/publish`, { method: "POST", body: "{}" });
      onDone(`Vaga publicada. ${r.notified} profissional(is) avisado(s).`);
    } catch (e) { onError(errMsg(e)); } finally { setBusy(false); }
  }
  return (
    <div className="card" style={{ marginTop: 12 }}>
      <h3>Revisar antes de publicar{" "}
        {o.gap_kind && <span className={`tag ${GAP_KIND[o.gap_kind].tag}`}>Lacuna {GAP_KIND[o.gap_kind].label.toLowerCase()}</span>}</h3>
      <p className="muted small" style={{ margin: "4px 0 10px" }}>Este rascunho veio da escala. Publicar é uma escolha
        sua: confira o serviço e o valor. {o.gap_kind ? GAP_KIND[o.gap_kind].help : ""}
        {o.gap_kind === "structural" ? " Se a falta se repete toda semana, o caminho é ter alguém na equipe." : ""}</p>
      <label className="field"><span className="lbl">Título</span>
        <input className="input" value={f.title} onChange={set("title")} minLength={3} maxLength={120} /></label>
      <div className="two">
        <label className="field"><span className="lbl">Diária (R$)</span>
          <input className="input" type="number" min={5} step="5" value={f.daily_rate} onChange={set("daily_rate")} /></label>
        <label className="field"><span className="lbl">Quantas pessoas</span>
          <input className="input" type="number" min={1} value={f.slots} onChange={set("slots")} /></label>
      </div>
      <label className="field"><span className="lbl">Profissionais de reserva (opcional)</span>
        <input className="input" type="number" min={0} max={20} value={f.reserve_slots} onChange={set("reserve_slots")} /></label>
      <div className="two">
        <label className="field"><span className="lbl">Início</span><input className="input" type="time" value={f.start_time} onChange={set("start_time")} /></label>
        <label className="field"><span className="lbl">Fim</span><input className="input" type="time" value={f.end_time} onChange={set("end_time")} /></label>
      </div>
      <label className="field"><span className="lbl">O que precisa ser feito</span>
        <input className="input" value={f.description} onChange={set("description")} maxLength={500} /></label>
      <label className="field"><span className="lbl">Orientações do local (opcional)</span>
        <input className="input" value={f.site_notes} onChange={set("site_notes")} maxLength={1000}
          placeholder="Ex.: apresentar-se na recepção; sapato fechado por norma de segurança" /></label>
      <fieldset className="fill-mode">
        <legend className="lbl">Como preencher</legend>
        <label className={f.fill_mode === "instant" ? "on" : ""}><input type="radio" name="dfill" checked={f.fill_mode === "instant"} onChange={() => setF({ ...f, fill_mode: "instant" })} />
          <b>Aceite imediato</b><span>Quem aceitar primeiro leva.</span></label>
        <label className={f.fill_mode === "review" ? "on" : ""}><input type="radio" name="dfill" checked={f.fill_mode === "review"} onChange={() => setF({ ...f, fill_mode: "review" })} />
          <b>Escolher entre candidatos</b><span>Você escolhe quem vai.</span></label>
      </fieldset>
      <div className="row" style={{ justifyContent: "flex-end", marginTop: 8 }}>
        <button className="btn ghost" disabled={busy} onClick={() => run("discard")}>Descartar</button>
        <button className="btn ghost" disabled={busy} onClick={() => run("save")}>Salvar rascunho</button>
        <button className="btn" disabled={busy} onClick={() => run("publish")}>Publicar vaga</button>
      </div>
    </div>
  );
}

type Profile = { headline: string | null; bio: string | null; city: string; state: string; max_distance_km: number;
  daily_rate: number | null; hourly_rate: number | null; status: string; areas: Area[];
  slots: { weekday: number; start_time: string; end_time: string }[]; share_availability: boolean;
  avg_rating: number | null; jobs_done: number; hide_below_rate?: boolean };

export function ProProfile({ current, onSaved }: { current: Profile | null; onSaved: () => void }) {
  const areas = useApi<Area[]>("/areas");
  const cities = useApi<{ name: string; state: string }[]>("/cities");
  const [f, setF] = useState(() => ({
    headline: current?.headline ?? "", city: current?.city ?? "", state: current?.state ?? "",
    max_distance_km: current?.max_distance_km ?? 15, daily_rate: current?.daily_rate ?? "",
    hide_below_rate: current ? !!current.hide_below_rate : true,
    area_ids: current?.areas.map((a) => a.id) ?? [] as number[],
    days: new Set(current?.slots.map((s) => s.weekday) ?? []),
    start: current?.slots[0]?.start_time ?? "08:00", end: current?.slots[0]?.end_time ?? "18:00",
    share: current?.share_availability ?? true, active: current ? current.status === "active" : true,
  }));
  const [msg, setMsg] = useState("");
  async function save(e: React.FormEvent) {
    e.preventDefault(); setMsg("");
    if (!f.area_ids.length) return setMsg("Escolha ao menos uma área.");
    try {
      await api("/me/professional", { method: "PUT", body: JSON.stringify({
        headline: f.headline || null, city: f.city, state: f.state, max_distance_km: f.max_distance_km,
        daily_rate: f.daily_rate === "" ? null : +f.daily_rate, area_ids: f.area_ids,
        slots: [...f.days].map((w) => ({ weekday: w, start_time: f.start, end_time: f.end })),
        share_availability: f.share, active: f.active, hide_below_rate: f.hide_below_rate }) });
      onSaved();
    } catch (err) { setMsg(errMsg(err)); }
  }
  return (
    <form className="card" onSubmit={save}>
      <label className="field"><span className="lbl">Como você se apresenta</span>
        <input className="input" value={f.headline} maxLength={120} placeholder="Ex.: Vendedora com experiência em shopping"
          onChange={(e) => setF({ ...f, headline: e.target.value })} /></label>
      <div className="two">
        <label className="field"><span className="lbl">Cidade</span>
          <select className="input" required value={`${f.city}|${f.state}`}
            onChange={(e) => { const [city, state] = e.target.value.split("|"); setF({ ...f, city, state }); }}>
            <option value="|">Escolha</option>
            {cities.data?.map((c) => <option key={c.name} value={`${c.name}|${c.state}`}>{c.name} · {c.state}</option>)}
          </select></label>
        <label className="field"><span className="lbl">Até quantos km de casa</span>
          <input className="input" type="number" min={1} max={500} value={f.max_distance_km}
            onChange={(e) => setF({ ...f, max_distance_km: +e.target.value })} /></label>
      </div>
      <span className="lbl">Áreas</span>
      <div className="chips" style={{ margin: "6px 0 14px" }}>
        {areas.data?.map((a) => (
          <button type="button" key={a.id} className={`chip ${f.area_ids.includes(a.id) ? "on" : ""}`}
            onClick={() => setF({ ...f, area_ids: f.area_ids.includes(a.id) ? f.area_ids.filter((x) => x !== a.id) : [...f.area_ids, a.id] })}>{a.name}</button>
        ))}
      </div>
      <span className="lbl">Dias livres</span>
      <div className="chips" style={{ margin: "6px 0 10px" }}>
        {WD.map((d, i) => (
          <button type="button" key={d} className={`chip ${f.days.has(i) ? "on" : ""}`}
            onClick={() => { const s = new Set(f.days); if (s.has(i)) s.delete(i); else s.add(i); setF({ ...f, days: s }); }}>{d}</button>
        ))}
      </div>
      <div className="two">
        <label className="field"><span className="lbl">Das</span><input className="input" type="time" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></label>
        <label className="field"><span className="lbl">Até</span><input className="input" type="time" value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} /></label>
      </div>
      <label className="field"><span className="lbl">Sua diária mínima (R$, opcional)</span>
        <input className="input" type="number" min={0} step="5" value={f.daily_rate}
          onChange={(e) => setF({ ...f, daily_rate: e.target.value === "" ? "" : +e.target.value })} /></label>
      <label className="ck"><input type="checkbox" checked={f.hide_below_rate} disabled={f.daily_rate === ""}
        onChange={(e) => setF({ ...f, hide_below_rate: e.target.checked })} /> Não me mostrar vagas abaixo da minha diária mínima</label>
      <label className="ck"><input type="checkbox" checked={f.share} onChange={(e) => setF({ ...f, share: e.target.checked })} /> Compartilhar minha disponibilidade com empresas no marketplace</label>
      <label className="ck"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> Estou disponível para receber vagas</label>
      <p className="muted small" style={{ margin: "8px 0" }}>Empresas onde você tem carteira assinada não aparecem para você no marketplace (regra da CLT).</p>
      <Alert>{msg}</Alert>
      <button className="btn full">Salvar perfil</button>
    </form>
  );
}
