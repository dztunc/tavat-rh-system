"use client";

// App do profissional (Renda extra), no formato do design do marketplace: celular primeiro,
// cabeçalho escuro, vagas em cartões, oferta em destaque, linha do tempo do trabalho e ganhos.
// Ligado à API de hoje: a vaga é por candidatura (a empresa escolhe). O aceite imediato com
// contagem regressiva está em docs/marketplace-regras.md e ainda não existe no servidor.
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { ProProfile, type ProProfileData } from "./marketplace";
import { Alert, brl, errMsg, fmtDate, useApi, weekday } from "./ui";
import { ProVerification, ProVerifyBanner } from "./verification";

type Feed = { opportunity_id: string; company: string; title: string; description: string | null; area: string;
  work_date: string; start_time: string; end_time: string; daily_rate: number; city: string; distance_km: number | null;
  slots_left: number; application_status: string | null; fill_mode: "instant" | "review"; offered: boolean;
  exclusive_until: string | null; site_notes?: string | null };
type Job = { engagement_id: string; status: string; company: string; title: string; work_date: string;
  start_time: string; end_time: string; city: string; agreed_rate: number; reviewed: boolean; undo_until: string | null;
  cancelled_by: string | null; check_in_at?: string | null; check_out_at?: string | null; late?: boolean;
  company_owes?: number; starts_at?: string; checkin_opens_at?: string; geo_checkin?: boolean;
  free_cancel_until?: string };
type ReserveOffer = { opportunity_id: string; company: string; title: string; area: string; work_date: string;
  start_time: string; end_time: string; daily_rate: number; fee: number; city: string; distance_km: number | null;
  reserves_left: number; release_until: string; activation_until: string };
type Reserve = { reserve_id: string; opportunity_id: string; status: string; fee: number; fee_due: number; company: string;
  title: string; work_date: string; start_time: string; end_time: string; city: string; release_until: string;
  respond_until: string | null };
const RES_ST: Record<string, [string, string]> = {
  reserved: ["De reserva", "acc"], activation_pending: ["Acionada: responda", "warn"], activated: ["Virou trabalho", "ok"],
  released: ["Liberada", ""], declined: ["Não atendida", ""], expired: ["Encerrada, valor seu", "ok"],
};
const dt = (iso: string) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

