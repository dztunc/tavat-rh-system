"use client";

import { useEffect, useState } from "react";
import { api, getSession } from "@/lib/api";
import { Kpi, PageHead } from "./shell";
import { Alert, errMsg, fmtDate, Modal, useApi } from "./ui";

/* Verificação dos dois lados do marketplace: profissional (documento + selfie), empresa (CNPJ + sócios + documentos)
   e a fila de análise da equipe Tavat. Arquivos nunca têm URL pública: a tela baixa pela API com o login. */

type VType = { id: string; name: string; required: boolean; formats: string[]; capture: string; description: string | null;
  validity_months: number | null; area: string | null };
type VDoc = { id: string; type_id: string; type_name: string; mime: string; size_bytes: number; status: string;
  reject_reason: string | null; expires_at: string | null; uploaded_at: string; available: boolean };
type Cnpj = { cnpj: string; razao_social: string; nome_fantasia: string | null; situacao: string; cnae: string;
  municipio: string; uf: string; abertura: string; fonte: string; socios: { nome: string; qualificacao: string }[] };
export type Verification = { case_id: string; status: string; status_label: string; submitted_at: string | null;
  decided_at: string | null; decision_note: string | null; types: VType[]; documents: VDoc[]; missing: string[];
  can_upload: boolean; cnpj?: Cnpj | null; partner_match?: boolean | null; can_manage?: boolean;
  companies?: { cnpj: string; legal_name: string; trade_name: string | null }[] };

export const V_ST: Record<string, [string, string]> = {
  none: ["Não verificado", ""], pending: ["Em análise", "warn"], verified: ["Verificado", "ok"],
  rejected: ["Pendente de correção", "bad"], expired: ["Documento vencido", "bad"], suspended: ["Suspenso", "bad"],
};
const DOC_ST: Record<string, [string, string]> = {
  pending: ["Enviado", "warn"], approved: ["Aprovado", "ok"], rejected: ["Recusado", "bad"], expired: ["Vencido", "bad"],
};
const MIME: Record<string, string> = { pdf: "application/pdf", jpg: "image/jpeg", png: "image/png" };
const MAX = 10 * 1024 * 1024;
const cnpjMask = (v: string) => v.replace(/\D/g, "").slice(0, 14)
  .replace(/^(\d{2})(\d)/, "$1.$2").replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3")
  .replace(/\.(\d{3})(\d)/, ".$1/$2").replace(/(\d{4})(\d)/, "$1-$2");

/** Abre o arquivo do documento num visualizador, baixando com o login (sem URL pública). */
export function FileViewer({ path, title, onClose }: { path: string; title: string; onClose: () => void }) {
  const [url, setUrl] = useState<{ src: string; mime: string } | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let src = "";
    fetch(`/api${path}`, { headers: { Authorization: `Bearer ${getSession()?.access_token ?? ""}` } })
      .then(async (r) => {
        if (!r.ok) throw new Error(r.status === 410 ? "O arquivo já foi apagado pelo prazo de retenção." : "Não foi possível abrir o arquivo.");
        const b = await r.blob();
        src = URL.createObjectURL(b);
        setUrl({ src, mime: b.type });
      })
      .catch((e) => setErr(errMsg(e)));
    return () => { if (src) URL.revokeObjectURL(src); };
  }, [path]);
  return (
    <Modal title={title} onClose={onClose} wide>
      <Alert>{err}</Alert>
      {!url && !err && <p className="muted">Carregando…</p>}
      {url && (url.mime === "application/pdf"
        ? <iframe className="v-file" src={url.src} title={title} />
        : <img className="v-file" src={url.src} alt={title} />)}
    </Modal>
  );
}