/** Segundos que faltam até `iso` (atualiza a cada segundo); null quando já passou. */
function useLeft(iso: string | null) {
  const calc = () => (iso ? Math.max(0, Math.round((Date.parse(iso) - Date.now()) / 1000)) : 0);
  const [left, setLeft] = useState(calc);
  useEffect(() => {
    setLeft(calc());
    if (!iso) return;
    const t = window.setInterval(() => setLeft(calc()), 1000);
    return () => window.clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [iso]);
  return iso && left > 0 ? left : null;
}
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

type Tab = "feed" | "jobs" | "money" | "me";
type Filter = "best" | "today" | "weekend" | "near" | "rate";

const P: Record<string, string> = {
  bolt: "M13 2 3 14h9l-1 8 10-12h-9z",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  wallet: "M3 7a2 2 0 0 1 2-2h14v4M3 7v11a2 2 0 0 0 2 2h16V9H5a2 2 0 0 1-2-2zM17 14h.01",
  user: "M20 21a8 8 0 0 0-16 0M12 13a5 5 0 1 0 0-10 5 5 0 0 0 0 10z",
  pin: "M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12zM12 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z",
  check: "M20 6 9 17l-5-5",
  back: "M15 18l-6-6 6-6",
  star: "M12 3l2.8 5.7 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.2l1-6.2L3 9.6l6.2-.9z",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16v-4M12 8h.01",
};
function I({ n, s = 18 }: { n: string; s?: number }) {
  return <svg width={s} height={s} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={P[n]} /></svg>;
}

const hm = (t: string) => t.slice(0, 5);
const todayIso = () => new Date().toLocaleDateString("sv-SE");
function dayLabel(iso: string) {
  const t = new Date(); t.setHours(0, 0, 0, 0);
  const [y, m, d] = iso.split("-").map(Number);
  const diff = Math.round((new Date(y, m - 1, d).getTime() - t.getTime()) / 86400000);
  if (diff === 0) return "Hoje";
  if (diff === 1) return "Amanhã";
  return `${weekday(iso)} ${fmtDate(iso)}`;
}
function hours(a: string, b: string) {
  const [h1, m1] = a.split(":").map(Number), [h2, m2] = b.split(":").map(Number);
  return Math.max(0, (h2 * 60 + m2 - h1 * 60 - m1) / 60);
}
function weekRange(): [string, string] {
  const d = new Date(); d.setHours(0, 0, 0, 0);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  const a = d.toLocaleDateString("sv-SE");
  d.setDate(d.getDate() + 6);
  return [a, d.toLocaleDateString("sv-SE")];
}
const isWeekend = (iso: string) => { const [y, m, d] = iso.split("-").map(Number); const w = new Date(y, m - 1, d).getDay(); return w === 0 || w === 6; };

const JOB_ST: Record<string, [string, string]> = {
  confirmed: ["Confirmado", "ok"], checked_in: ["Em trabalho", "acc"], completed: ["Concluído", "ok"],
  no_show: ["Não compareceu", "bad"], cancelled: ["Cancelado", ""],
};

export function ProfessionalApp({ name, start }: { name: string; start?: string }) {
  const prof = useApi<{ profile: ProProfileData | null }>("/me/professional");
  const jobs = useApi<Job[]>("/me/engagements");
  const reserves = useApi<Reserve[]>("/me/reserves");
  const [tab, setTab] = useState<Tab>("feed");
  const [offer, setOffer] = useState<Feed | null>(null);
  const [job, setJob] = useState<string | null>(null);
  const [verify, setVerify] = useState(start === "verificacao");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  if (!prof.data) return <p className="muted">{prof.error || "Carregando…"}</p>;
  const p = prof.data.profile;

  if (!p) {
    return (
      <div className="pa">
        <section className="pa-hero">
          <div className="pa-hello"><small>Olá, {name.split(" ")[0]}</small><b>Renda extra com a Tavat</b></div>
          <p className="pa-hero-p">Monte seu perfil para receber vagas de diária perto de você. Leva 2 minutos.</p>
        </section>
        <div className="pa-body"><ProProfile current={null} onSaved={() => prof.reload()} /></div>
      </div>
    );
  }

  const active = p.status === "active";
  const done = (jobs.data ?? []).filter((j) => j.status === "completed");
  const [w0, w1] = weekRange();
  const week = done.filter((j) => j.work_date >= w0 && j.work_date <= w1).reduce((s, j) => s + j.agreed_rate, 0);

  async function toggle() {
    if (!p || p.status === "blocked") return;
    setBusy(true); setErr("");
    try {
      await api("/me/professional", { method: "PUT", body: JSON.stringify({
        headline: p.headline, bio: p.bio, city: p.city, state: p.state, max_distance_km: p.max_distance_km,
        daily_rate: p.daily_rate, hourly_rate: p.hourly_rate, area_ids: p.areas.map((a) => a.id),
        slots: p.slots.map((s) => ({ weekday: s.weekday, start_time: hm(s.start_time), end_time: hm(s.end_time) })),
        share_availability: p.share_availability, active: !active }) });
      await prof.reload();
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }

  const openJob = job ? (jobs.data ?? []).find((j) => j.engagement_id === job) : undefined;

  return (
    <div className="pa">
      {offer ? (
        <Offer o={offer} onClose={() => setOffer(null)} onApplied={() => { setOffer(null); jobs.reload(); }} />
      ) : verify ? (
        <div className="pa-body"><ProVerification onBack={() => setVerify(false)} /></div>
      ) : openJob ? (
        <JobDetail j={openJob} onBack={() => setJob(null)} onChange={() => jobs.reload()} />
      ) : (
        <>
          {tab === "feed" && (
            <section className="pa-hero">
              <div className="pa-row">
                <div className="pa-hello"><small>Olá, {name.split(" ")[0]}</small><b>Vagas perto de você</b></div>
                <button type="button" className={`pa-avail${active ? " on" : ""}`} onClick={toggle} disabled={busy || p.status === "blocked"}
                  aria-pressed={active} title={active ? "Pausar: você deixa de ver vagas" : "Voltar a receber vagas"}>
                  {p.status === "blocked" ? "Bloqueado" : active ? "Disponível" : "Pausado"}<span />
                </button>
              </div>
              <div className="pa-stats">
                <div><small>Esta semana</small><b>{brl(week)}</b></div>
                <div><small>Sua nota</small><b>{p.avg_rating == null ? "novo" : `★ ${p.avg_rating.toFixed(1).replace(".", ",")}`} · {p.jobs_done} {p.jobs_done === 1 ? "trabalho" : "trabalhos"}</b></div>
              </div>
            </section>
          )}
          <div className="pa-body">
            <Alert>{err}</Alert>
            {tab === "feed" && <ProVerifyBanner onOpen={() => setVerify(true)} />}
            {tab === "feed" && <ReserveAlert list={reserves.data} onOpen={() => setTab("jobs")} />}
            {tab === "feed" && (active ? <><FeedList onOpen={setOffer} /><ReserveFeed onDone={() => reserves.reload()} /></> : (
              <div className="pa-empty"><b>Você está pausado.</b><span>Toque em "Pausado" no topo para voltar a receber vagas.</span></div>
            ))}
            {tab === "jobs" && <MyReserves list={reserves.data} onChange={() => { reserves.reload(); jobs.reload(); }} />}
            {tab === "jobs" && <JobList jobs={jobs.data} error={jobs.error} onOpen={setJob} />}
            {tab === "money" && <Money jobs={jobs.data ?? []} />}
            {tab === "me" && (
              <>
                <div className="pa-me">
                  <div className="pa-av">{name.split(" ").map((x) => x[0]).slice(0, 2).join("")}</div>
                  <div><b>{name}</b><small>{p.city} · até {p.max_distance_km} km · {p.areas.map((a) => a.name).join(", ")}</small></div>
                </div>
                <button type="button" className="v-banner plain" onClick={() => setVerify(true)}>
                  <b>Verificação de identidade</b><span>Documento com foto, selfie e comprovante de endereço.</span>
                </button>
                <ProProfile current={p} onSaved={() => { prof.reload(); setTab("feed"); }} />
              </>
            )}
          </div>
        </>
      )}
      {!offer && (
        <nav className="pa-tabs" aria-label="Renda extra">
          {([["feed", "Vagas", "bolt"], ["jobs", "Trabalhos", "list"], ["money", "Ganhos", "wallet"], ["me", "Perfil", "user"]] as const).map(([k, l, ic]) => (
            <button key={k} type="button" className={tab === k && !openJob ? "on" : ""} aria-current={tab === k ? "page" : undefined}
              onClick={() => { setJob(null); setVerify(false); setTab(k); }}>
              <I n={ic} s={22} />{l}
              {k === "jobs" && ((jobs.data ?? []).some((j) => j.status === "confirmed")
                || (reserves.data ?? []).some((r) => r.status === "activation_pending")) && <i className="pa-dot" />}
            </button>
          ))}
        </nav>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- vagas
function FeedList({ onOpen }: { onOpen: (o: Feed) => void }) {
  const feed = useApi<Feed[]>("/me/opportunities");
  const [f, setF] = useState<Filter>("best");
  const list = useMemo(() => {
    const all = (feed.data ?? []).slice();
    const today = todayIso();
    const score = (o: Feed) => o.daily_rate / Math.max(1, hours(o.start_time, o.end_time)) * 10 - (o.distance_km ?? 10) * 2
      + (o.work_date === today ? 15 : 0) - Math.max(0, (Date.parse(o.work_date) - Date.now()) / 86400000);
    switch (f) {
      case "today": return all.filter((o) => o.work_date === today);
      case "weekend": return all.filter((o) => isWeekend(o.work_date));
      case "near": return all.sort((a, b) => (a.distance_km ?? 999) - (b.distance_km ?? 999));
      case "rate": return all.sort((a, b) => b.daily_rate - a.daily_rate);
      // oferta feita a esta pessoa (exclusividade da onda 1) vem sempre primeiro
      default: return all.sort((a, b) => Number(b.offered && !b.application_status) - Number(a.offered && !a.application_status) || score(b) - score(a));
    }
  }, [feed.data, f]);

  return (
    <>
      <div className="pa-chips" role="group" aria-label="Ordenar e filtrar vagas">
        {([["best", "Melhores"], ["today", "Hoje"], ["weekend", "Fim de semana"], ["near", "Mais perto"], ["rate", "Maior valor"]] as const).map(([k, l]) => (
          <button key={k} type="button" className={f === k ? "on" : ""} aria-pressed={f === k} onClick={() => setF(k)}>{l}</button>
        ))}
      </div>
      {!feed.data && <p className="muted">{feed.error || "Buscando vagas…"}</p>}
      {feed.data && !list.length && (
        <div className="pa-empty"><b>{feed.data.length ? "Nada com esse filtro." : "Nenhuma vaga compatível agora."}</b>
          <span>{feed.data.length ? "Tente outro filtro." : "Confira suas áreas, seus dias livres e a distância em Perfil."}</span></div>
      )}
      <div className="pa-list">
        {list.map((o) => {
          const mine = o.application_status;
          return (
            <article key={o.opportunity_id} className={`pa-card${o.work_date === todayIso() ? " today" : ""}`}>
              <div className="pa-card-top">
                {o.work_date === todayIso() ? <span className="pa-badge today">HOJE</span> : <span className="pa-badge">{o.area.toUpperCase()}</span>}
                {o.fill_mode === "instant" && <span className="pa-badge acc">{o.offered ? "PARA VOCÊ" : "ACEITE NA HORA"}</span>}
                {o.slots_left <= 2 && o.slots_left > 0 && <span className="pa-badge warn">{o.slots_left === 1 ? "ÚLTIMA VAGA" : "2 VAGAS"}</span>}
                <span className="pa-sp" />
                {o.distance_km != null && <span className="pa-dist"><I n="pin" s={13} />{o.distance_km.toLocaleString("pt-BR")} km</span>}
              </div>
              <div className="pa-card-mid">
                <div><h3>{o.title}</h3><small>{o.company} · {o.city}</small></div>
                <div className="pa-rate"><b>{brl(o.daily_rate).replace(",00", "")}</b><small>por dia</small></div>
              </div>
              <div className="pa-when"><I n="clock" s={14} />{dayLabel(o.work_date)} · {hm(o.start_time)}–{hm(o.end_time)}</div>
              {mine
                ? <div className={`pa-state ${mine}`}>{mine === "applied" ? "Candidatura enviada · a empresa está escolhendo" : mine === "accepted" ? "Você foi escolhido(a)! Veja em Trabalhos" : mine === "rejected" ? "A empresa escolheu outra pessoa" : "Candidatura retirada"}</div>
                : <button type="button" className="pa-cta" onClick={() => onOpen(o)}>{o.fill_mode === "instant" ? "Ver e aceitar" : "Ver vaga"}</button>}
            </article>
          );
        })}
      </div>
    </>
  );
}

function Offer({ o, onClose, onApplied }: { o: Feed; onClose: () => void; onApplied: () => void }) {
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState(false);
  const [eng, setEng] = useState<{ id: string; until: string } | null>(null);
  const exclusive = useLeft(o.exclusive_until);
  const undoLeft = useLeft(eng?.until ?? null);
  const instant = o.fill_mode === "instant";
  const h = hours(o.start_time, o.end_time);
  async function accept() {
    setBusy(true); setErr("");
    try {
      const r = await api<{ engagement_id: string; undo_seconds: number }>(`/opportunities/${o.opportunity_id}/accept`, { method: "POST" });
      setEng({ id: r.engagement_id, until: new Date(Date.now() + r.undo_seconds * 1000).toISOString() });
      setOk(true);
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }
  async function undo() {
    if (!eng) return;
    setBusy(true); setErr("");
    try { await api(`/me/engagements/${eng.id}/undo`, { method: "POST" }); onApplied(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }
  async function decline() {
    await api(`/opportunities/${o.opportunity_id}/decline`, { method: "POST" }).catch(() => {});
    onApplied();
  }
  async function apply() {
    setBusy(true); setErr("");
    try {
      await api(`/opportunities/${o.opportunity_id}/apply`, { method: "POST", body: JSON.stringify({ message: msg.trim() || null }) });
      setOk(true);
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }
  return (
    <div className="pa-offer" role="dialog" aria-modal="true" aria-label={`Vaga: ${o.title}`}>
      <button type="button" className="pa-offer-x" onClick={onClose} aria-label="Voltar para as vagas"><I n="back" s={22} /></button>
      <div className="pa-offer-top">
        <div className="pa-ring"><div><b>{o.slots_left}</b><small>{o.slots_left === 1 ? "vaga" : "vagas"}</small></div></div>
        <span>{o.area} · {dayLabel(o.work_date)}</span>
      </div>
      <section className="pa-sheet">
        <div className="pa-sheet-h">
          <div><small>Diária</small><b>{brl(o.daily_rate)}</b></div>
          {o.slots_left <= 2 && <span className="tag warn">{o.slots_left === 1 ? "Última vaga" : "Restam 2"}</span>}
        </div>
        <h2>{o.title}</h2>
        <div className="pa-line"><span><I n="shield" s={17} /></span><div><b>{o.company}</b><small>Empresa verificada pela Tavat (CNPJ e responsáveis conferidos)</small></div></div>
        <div className="pa-line"><span><I n="clock" s={17} /></span><div><b>{dayLabel(o.work_date)} · {hm(o.start_time)}–{hm(o.end_time)}</b><small>{h.toLocaleString("pt-BR")} h no local{h > 6 ? ", com intervalo" : ""}</small></div></div>
        <div className="pa-line"><span><I n="pin" s={17} /></span><div><b>{o.distance_km != null ? `${o.distance_km.toLocaleString("pt-BR")} km de você` : o.city}</b><small>{o.city} · o endereço completo aparece {instant ? "quando você aceitar" : "quando a empresa escolher você"}</small></div></div>
        {o.description && <p className="pa-desc">{o.description}</p>}
        {o.site_notes && <p className="pa-desc"><b>Orientações do local:</b> {o.site_notes}</p>}
        {instant ? (ok ? (
          <>
            <div className="pa-ok"><I n="check" /><div><b>Trabalho confirmado!</b><span>Ele já está em Trabalhos, com o endereço. Lembramos você 24 h e 2 h antes.</span></div></div>
            {err && <Alert>{err}</Alert>}
            {undoLeft && <button type="button" className="pa-later" onClick={undo} disabled={busy}>Desfazer sem penalidade ({mmss(undoLeft)})</button>}
          </>
        ) : (
          <>
            {exclusive && <p className="pa-excl"><I n="bolt" s={14} />Só você e poucos outros veem esta vaga por mais <b>{mmss(exclusive)}</b>.</p>}
            {err && <Alert>{err}</Alert>}
            <button type="button" className="pa-go" onClick={accept} disabled={busy}>{busy ? "Confirmando…" : `Aceitar por ${brl(o.daily_rate)}`}</button>
            <p className="pa-note"><I n="info" s={14} />Quem aceitar primeiro leva. Você pode desfazer em até 5 minutos sem penalidade.</p>
          </>
        )) : ok ? (
          <div className="pa-ok"><I n="check" /><div><b>Candidatura enviada!</b><span>A empresa escolhe entre os candidatos. Se for você, a vaga aparece em Trabalhos.</span></div></div>
        ) : (
          <>
            <label className="pa-msg"><span>Mensagem para a empresa (opcional)</span>
              <textarea rows={2} maxLength={500} value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="Ex.: Já trabalhei 2 anos em loja de shopping." /></label>
            {err && <Alert>{err}</Alert>}
            <button type="button" className="pa-go" onClick={apply} disabled={busy}>{busy ? "Enviando…" : "Quero essa vaga"}</button>
            <p className="pa-note"><I n="info" s={14} />Nesta vaga a empresa escolhe entre os candidatos.</p>
          </>
        )}
        {ok ? <button type="button" className="pa-later" onClick={onApplied}>Voltar para as vagas</button>
          : <button type="button" className="pa-later" onClick={instant && o.offered ? decline : onClose}>{instant && o.offered ? "Não posso" : "Agora não"}</button>}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------- trabalhos
function JobList({ jobs, error, onOpen }: { jobs: Job[] | null; error: string; onOpen: (id: string) => void }) {
  if (!jobs) return <p className="muted">{error || "Carregando…"}</p>;
  if (!jobs.length) return <div className="pa-empty"><b>Nenhum trabalho ainda.</b><span>Quando uma empresa escolher você, o trabalho aparece aqui.</span></div>;
  const today = todayIso();
  const next = jobs.filter((j) => ["confirmed", "checked_in"].includes(j.status)).sort((a, b) => a.work_date.localeCompare(b.work_date));
  const past = jobs.filter((j) => !["confirmed", "checked_in"].includes(j.status));
  const row = (j: Job) => (
    <button key={j.engagement_id} type="button" className="pa-job" onClick={() => onOpen(j.engagement_id)}>
      <div className="pa-job-d"><b>{fmtDate(j.work_date, { day: "2-digit" })}</b><small>{weekday(j.work_date)}</small></div>
      <div className="pa-job-b"><b>{j.title}</b><small>{j.company} · {hm(j.start_time)}–{hm(j.end_time)}</small></div>
      <div className="pa-job-r"><b>{brl(j.agreed_rate).replace(",00", "")}</b>
        <span className={`tag ${JOB_ST[j.status]?.[1] ?? ""}`}>{j.work_date === today && j.status === "confirmed" ? "Hoje"
          : j.status === "cancelled" && j.cancelled_by ? (j.cancelled_by === "professional" ? "Você desistiu" : j.cancelled_by === "company" ? "Cancelado pela empresa" : "Cancelado")
          : JOB_ST[j.status]?.[0] ?? j.status}</span>
        {j.status === "completed" && !j.reviewed && <span className="tag warn">Avaliar</span>}
        {!!j.company_owes && <span className="tag ok">Você recebe {brl(j.company_owes)}</span>}
      </div>
    </button>
  );
  return (
    <>
      {next.length > 0 && <><h3 className="pa-h">Próximos</h3><div className="pa-jobs">{next.map(row)}</div></>}
      {past.length > 0 && <><h3 className="pa-h">Anteriores</h3><div className="pa-jobs">{past.map(row)}</div></>}
    </>
  );
}

function JobDetail({ j, onBack, onChange }: { j: Job; onBack: () => void; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [rating, setRating] = useState(0);
  const [out, setOut] = useState(false);
  const [code, setCode] = useState("");
  const [askCode, setAskCode] = useState(!j.geo_checkin);
  const [cancel, setCancel] = useState(false);
  const undoLeft = useLeft(j.undo_until);
  const opensLeft = useLeft(j.checkin_opens_at ?? null);
  const lateCancel = !!j.free_cancel_until && Date.now() > Date.parse(j.free_cancel_until);
  async function checkIn(body: { lat?: number; lng?: number; code?: string }) {
    setBusy(true); setErr("");
    try {
      await api(`/me/engagements/${j.engagement_id}/check-in`, { method: "POST", body: JSON.stringify(body) });
      onChange();
    } catch (e) { setErr(errMsg(e)); setAskCode(true); } finally { setBusy(false); }
  }
  function arrive() {
    if (askCode || !navigator.geolocation) return checkIn({ code });
    setBusy(true); setErr("");
    navigator.geolocation.getCurrentPosition(
      (pos) => { setBusy(false); checkIn({ lat: pos.coords.latitude, lng: pos.coords.longitude }); },
      () => { setBusy(false); setAskCode(true); setErr("Não conseguimos sua localização. Use o código que o gerente mostra."); },
      { enableHighAccuracy: true, timeout: 15000 });
  }
  async function doCancel() {
    setBusy(true); setErr("");
    try { await api(`/me/engagements/${j.engagement_id}/cancel`, { method: "POST", body: "{}" }); onChange(); onBack(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }
  async function undo() {
    setBusy(true); setErr("");
    try { await api(`/me/engagements/${j.engagement_id}/undo`, { method: "POST" }); onChange(); onBack(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }
  async function act(action: string, r?: number) {
    setBusy(true); setErr("");
    try {
      await api(`/me/engagements/${j.engagement_id}`, { method: "POST", body: JSON.stringify({ action, rating: r }) });
      if (action === "check_out") setOut(true);
      onChange();
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }
  const st = j.status;
  const steps: [boolean, boolean, string, string][] = [
    [true, false, "Vaga confirmada", undoLeft ? `Você pode desfazer por mais ${mmss(undoLeft)}` : "O trabalho está na sua agenda"],
    [["checked_in", "completed"].includes(st), st === "confirmed", "Chegada",
      j.check_in_at ? `Registrada às ${new Date(j.check_in_at).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}${j.late ? " (com atraso)" : ""}`
        : "No local: pela localização (até 200 m) ou pelo código do gerente. Abre 15 min antes."],
    [out || st === "completed", st === "checked_in" && !out, "Saída", "Registra o horário em que você saiu"],
    [st === "completed", st === "checked_in" && out, "Concluído pela empresa", "A empresa confirma o trabalho"],
    [j.reviewed, st === "completed" && !j.reviewed, "Avaliação", "Você avalia a empresa, e ela avalia você"],
  ];
  return (
    <>
      <header className="pa-sub">
        <button type="button" onClick={onBack} aria-label="Voltar para os trabalhos"><I n="back" s={22} /></button>
        <b>{st === "completed" ? "Trabalho concluído" : st === "checked_in" ? "Em trabalho" : st === "confirmed" ? "Trabalho confirmado" : JOB_ST[st]?.[0]}</b>
        <span className={`tag ${JOB_ST[st]?.[1] ?? ""}`}>{JOB_ST[st]?.[0] ?? st}</span>
      </header>
      <div className="pa-body">
        {st === "confirmed" && <div className="pa-banner"><I n="check" /><span>A vaga é sua! Combine os detalhes com a empresa e chegue com 15 min de antecedência.</span></div>}
        {st === "confirmed" && undoLeft && (
          <button type="button" className="pa-later" onClick={undo} disabled={busy}>Desfazer sem penalidade ({mmss(undoLeft)})</button>)}
        <section className="pa-box">
          <div className="pa-card-mid"><div><h3>{j.title}</h3><small>{j.company} · {j.city}</small></div><div className="pa-rate"><b>{brl(j.agreed_rate).replace(",00", "")}</b><small>combinado</small></div></div>
          <div className="pa-when"><I n="clock" s={14} />{dayLabel(j.work_date)} · {hm(j.start_time)}–{hm(j.end_time)}</div>
        </section>
        <section className="pa-box">
          <h3 className="pa-h0">Seu dia</h3>
          <ol className="pa-steps">
            {steps.map(([d, cur, t, s]) => (
              <li key={t} className={d ? "done" : cur ? "cur" : ""}><span>{d && <I n="check" s={14} />}</span><div><b>{t}</b><small>{s}</small></div></li>
            ))}
          </ol>
        </section>
        <Alert>{err}</Alert>
        {st === "confirmed" && (
          <>
            {askCode && !opensLeft && (
              <label className="field"><span className="lbl">Código do gerente (4 dígitos)</span>
                <input className="input" inputMode="numeric" maxLength={4} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} /></label>
            )}
            <button type="button" className="pa-go" disabled={busy || !!opensLeft || (askCode && code.length !== 4)} onClick={arrive}>
              {opensLeft ? `Cheguei (abre ${j.checkin_opens_at ? dt(j.checkin_opens_at) : "15 min antes"})` : busy ? "Registrando…" : "Cheguei"}
            </button>
            {!opensLeft && j.geo_checkin && (
              <button type="button" className="pa-later" onClick={() => setAskCode(!askCode)}>{askCode ? "Usar minha localização" : "Usar o código do gerente"}</button>)}
            <p className="pa-note"><I n="info" s={14} />Sem chegada até 60 min depois do início, conta como falta: por 30 dias você não recebe as ofertas exclusivas da primeira onda.</p>
            {!undoLeft && !cancel && <button type="button" className="pa-later" onClick={() => setCancel(true)}>Não vou poder ir</button>}
            {!undoLeft && cancel && (
              <section className="pa-box">
                <h3 className="pa-h0">Cancelar este trabalho?</h3>
                <p className="small">{lateCancel
                  ? "Faltam menos de 24 h. Se cancelar agora, por 7 dias você não recebe as ofertas exclusivas da primeira onda. As outras vagas continuam abertas para você."
                  : "Faltam mais de 24 h: cancelar agora não tem consequência."}</p>
                <div className="row">
                  <button type="button" className="pa-go dark" disabled={busy} onClick={doCancel}>Cancelar o trabalho</button>
                  <button type="button" className="pa-later" onClick={() => setCancel(false)}>Voltar</button>
                </div>
              </section>
            )}
          </>
        )}
        {st === "cancelled" && !!j.company_owes && (
          <div className="pa-banner info"><I n="info" /><span>A empresa cancelou com menos de 24 h ou dispensou você na chegada. Você recebe {brl(j.company_owes)}.</span></div>)}
        {st === "checked_in" && !out && <button type="button" className="pa-go dark" disabled={busy} onClick={() => act("check_out")}>{busy ? "Registrando…" : "Encerrar o dia"}</button>}
        {st === "checked_in" && out && <div className="pa-empty"><b>Saída registrada.</b><span>Agora é com a empresa: ela confirma o trabalho e libera a avaliação.</span></div>}
        {st === "completed" && !j.reviewed && (
          <section className="pa-box">
            <h3 className="pa-h0">Como foi trabalhar em {j.company}?</h3>
            <div className="pa-stars" role="radiogroup" aria-label="Nota de 1 a 5">
              {[1, 2, 3, 4, 5].map((n) => (
                <button key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n} estrela${n > 1 ? "s" : ""}`}
                  className={n <= rating ? "on" : ""} onClick={() => setRating(n)}><I n="star" s={30} /></button>
              ))}
            </div>
            <button type="button" className="pa-go" disabled={!rating || busy} onClick={() => act("review", rating)}>Enviar avaliação</button>
          </section>
        )}
        {st === "completed" && j.reviewed && <div className="pa-empty"><b>Obrigado por avaliar.</b><span>O valor deste trabalho entra nos seus ganhos.</span></div>}
      </div>
    </>
  );
}

// ---------------------------------------------------------------- ganhos
type Earning = { date: string; company: string; title: string; kind: "trabalho" | "compensacao" | "reserva"; amount: number };
type Earnings = { year: number; items: Earning[]; companies: { company: string; total: number }[]; total: number; notice: string };
const EARN_KIND: Record<Earning["kind"], string> = { trabalho: "Trabalho", compensacao: "Compensação", reserva: "Reserva" };

function Money({ jobs }: { jobs: Job[] }) {
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const ex = useApi<Earnings>(`/me/earnings?year=${year}`);
  const next = jobs.filter((j) => ["confirmed", "checked_in"].includes(j.status));
  const month = new Date().toLocaleDateString("sv-SE").slice(0, 7);
  const items = ex.data?.items ?? [];
  const sum = (l: Earning[]) => l.reduce((s, i) => s + i.amount, 0);
  const inMonth = items.filter((i) => i.date.startsWith(month));
  const byMonth = new Map<string, Earning[]>();
  for (const i of items) byMonth.set(i.date.slice(0, 7), [...(byMonth.get(i.date.slice(0, 7)) ?? []), i]);
  function download() {
    const cell = (v: string) => (/[;"\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
    const lines = ["Data;Empresa;Trabalho;Tipo;Valor (R$)",
      ...items.map((i) => [fmtDate(i.date, { day: "2-digit", month: "2-digit", year: "numeric" }), i.company, i.title,
        EARN_KIND[i.kind], i.amount.toFixed(2).replace(".", ",")].map(cell).join(";"))];
    const url = URL.createObjectURL(new Blob(["\ufeff" + lines.join("\n")], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a"); a.href = url; a.download = `extrato-tavat-${year}.csv`; a.click();
    URL.revokeObjectURL(url);
  }
  return (
    <>
      <div className="pa-money">
        <div className="big"><small>Ganhos neste mês</small><b>{brl(year === thisYear ? sum(inMonth) : 0)}</b>
          <span>{year === thisYear ? inMonth.filter((i) => i.kind === "trabalho").length : 0} trabalho(s) concluído(s)</span></div>
        <div><small>A receber (agendados)</small><b>{brl(next.reduce((s, j) => s + j.agreed_rate, 0))}</b></div>
        <div><small>Total em {year}</small><b>{brl(ex.data?.total ?? 0)}</b></div>
      </div>
      <div className="row" style={{ gap: 8, margin: "4px 0 12px" }}>
        {[thisYear, thisYear - 1].map((y) => (
          <button key={y} type="button" className={`chip${year === y ? " on" : ""}`} onClick={() => setYear(y)}>{y}</button>))}
        <span style={{ flex: 1 }} />
        <button type="button" className="btn ghost sm" onClick={download} disabled={!items.length}>Baixar extrato</button>
      </div>
      <div className="pa-banner info"><I n="info" /><span>{ex.data?.notice ?? "Resumo dos valores registrados na Tavat."} O pagamento ainda é feito pela empresa, direto para você.</span></div>
      {ex.error && <Alert>{ex.error}</Alert>}
      {!!ex.data?.companies.length && (
        <section>
          <h3 className="pa-h">Por empresa em {year}</h3>
          <div className="pa-jobs">{ex.data.companies.map((c) => (
            <div key={c.company} className="pa-job static">
              <div className="pa-job-b"><b>{c.company}</b></div>
              <div className="pa-job-r"><b>{brl(c.total)}</b></div>
            </div>
          ))}</div>
        </section>
      )}
      {[...byMonth.entries()].sort((a, b) => b[0].localeCompare(a[0])).map(([m, l]) => (
        <section key={m}>
          <h3 className="pa-h">{new Date(`${m}-15`).toLocaleDateString("pt-BR", { month: "long", year: "numeric" })} · {brl(sum(l))}</h3>
          <div className="pa-jobs">{[...l].reverse().map((i, n) => (
            <div key={`${i.date}-${n}`} className="pa-job static">
              <div className="pa-job-d"><b>{fmtDate(i.date, { day: "2-digit" })}</b><small>{weekday(i.date)}</small></div>
              <div className="pa-job-b"><b>{i.title}</b><small>{i.company}{i.kind !== "trabalho" ? ` · ${EARN_KIND[i.kind]}` : ""}</small></div>
              <div className="pa-job-r"><b>{brl(i.amount)}</b></div>
            </div>
          ))}</div>
        </section>
      ))}
      {ex.data && !items.length && <div className="pa-empty"><b>Sem ganhos em {year}.</b><span>Trabalhos concluídos, compensações e reservas pagas aparecem aqui, por mês.</span></div>}
    </>
  );
}

// ---------------------------------------------------------------- reserva paga
/** Aviso no topo das vagas quando uma reserva foi acionada. */
function ReserveAlert({ list, onOpen }: { list: Reserve[] | null; onOpen: () => void }) {
  const r = (list ?? []).find((x) => x.status === "activation_pending");
  if (!r) return null;
  return (
    <button type="button" className="v-banner" onClick={onOpen}>
      <b>Sua reserva foi acionada: {r.title}</b>
      <span>{dayLabel(r.work_date)} às {hm(r.start_time)}. Responda até {r.respond_until ? dt(r.respond_until) : "logo"}.</span>
    </button>
  );
}

/** Vagas com reserva paga aberta: disponibilidade só no horário, paga mesmo sem acionamento. */
function ReserveFeed({ onDone }: { onDone: () => void }) {
  const feed = useApi<ReserveOffer[]>("/me/reserves/feed");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  if (!feed.data?.length) return null;
  async function take(id: string) {
    setBusy(id); setErr("");
    try { await api(`/opportunities/${id}/reserve`, { method: "POST" }); feed.reload(); onDone(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(""); }
  }
  return (
    <>
      <h3 className="pa-h">Reservas pagas</h3>
      <p className="pa-note"><I n="info" s={14} />Você fica disponível só no horário da vaga e recebe o valor da reserva mesmo se não for acionado. Pode liberar sem custo até 12 h antes. Se for acionado e não puder, o único efeito é não receber a reserva.</p>
      <Alert>{err}</Alert>
      <div className="pa-list">
        {feed.data.map((o) => (
          <article key={o.opportunity_id} className="pa-card">
            <div className="pa-card-top"><span className="pa-badge">{o.area.toUpperCase()}</span><span className="pa-badge acc">RESERVA</span><span className="pa-sp" />
              {o.distance_km != null && <span className="pa-dist"><I n="pin" s={13} />{o.distance_km.toLocaleString("pt-BR")} km</span>}</div>
            <div className="pa-card-mid">
              <div><h3>{o.title}</h3><small>{o.company} · {o.city}</small></div>
              <div className="pa-rate"><b>{brl(o.fee)}</b><small>pela reserva</small></div>
            </div>
            <div className="pa-when"><I n="clock" s={14} />{dayLabel(o.work_date)} · {hm(o.start_time)}–{hm(o.end_time)} · se acionado, diária de {brl(o.daily_rate)}</div>
            <button type="button" className="pa-cta" disabled={!!busy} onClick={() => take(o.opportunity_id)}>{busy === o.opportunity_id ? "Reservando…" : "Ficar de reserva"}</button>
          </article>
        ))}
      </div>
    </>
  );
}

function MyReserves({ list, onChange }: { list: Reserve[] | null; onChange: () => void }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const open = (list ?? []).filter((r) => ["reserved", "activation_pending"].includes(r.status));
  if (!open.length) return null;
  async function call(path: string, body?: object) {
    setBusy(path); setErr("");
    try { await api(path, { method: "POST", body: JSON.stringify(body ?? {}) }); onChange(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(""); }
  }
  return (
    <>
      <h3 className="pa-h">Suas reservas</h3>
      <Alert>{err}</Alert>
      <div className="pa-jobs">
        {open.map((r) => (
          <div key={r.reserve_id} className="pa-job static">
            <div className="pa-job-d"><b>{fmtDate(r.work_date, { day: "2-digit" })}</b><small>{weekday(r.work_date)}</small></div>
            <div className="pa-job-b"><b>{r.title}</b><small>{r.company} · {hm(r.start_time)}–{hm(r.end_time)}</small>
              {r.status === "activation_pending" ? (
                <div className="row" style={{ marginTop: 6 }}>
                  <button type="button" className="btn sm" disabled={!!busy} onClick={() => call(`/me/reserves/${r.reserve_id}/respond`, { accept: true })}>Assumir o trabalho</button>
                  <button type="button" className="btn ghost sm" disabled={!!busy} onClick={() => call(`/me/reserves/${r.reserve_id}/respond`, { accept: false })}>Não posso</button>
                </div>
              ) : Date.now() < Date.parse(r.release_until) && (
                <button type="button" className="btn ghost sm" style={{ marginTop: 6 }} disabled={!!busy}
                  onClick={() => call(`/me/reserves/${r.reserve_id}/release`)}>Liberar sem custo (até {dt(r.release_until)})</button>
              )}
            </div>
            <div className="pa-job-r"><b>{brl(r.fee)}</b><span className={`tag ${RES_ST[r.status]?.[1] ?? ""}`}>{RES_ST[r.status]?.[0] ?? r.status}</span></div>
          </div>
        ))}
      </div>
    </>
  );
}