/** Lista de documentos pedidos, com envio (câmera no celular para selfie) e o motivo quando a análise recusa. */
function DocList({ v, base, onChange, forceRequired = [] }: { v: Verification; base: string; onChange: () => void; forceRequired?: string[] }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const [view, setView] = useState<VDoc | null>(null);
  async function send(t: VType, file: File | undefined) {
    if (!file) return;
    setErr("");
    if (file.size > MAX) { setErr("Arquivo maior que 10 MB. Tire a foto de novo ou reduza o PDF."); return; }
    const fd = new FormData();
    fd.append("type_id", t.id);
    fd.append("file", file);
    setBusy(t.id);
    try { await api(`${base}/documents`, { method: "POST", body: fd }); onChange(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(null); }
  }
  return (
    <div className="v-docs">
      <Alert>{err}</Alert>
      {v.types.map((t) => {
        const d = v.documents.find((x) => x.type_id === t.id);
        const st = d ? DOC_ST[d.status] : null;
        const required = t.required || forceRequired.includes(t.id);
        return (
          <div key={t.id} className={`v-doc${d?.status === "rejected" ? " bad" : ""}`}>
            <div className="v-doc-main">
              <b>{t.name}</b>{!required && <span className="muted small"> · opcional</span>}
              {t.description && <small>{t.description}</small>}
              {d?.status === "rejected" && d.reject_reason && <small className="v-why">Recusado: {d.reject_reason}</small>}
              {d?.expires_at && d.status === "approved" && <small>Vale até {fmtDate(d.expires_at, { day: "2-digit", month: "2-digit", year: "numeric" })}</small>}
            </div>
            <div className="v-doc-act">
              {st && <span className={`tag ${st[1]}`}>{st[0]}</span>}
              {d?.available && <button type="button" className="btn ghost sm" onClick={() => setView(d)}>Ver</button>}
              {v.can_upload && (v.can_manage ?? true) && (
                <label className={`btn sm${d && d.status !== "rejected" ? " ghost" : ""}`} aria-disabled={busy === t.id}>
                  {busy === t.id ? "Enviando…" : d ? "Trocar" : t.capture === "camera_selfie" ? "Tirar selfie" : "Enviar"}
                  <input type="file" hidden accept={t.formats.map((f) => MIME[f]).join(",")}
                    capture={t.capture === "camera_selfie" ? "user" : undefined}
                    disabled={busy !== null} onChange={(e) => { send(t, e.target.files?.[0]); e.target.value = ""; }} />
                </label>
              )}
            </div>
          </div>
        );
      })}
      {view && <FileViewer path={`${base}/documents/${view.id}/file`} title={view.type_name} onClose={() => setView(null)} />}
    </div>
  );
}

function StatusBox({ v, who }: { v: Verification; who: "pro" | "company" }) {
  const msg: Record<string, string> = {
    none: who === "pro" ? "Envie os documentos abaixo. A Tavat confere em até 1 dia útil e você passa a se candidatar às vagas."
      : "Consulte o CNPJ e envie os documentos. Depois da análise da Tavat, a empresa pode publicar vagas no marketplace.",
    pending: "Recebemos tudo. A análise da Tavat costuma levar até 1 dia útil; avisamos quando terminar.",
    verified: who === "pro" ? "Sua identidade está verificada. Você pode aceitar vagas e se candidatar."
      : "Empresa verificada. As vagas mostram o selo de empresa verificada aos profissionais.",
    rejected: "A análise pediu correções. Troque os documentos marcados e envie de novo.",
    expired: "Um documento venceu. Envie a versão atual para voltar a usar o marketplace.",
    suspended: "A verificação está suspensa. Fale com o suporte da Tavat.",
  };
  return (
    <div className={`v-status ${V_ST[v.status]?.[1] ?? ""}`}>
      <span className={`tag ${V_ST[v.status]?.[1] ?? ""}`}>{v.status_label}</span>
      <p>{msg[v.status]}</p>
      {v.decision_note && v.status !== "verified" && <p className="small"><b>Observação da análise:</b> {v.decision_note}</p>}
    </div>
  );
}

// ---------------------------------------------------------------- profissional
type Payout = { birth_date: string; postal_code: string; street: string; address_number: string; complement: string | null;
  district: string; address_city: string; address_state: string; monthly_income: number; mei_cnpj: string | null;
  pix_key_type: "cpf" | "cnpj"; pix_key: string };
const UFS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split(" ");
const cepMask = (v: string) => v.replace(/\D/g, "").slice(0, 8).replace(/^(\d{5})(\d)/, "$1-$2");

/** Dados para receber os pagamentos (DEC-FIN-E): o repasse vai por Pix para o CPF (ou CNPJ do MEI) do próprio profissional. */
function PayoutCard({ editable, onSaved }: { editable: boolean; onSaved: () => void }) {
  const p = useApi<{ payout: Payout | null }>("/me/professional/payout");
  const [open, setOpen] = useState(false);
  const [f, setF] = useState<Record<string, string | boolean>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [cepMsg, setCepMsg] = useState("");
  if (!p.data) return null;
  const cur = p.data.payout;
  /** Com o CEP completo, busca o endereço (pela API da Tavat) e preenche o que achar; número e complemento ficam. */
  async function onCep(raw: string) {
    const masked = cepMask(raw);
    setF((prev) => ({ ...prev, postal_code: masked }));
    const digits = masked.replace(/\D/g, "");
    if (digits.length !== 8) { setCepMsg(""); return; }
    setCepMsg("Buscando endereço…");
    try {
      const d = await api<{ street: string; district: string; city: string; state: string }>(`/cep/${digits}`);
      setF((prev) => prev.postal_code !== masked ? prev : {
        ...prev, street: d.street || prev.street || "", district: d.district || prev.district || "",
        address_city: d.city || prev.address_city || "", address_state: d.state || prev.address_state || "" });
      setCepMsg(d.street ? "" : "CEP geral da cidade: preencha a rua e o bairro.");
    } catch (x) { setCepMsg(errMsg(x)); }
  }
  function start() {
    setF(cur ? { ...cur, postal_code: cepMask(cur.postal_code), monthly_income: String(cur.monthly_income),
      complement: cur.complement ?? "", mei: !!cur.mei_cnpj, mei_cnpj: cur.mei_cnpj ? cnpjMask(cur.mei_cnpj) : "", pix_confirmed: false }
      : { address_state: "", pix_key_type: "cpf", mei: false, pix_confirmed: false });
    setErr(""); setCepMsg(""); setOpen(true);
  }
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setF({ ...f, [k]: e.target.type === "checkbox" ? (e.target as HTMLInputElement).checked : e.target.value });
  async function save(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      await api("/me/professional/payout", { method: "PUT", body: JSON.stringify({
        ...f, monthly_income: Number(String(f.monthly_income).replace(",", ".")),
        mei_cnpj: f.mei ? f.mei_cnpj : null, pix_key_type: f.mei ? f.pix_key_type : "cpf" }) });
      setOpen(false); p.reload(); onSaved();
    } catch (x) { setErr(errMsg(x)); } finally { setBusy(false); }
  }
  return (
    <div className="v-doc">
      <div className="v-doc-main">
        <b>Dados para receber</b>
        <small>{cur ? `Pagamentos por Pix na chave ${cur.pix_key_type === "cnpj" ? "CNPJ" : "CPF"} ${cur.pix_key} · ${cur.address_city}/${cur.address_state}`
          : "Data de nascimento, endereço e a chave Pix (seu CPF, ou o CNPJ se você for MEI) para receber pelos trabalhos."}</small>
      </div>
      <div className="v-doc-act">
        {cur && <span className="tag ok">Preenchido</span>}
        {editable && <button type="button" className={`btn sm${cur ? " ghost" : ""}`} onClick={start}>{cur ? "Alterar" : "Preencher"}</button>}
      </div>
      {open && (
        <Modal title="Dados para receber" onClose={() => setOpen(false)}>
          <form onSubmit={save} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <Alert>{err}</Alert>
            <div className="two">
              <label className="field"><span className="lbl">Data de nascimento</span>
                <input className="input" type="date" required value={String(f.birth_date ?? "")} onChange={set("birth_date")} /></label>
              <label className="field"><span className="lbl">Renda mensal aproximada (R$)</span>
                <input className="input" inputMode="decimal" required value={String(f.monthly_income ?? "")} onChange={set("monthly_income")} /></label>
            </div>
            <div className="two">
              <label className="field"><span className="lbl">CEP</span>
                <input className="input" inputMode="numeric" autoComplete="postal-code" required value={String(f.postal_code ?? "")}
                  onChange={(e) => onCep(e.target.value)} />
                {cepMsg && <small className="muted">{cepMsg}</small>}</label>
              <label className="field"><span className="lbl">Bairro</span>
                <input className="input" required value={String(f.district ?? "")} onChange={set("district")} /></label>
            </div>
            <label className="field"><span className="lbl">Rua</span>
              <input className="input" required value={String(f.street ?? "")} onChange={set("street")} /></label>
            <div className="two">
              <label className="field"><span className="lbl">Número</span>
                <input className="input" required placeholder="ou S/N" value={String(f.address_number ?? "")} onChange={set("address_number")} /></label>
              <label className="field"><span className="lbl">Complemento</span>
                <input className="input" value={String(f.complement ?? "")} onChange={set("complement")} /></label>
            </div>
            <div className="two">
              <label className="field"><span className="lbl">Cidade</span>
                <input className="input" required value={String(f.address_city ?? "")} onChange={set("address_city")} /></label>
              <label className="field"><span className="lbl">UF</span>
                <select className="input" required value={String(f.address_state ?? "")} onChange={set("address_state")}>
                  <option value="" disabled>—</option>{UFS.map((u) => <option key={u}>{u}</option>)}</select></label>
            </div>
            <label className="ck"><input type="checkbox" checked={!!f.mei} onChange={set("mei")} /> Sou MEI</label>
            {f.mei && (
              <div className="two">
                <label className="field"><span className="lbl">CNPJ do MEI</span>
                  <input className="input" inputMode="numeric" required value={String(f.mei_cnpj ?? "")}
                    onChange={(e) => setF({ ...f, mei_cnpj: cnpjMask(e.target.value) })} /></label>
                <label className="field"><span className="lbl">Receber no Pix do</span>
                  <select className="input" value={String(f.pix_key_type)} onChange={set("pix_key_type")}>
                    <option value="cpf">CPF</option><option value="cnpj">CNPJ do MEI</option></select></label>
              </div>
            )}
            <label className="ck">
              <input type="checkbox" required checked={!!f.pix_confirmed} onChange={set("pix_confirmed")} />
              <span>Confirmo que meu {f.mei && f.pix_key_type === "cnpj" ? "CNPJ" : "CPF"} está cadastrado como chave Pix numa conta minha. Os pagamentos dos trabalhos vão para essa chave.</span>
            </label>
            <p className="muted small">Por segurança, a Tavat só paga na chave Pix do seu próprio documento.</p>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn ghost" onClick={() => setOpen(false)}>Cancelar</button>
              <button className="btn" disabled={busy}>{busy ? "Salvando…" : "Salvar"}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

export function ProVerification({ onBack }: { onBack?: () => void }) {
  const v = useApi<Verification>("/me/verification");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  if (!v.data) return <p className="muted">{v.error || "Carregando…"}</p>;
  async function submit() {
    setBusy(true); setErr("");
    try { v.setData(await api<Verification>("/me/verification/submit", { method: "POST" })); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }
  const ready = v.data.can_upload && v.data.missing.length === 0;
  return (
    <div className="pa-card v-pro">
      <div className="row">
        <h3 style={{ flex: 1 }}>Verificação de identidade</h3>
        {onBack && <button type="button" className="btn ghost sm" onClick={onBack}>Voltar</button>}
      </div>
      <StatusBox v={v.data} who="pro" />
      <div className="v-docs"><PayoutCard editable={v.data.can_upload} onSaved={() => v.reload()} /></div>
      <DocList v={v.data} base="/me/verification" onChange={() => v.reload()} />
      <Alert>{err}</Alert>
      {v.data.can_upload && (
        <button type="button" className="pa-cta" disabled={!ready || busy} onClick={submit}>
          {busy ? "Enviando…" : ready ? "Enviar para análise" : `Falta: ${v.data.missing.join(", ")}`}
        </button>
      )}
      <p className="muted small">Seus documentos ficam guardados com acesso restrito e são apagados depois da análise, no prazo da política de privacidade.</p>
    </div>
  );
}

/** Aviso no topo das vagas quando o profissional ainda não pode se candidatar. */
export function ProVerifyBanner({ onOpen }: { onOpen: () => void }) {
  const v = useApi<Verification>("/me/verification");
  if (!v.data || v.data.status === "verified") return null;
  const pending = v.data.status === "pending";
  return (
    <button type="button" className="v-banner" onClick={onOpen}>
      <b>{pending ? "Verificação em análise" : "Verifique sua identidade"}</b>
      <span>{pending ? "Você já pode ver as vagas. Candidaturas liberam quando a Tavat aprovar." : "Para se candidatar, envie documento com foto e uma selfie. Leva 3 minutos."}</span>
    </button>
  );
}

// ---------------------------------------------------------------- empresa
export function CompanyVerification({ tenantId }: { tenantId: string }) {
  const base = `/tenants/${tenantId}/verification`;
  const v = useApi<Verification>(base);
  const [cnpj, setCnpj] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (v.data && !cnpj) setCnpj(cnpjMask(v.data.cnpj?.cnpj ?? v.data.companies?.[0]?.cnpj ?? ""));
  }, [v.data, cnpj]);
  if (!v.data) return <div className="card muted">{v.error || "Carregando…"}</div>;
  const d = v.data;
  async function run(fn: () => Promise<Verification>) {
    setBusy(true); setErr("");
    try { v.setData({ ...(await fn()), can_manage: d.can_manage }); } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }
  const lookup = () => run(() => api<Verification>(`${base}/cnpj`, { method: "POST", body: JSON.stringify({ cnpj }) }));
  const submit = () => run(() => api<Verification>(`${base}/submit`, { method: "POST" }));
  const needProxy = d.cnpj && d.partner_match === false;
  const missing = [...d.missing, ...(needProxy && !d.documents.some((x) => x.type_id === "procuracao") ? ["Procuração"] : [])];
  return (
    <div className="card v-company">
      <h2>Verificação da empresa</h2>
      <p className="muted small" style={{ marginBottom: 12 }}>Exigida para publicar vagas no marketplace. As escalas funcionam sem ela.</p>
      <StatusBox v={d} who="company" />
      {!d.can_manage && <Alert kind="info">Só o admin da empresa envia os documentos.</Alert>}

      <h3 className="v-h">1. CNPJ na Receita Federal</h3>
      {d.can_manage && d.can_upload && (
        <div className="row">
          <input className="input" style={{ maxWidth: 220 }} inputMode="numeric" placeholder="00.000.000/0000-00"
            value={cnpj} onChange={(e) => setCnpj(cnpjMask(e.target.value))} aria-label="CNPJ" />
          <button type="button" className="btn" disabled={busy || cnpj.replace(/\D/g, "").length !== 14} onClick={lookup}>
            {busy ? "Consultando…" : d.cnpj ? "Consultar de novo" : "Consultar"}
          </button>
        </div>
      )}
      {d.cnpj && (
        <div className="v-cnpj">
          <div><small>Razão social</small><b>{d.cnpj.razao_social}</b></div>
          <div><small>Situação</small><b className={d.cnpj.situacao === "ATIVA" ? "ok-t" : "bad-t"}>{d.cnpj.situacao}</b></div>
          <div><small>Atividade</small><b>{d.cnpj.cnae}</b></div>
          <div><small>Cidade</small><b>{d.cnpj.municipio}/{d.cnpj.uf}</b></div>
          <div className="v-wide"><small>Sócios ({d.cnpj.fonte})</small>
            <b>{d.cnpj.socios.length ? d.cnpj.socios.map((s) => `${s.nome} (${s.qualificacao})`).join(" · ") : "Não informado"}</b></div>
        </div>
      )}
      {d.cnpj && (d.partner_match
        ? <Alert kind="ok">Você aparece no quadro de sócios. Não precisa de procuração.</Alert>
        : <Alert kind="info">Você não aparece no quadro de sócios. Envie a procuração ou uma carta assinada por um sócio.</Alert>)}

      <h3 className="v-h">2. Documentos</h3>
      <DocList v={d} base={base} onChange={() => v.reload()} forceRequired={needProxy ? ["procuracao"] : []} />
      <Alert>{err}</Alert>
      {d.can_manage && d.can_upload && (
        <div className="row" style={{ marginTop: 12 }}>
          <button type="button" className="btn" disabled={busy || !d.cnpj || missing.length > 0} onClick={submit}>Enviar para análise</button>
          {(missing.length > 0 || !d.cnpj) && <span className="muted small">Falta: {[...(!d.cnpj ? ["consultar o CNPJ"] : []), ...missing].join(", ")}</span>}
        </div>
      )}
    </div>
  );
}

/** Aviso na aba de vagas enquanto a empresa não foi verificada. */
export function CompanyVerifiedNotice({ tenantId, onGo }: { tenantId: string; onGo?: () => void }) {
  const v = useApi<Verification>(`/tenants/${tenantId}/verification`);
  if (!v.data || v.data.status === "verified") return null;
  return (
    <Alert kind="info">
      {v.data.status === "pending" ? "A verificação da empresa está em análise. Vagas ficam liberadas quando a Tavat aprovar."
        : "Para publicar vagas no marketplace, a empresa precisa ser verificada pela Tavat."}{" "}
      {v.data.can_manage && onGo ? <button type="button" className="linkbtn" onClick={onGo}>Abrir verificação</button>
        : v.data.status !== "pending" && "Peça ao admin da empresa para enviar os documentos."}
    </Alert>
  );
}

// ---------------------------------------------------------------- backoffice
type QueueItem = { id: string; subject: "company" | "professional"; status: string; status_label: string; name: string;
  cnpj: string | null; partner_match: boolean | null; docs_pending: number; waiting_hours: number; submitted_at: string | null;
  decided_at: string | null };
type CaseDetail = Verification & { subject_type: "company" | "professional"; reasons: { id: string; text: string }[];
  subject: Record<string, unknown>; history: { action: string; created_at: string; status: string | null; note: string | null }[] };

export function AdminVerification() {
  const [st, setSt] = useState("pending");
  const [sub, setSub] = useState("all");
  const q = useApi<{ items: QueueItem[]; counts: Record<string, number> }>(`/admin/verification?status_=${st}&subject=${sub}`);
  const [open, setOpen] = useState<string | null>(null);
  const c = q.data?.counts ?? {};
  const late = (q.data?.items ?? []).filter((i) => i.status === "pending" && i.waiting_hours > 24).length;
  return (
    <>
      <PageHead eyebrow="MARKETPLACE" title="Verificação" desc="Fila de análise de empresas e profissionais. Meta: decidir em até 1 dia útil." />
      <div className="kpis">
        <Kpi icon="inbox" label="Em análise" value={c.pending ?? 0} tone="amber" sub={late ? `${late} há mais de 24 h` : undefined} />
        <Kpi icon="user" label="Verificados" value={c.verified ?? 0} tone="green" />
        <Kpi icon="log" label="Aguardando correção" value={c.rejected ?? 0} tone="violet" />
        <Kpi icon="clock" label="Vencidos ou suspensos" value={(c.expired ?? 0) + (c.suspended ?? 0)} />
      </div>
      <div className="row" style={{ margin: "12px 0", flexWrap: "wrap" }}>
        {([["pending", "Em análise"], ["rejected", "Correção"], ["verified", "Verificados"], ["expired", "Vencidos"], ["suspended", "Suspensos"], ["all", "Todos"]] as const).map(([k, l]) => (
          <button key={k} className={`chip${st === k ? " on" : ""}`} onClick={() => setSt(k)}>{l}</button>))}
        <span style={{ flex: 1 }} />
        {([["all", "Todos"], ["company", "Empresas"], ["professional", "Profissionais"]] as const).map(([k, l]) => (
          <button key={k} className={`chip${sub === k ? " on" : ""}`} onClick={() => setSub(k)}>{l}</button>))}
      </div>
      <div className="card scroll">
        {!q.data ? <p className="muted">{q.error || "Carregando…"}</p> : (
          <table className="tbl">
            <thead><tr><th>Quem</th><th>Tipo</th><th>Enviado</th><th>Docs a conferir</th><th>Status</th><th /></tr></thead>
            <tbody>
              {q.data.items.map((i) => (
                <tr key={i.id}>
                  <td><b>{i.name}</b>{i.cnpj && <><br /><span className="muted small">{cnpjMask(i.cnpj)}{i.partner_match === false && " · sem vínculo no QSA"}</span></>}</td>
                  <td>{i.subject === "company" ? "Empresa" : "Profissional"}</td>
                  <td className="small">{i.submitted_at ? <>{fmtDate(i.submitted_at, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}
                    {i.status === "pending" && <span className={i.waiting_hours > 24 ? "bad-t" : "muted"}> · {Math.round(i.waiting_hours)} h</span>}</> : "—"}</td>
                  <td>{i.docs_pending || "—"}</td>
                  <td><span className={`tag ${V_ST[i.status]?.[1]}`}>{i.status_label}</span></td>
                  <td><button className="btn ghost sm" onClick={() => setOpen(i.id)}>{i.status === "pending" ? "Analisar" : "Abrir"}</button></td>
                </tr>
              ))}
              {q.data.items.length === 0 && <tr><td colSpan={6} className="muted">Nada nesta fila.</td></tr>}
            </tbody>
          </table>
        )}
      </div>
      {open && <CaseModal id={open} onClose={() => setOpen(null)} onDone={() => { setOpen(null); q.reload(); }} />}
    </>
  );
}

const SUBJECT_LABEL: Record<string, string> = { full_name: "Nome", cpf: "CPF", city: "Cidade", state: "UF", areas: "Áreas",
  profile_status: "Perfil", name: "Empresa", responsible: "Responsável", responsible_cpf: "CPF do responsável" };

function CaseModal({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: () => void }) {
  const c = useApi<CaseDetail>(`/admin/verification/${id}`);
  const [view, setView] = useState<VDoc | null>(null);
  const [rej, setRej] = useState<{ doc: VDoc; reason: string; note: string } | null>(null);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function go(fn: () => Promise<unknown>, done = false) {
    setBusy(true); setErr("");
    try { await fn(); if (done) onDone(); else await c.reload(); } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  }
  const decideDoc = (doc: VDoc, body: object) => go(() => api(`/admin/verification/documents/${doc.id}`, { method: "POST", body: JSON.stringify(body) }));
  const decide = (action: string) => go(() => api(`/admin/verification/${id}`, { method: "POST", body: JSON.stringify({ action, note: note.trim() || null }) }), true);
  const d = c.data;
  return (
    <Modal title={d ? `${d.subject_type === "company" ? "Empresa" : "Profissional"} · ${String(d.subject.name ?? d.subject.full_name ?? "")}` : "Caso"} onClose={onClose} wide>
      {!d ? <p className="muted">{c.error || "Carregando…"}</p> : (
        <div className="v-case">
          <div className="row"><span className={`tag ${V_ST[d.status]?.[1]}`}>{d.status_label}</span>
            {d.submitted_at && <span className="muted small">Enviado em {fmtDate(d.submitted_at, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</span>}</div>
          <div className="v-cnpj">
            {Object.entries(d.subject).filter(([, val]) => val != null && val !== "").map(([k, val]) => (
              <div key={k}><small>{SUBJECT_LABEL[k] ?? k}</small><b>{Array.isArray(val) ? val.join(", ") : String(val)}</b></div>))}
          </div>
          {d.cnpj && (
            <div className="v-cnpj">
              <div><small>CNPJ</small><b>{cnpjMask(d.cnpj.cnpj)}</b></div>
              <div><small>Razão social</small><b>{d.cnpj.razao_social}</b></div>
              <div><small>Situação</small><b className={d.cnpj.situacao === "ATIVA" ? "ok-t" : "bad-t"}>{d.cnpj.situacao}</b></div>
              <div><small>Abertura</small><b>{d.cnpj.abertura ?? "—"}</b></div>
              <div className="v-wide"><small>Quadro de sócios · {d.partner_match ? "quem cadastrou é sócio" : "quem cadastrou NÃO está no QSA (exige procuração)"}</small>
                <b>{d.cnpj.socios.map((s) => `${s.nome} (${s.qualificacao})`).join(" · ") || "—"}</b></div>
            </div>
          )}
          <h3 className="v-h">Documentos</h3>
          <div className="v-docs">
            {d.documents.length === 0 && <p className="muted small">Nenhum documento enviado.</p>}
            {d.documents.map((x) => (
              <div key={x.id} className={`v-doc${x.status === "rejected" ? " bad" : ""}`}>
                <div className="v-doc-main"><b>{x.type_name}</b>
                  <small>{x.mime} · {(x.size_bytes / 1024).toFixed(0)} KB · {fmtDate(x.uploaded_at, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</small>
                  {x.reject_reason && <small className="v-why">{x.reject_reason}</small>}</div>
                <div className="v-doc-act">
                  <span className={`tag ${DOC_ST[x.status]?.[1]}`}>{DOC_ST[x.status]?.[0] ?? x.status}</span>
                  {x.available ? <button className="btn ghost sm" onClick={() => setView(x)}>Ver</button> : <span className="muted small">apagado</span>}
                  {d.status === "pending" && x.status !== "approved" && <button className="btn sm" disabled={busy} onClick={() => decideDoc(x, { action: "approve" })}>Aprovar</button>}
                  {d.status === "pending" && x.status !== "rejected" && <button className="btn danger sm" disabled={busy} onClick={() => setRej({ doc: x, reason: d.reasons[0]?.id ?? "", note: "" })}>Recusar</button>}
                </div>
              </div>
            ))}
          </div>
          {d.missing.length > 0 && <p className="muted small">Ainda não enviados: {d.missing.join(", ")}</p>}
          {rej && (
            <div className="v-rej">
              <b>Recusar {rej.doc.type_name}</b>
              <select className="input" value={rej.reason} onChange={(e) => setRej({ ...rej, reason: e.target.value })} aria-label="Motivo">
                {d.reasons.map((r) => <option key={r.id} value={r.id}>{r.text}</option>)}
              </select>
              <input className="input" placeholder="Observação para a pessoa (opcional)" value={rej.note} maxLength={500}
                onChange={(e) => setRej({ ...rej, note: e.target.value })} />
              <div className="row"><button className="btn danger sm" disabled={busy}
                onClick={() => { decideDoc(rej.doc, { action: "reject", reason_id: rej.reason, note: rej.note }); setRej(null); }}>Recusar documento</button>
                <button className="btn ghost sm" onClick={() => setRej(null)}>Cancelar</button></div>
            </div>
          )}
          <label className="field" style={{ marginTop: 12 }}><span className="lbl">Observação da decisão (vai para a empresa ou o profissional)</span>
            <textarea className="input" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <Alert>{err}</Alert>
          <div className="row" style={{ flexWrap: "wrap" }}>
            {d.status === "pending" && <>
              <button className="btn" disabled={busy || d.documents.some((x) => x.status !== "approved") || d.missing.length > 0} onClick={() => decide("approve")}>Aprovar verificação</button>
              <button className="btn ghost" disabled={busy} onClick={() => decide("reject")}>Devolver para correção</button></>}
            {d.status === "suspended" ? <button className="btn ghost" disabled={busy} onClick={() => decide("reinstate")}>Reativar</button>
              : d.status !== "none" && <button className="btn danger" disabled={busy || !note.trim()} title="Escreva o motivo na observação" onClick={() => decide("suspend")}>Suspender</button>}
          </div>
          {d.history.length > 0 && (
            <details className="details"><summary>Histórico</summary>
              <ul className="small">{d.history.map((h, i) => <li key={i}>{fmtDate(h.created_at, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })} · {h.action}{h.status ? ` → ${V_ST[h.status]?.[0] ?? h.status}` : ""}{h.note ? ` · ${h.note}` : ""}</li>)}</ul>
            </details>
          )}
        </div>
      )}
      {view && <FileViewer path={`/admin/verification/documents/${view.id}/file`} title={view.type_name} onClose={() => setView(null)} />}
    </Modal>
  );
}

type DocType = VType & { subject: "company" | "professional"; area_id: number | null; review: string; active: boolean; sort: number };

export function AdminDocTypes({ canEdit }: { canEdit: boolean }) {
  const t = useApi<{ items: DocType[]; areas: { id: number; name: string }[] }>("/admin/verification-types");
  const [edit, setEdit] = useState<DocType | "new" | null>(null);
  return (
    <>
      <PageHead eyebrow="MARKETPLACE" title="Tipos de documento" desc="O que pedimos na verificação de empresas e profissionais. Desative para parar de pedir; tipos em uso não são apagados.">
        {canEdit && <button className="btn" onClick={() => setEdit("new")}>Novo tipo</button>}
      </PageHead>
      <div className="card scroll">
        {!t.data ? <p className="muted">{t.error || "Carregando…"}</p> : (
          <table className="tbl">
            <thead><tr><th>Documento</th><th>Para</th><th>Obrigatório</th><th>Validade</th><th>Formatos</th><th>Captura</th><th>Status</th>{canEdit && <th />}</tr></thead>
            <tbody>
              {t.data.items.map((x) => (
                <tr key={x.id}>
                  <td><b>{x.name}</b><br /><span className="muted small">{x.id}</span></td>
                  <td>{x.subject === "company" ? "Empresa" : "Profissional"}{x.area && <span className="muted small"> · {x.area}</span>}</td>
                  <td>{x.required ? "Sim" : "Não"}</td>
                  <td>{x.validity_months ? `${x.validity_months} meses` : "—"}</td>
                  <td className="small">{x.formats.join(", ").toUpperCase()}</td>
                  <td className="small">{{ upload: "Arquivo", camera_document: "Foto do documento", camera_selfie: "Selfie (câmera)" }[x.capture]}</td>
                  <td><span className={`tag ${x.active ? "ok" : ""}`}>{x.active ? "Ativo" : "Inativo"}</span></td>
                  {canEdit && <td><button className="btn ghost sm" onClick={() => setEdit(x)}>Editar</button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {edit && t.data && <TypeForm current={edit === "new" ? null : edit} areas={t.data.areas}
        onClose={() => setEdit(null)} onSaved={() => { setEdit(null); t.reload(); }} />}
    </>
  );
}

function TypeForm({ current, areas, onClose, onSaved }: { current: DocType | null; areas: { id: number; name: string }[]; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({
    id: current?.id ?? "", name: current?.name ?? "", subject: current?.subject ?? "professional", area_id: current?.area_id ?? null,
    required: current?.required ?? true, validity_months: current?.validity_months ?? null, formats: current?.formats ?? ["pdf", "jpg", "png"],
    capture: current?.capture ?? "upload", review: current?.review ?? "manual", description: current?.description ?? "",
    active: current?.active ?? true, sort: current?.sort ?? 100,
  });
  const [err, setErr] = useState("");
  async function save(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try {
      await api(`/admin/verification-types/${f.id}`, { method: "PUT", body: JSON.stringify({ ...f, description: f.description || null }) });
      onSaved();
    } catch (x) { setErr(errMsg(x)); }
  }
  const toggleFmt = (k: string) => setF({ ...f, formats: f.formats.includes(k) ? f.formats.filter((x) => x !== k) : [...f.formats, k] });
  return (
    <Modal title={current ? `Editar · ${current.name}` : "Novo tipo de documento"} onClose={onClose}>
      <form onSubmit={save} className="form">
        <div className="two">
          <label className="field"><span className="lbl">Código</span>
            <input className="input" required pattern="[a-z0-9_]{3,40}" disabled={!!current} value={f.id} onChange={(e) => setF({ ...f, id: e.target.value })} placeholder="ex.: certidao_negativa" /></label>
          <label className="field"><span className="lbl">Nome</span>
            <input className="input" required minLength={3} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">Pedido para</span>
            <select className="input" disabled={!!current} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value as DocType["subject"] })}>
              <option value="professional">Profissional</option><option value="company">Empresa</option></select></label>
          <label className="field"><span className="lbl">Só para a área</span>
            <select className="input" disabled={f.subject === "company"} value={f.area_id ?? ""} onChange={(e) => setF({ ...f, area_id: e.target.value ? Number(e.target.value) : null })}>
              <option value="">Todas</option>{areas.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">Validade (meses, vazio = não vence)</span>
            <input className="input" type="number" min={1} max={120} value={f.validity_months ?? ""} onChange={(e) => setF({ ...f, validity_months: e.target.value ? Number(e.target.value) : null })} /></label>
          <label className="field"><span className="lbl">Como enviar</span>
            <select className="input" value={f.capture} onChange={(e) => setF({ ...f, capture: e.target.value })}>
              <option value="upload">Arquivo</option><option value="camera_document">Foto do documento</option><option value="camera_selfie">Selfie (abre a câmera frontal)</option></select></label>
        </div>
        <label className="field"><span className="lbl">Orientação para quem envia</span>
          <input className="input" maxLength={300} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
        <div className="row" style={{ flexWrap: "wrap" }}>
          {["pdf", "jpg", "png"].map((k) => <label key={k} className="check small"><input type="checkbox" checked={f.formats.includes(k)} onChange={() => toggleFmt(k)} /> {k.toUpperCase()}</label>)}
          <label className="check small"><input type="checkbox" checked={f.required} onChange={(e) => setF({ ...f, required: e.target.checked })} /> Obrigatório</label>
          <label className="check small"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> Ativo</label>
        </div>
        <Alert>{err}</Alert>
        <div className="row"><button className="btn" disabled={f.formats.length === 0}>Salvar</button><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button></div>
      </form>
    </Modal>
  );
}
