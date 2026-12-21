"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { createContext, useContext, useState } from "react";
import { api, askStream } from "@/lib/api";
import { TwoFactorPanel } from "./account";
import { AiKeyPanel } from "./ai-key";
import { Icon, initials, Kpi, PageHead, Panel, Shell, type NavGroup } from "./shell";
import { Alert, brl, errMsg, fmtDate, Modal, useApi } from "./ui";
import { AdminDocTypes, AdminVerification } from "./verification";
import { NotificationBell } from "./notifications";
import { AdminProject } from "./project";

type Overview = { tenants: number; active_tenants: number; employees: number; professionals: number;
  active_professionals: number; pending_signups: number; open_opportunities: number; engagements_30d: number;
  gmv_30d: number; commission_30d: number; mrr_estimate: number;
  pending_verifications?: number };
type TenantRow = { tenant_id: string; name: string; slug: string; status: string; created_at: string; companies: number;
  employees: number; users: number; plan: string | null; plan_name: string | null; subscription_status: string | null;
  seats: number | null; max_employees: number | null; ends_at: string | null;
  monthly_estimate: number | null; opportunities_30d: number; gmv_30d: number;
  account_manager_id: string | null; account_manager_name: string | null; sales_stage: string | null;
  lead_source: string | null; lost_reason: string | null; stage_changed_at: string | null };
type AdminMe = { user_id: string; role: string; role_label: string; permissions: string[];
  mfa: { required: boolean; aal: string; ok: boolean } };
type StaffRow = { user_id: string; full_name: string; email: string | null; role: string; role_label: string; active: boolean;
  created_at: string; last_sign_in_at: string | null; accounts: number };

/** Permissões de quem está no backoffice (a API confere de novo em cada ação). */
const MeCtx = createContext<AdminMe | null>(null);
const useCan = () => { const me = useContext(MeCtx); return (p: string) => !!me?.permissions.includes(p); };
const STAGE: Record<string, [string, string]> = { lead: ["Lead", ""], demo: ["Demonstração", "warn"], poc: ["POC", "acc"],
  proposal: ["Proposta", "violet"], customer: ["Cliente", "ok"], lost: ["Perdido", "bad"] };
type PlanKind = "trial" | "poc" | "paid" | "enterprise";
type Plan = { id: string; name: string; kind: PlanKind; description: string | null; price_per_employee: number | null;
  min_monthly: number; max_employees: number | null; duration_hours: number | null; contact_sales: boolean;
  public: boolean; active: boolean; sort: number; features: Record<string, boolean | string>; tenants?: number };
const KIND: Record<PlanKind, [string, string]> = {
  trial: ["Demonstração", "warn"], poc: ["POC", "acc"], paid: ["Pago", "ok"], enterprise: ["Sob consulta", ""],
};
// O marketplace não entra aqui: é outro produto, ativado pela empresa à parte (sem mensalidade).
const FEATURES: [string, string][] = [["escala", "Escala 5x2 automática"], ["planejamento", "Planejamento de cenários"],
  ["assistente_ia", "Assistente com IA"], ["relatorios", "Relatórios"],
  ["api", "API"], ["sso", "SSO"]];
const duration = (h: number | null) => (h == null ? null : h % 24 === 0 ? `${h / 24} dia${h === 24 ? "" : "s"}` : `${h} h`);

const SUB: Record<string, [string, string]> = {
  pending: ["Aguardando pagamento", "warn"], trial: ["Teste", "warn"], active: ["Ativa", "ok"], past_due: ["Em atraso", "bad"], cancelled: ["Cancelada", ""],
};

/** Backoffice da equipe Tavat: empresas, assinaturas, cadastros e profissionais. Sem dados de colaboradores. */
export const ADMIN_PAGES: Record<string, string> = {
  "visao-geral": "Visão geral", projeto: "Central do projeto", empresas: "Empresas", cadastros: "Cadastros", planos: "Planos",
  demonstracoes: "Demonstrações e POCs", profissionais: "Profissionais", vagas: "Vagas", verificacao: "Verificação",
  "tipos-documento": "Tipos de documento", equipe: "Equipe Tavat",
  atividade: "Atividade", pedidos: "Pedidos e documentação", ia: "Uso da IA", faturas: "Faturas", termos: "Termos e privacidade",
  seguranca: "Segurança",
};
const ROLE_NAME: Record<string, string> = { owner: "Owner", it: "TI / Plataforma", account_manager: "Gerente de conta",
  sales: "Vendedor", cs: "Experiência do cliente", verification: "Verificação", finance: "Financeiro", readonly: "Leitura",
  support: "Suporte" };

export function AdminApp({ page, role, userName, spaces, spaceKey, onSpace, onLogout }: {
  page: string; role: string; userName: string; spaces: { key: string; label: string }[]; spaceKey: string;
  onSpace: (k: string) => void; onLogout: () => void;
}) {
  const router = useRouter();
  const me = useApi<AdminMe>("/admin/me");
  const ready = !!me.data?.mfa.ok;
  const ov = useApi<Overview>(ready ? "/admin/overview" : null);
  const slug = ADMIN_PAGES[page] ? page : "visao-geral";
  if (!me.data) return <main className="wrap muted">{me.error || "Carregando…"}</main>;
  if (!ready) return <MfaGate onLogout={onLogout} />;
  const can = (p: string) => me.data!.permissions.includes(p);
  const groups: NavGroup[] = [
    { label: "GERAL", items: [{ href: "/admin/visao-geral", label: "Visão geral", icon: "home" },
      { href: "/admin/projeto", label: "Central do projeto", icon: "book" }] },
    { label: "CLIENTES", items: [
      { href: "/admin/empresas", label: "Empresas", icon: "bldg" },
      { href: "/admin/cadastros", label: "Cadastros", icon: "inbox", badge: ov.data?.pending_signups }] },
    { label: "COMERCIAL", items: [
      { href: "/admin/planos", label: "Planos", icon: "tag" },
      { href: "/admin/demonstracoes", label: "Demonstrações", icon: "clock" },
      ...(can("billing.view") ? [{ href: "/admin/faturas", label: "Faturas", icon: "cash" as const }] : [])] },
    { label: "MARKETPLACE", items: [
      { href: "/admin/profissionais", label: "Profissionais", icon: "user" },
      { href: "/admin/vagas", label: "Vagas", icon: "brief", badge: ov.data?.open_opportunities },
      ...(can("verification.review") ? [
        { href: "/admin/verificacao", label: "Verificação", icon: "inbox" as const, badge: ov.data?.pending_verifications },
        { href: "/admin/tipos-documento", label: "Tipos de documento", icon: "log" as const }] : [])] },
    { label: "SISTEMA", items: [
      { href: "/admin/equipe", label: "Equipe Tavat", icon: "team" },
      { href: "/admin/atividade", label: "Atividade", icon: "log" },
      { href: "/admin/pedidos", label: "Pedidos", icon: "book" },
      { href: "/admin/ia", label: "Uso da IA", icon: "spark" },
      { href: "/admin/termos", label: "Termos", icon: "log" },
      { href: "/admin/seguranca", label: "Segurança", icon: "user" }] },
  ];
  return (
    <MeCtx.Provider value={me.data}>
    <Shell product="Backoffice" groups={groups} active={`/admin/${slug}`} crumb={ADMIN_PAGES[slug]}
      user={{ name: userName, role: me.data.role_label ?? ROLE_NAME[role] ?? role }} spaces={spaces} spaceKey={spaceKey} onSpace={onSpace}
      onLogout={onLogout} searchPlaceholder="Buscar empresa…"
      onSearch={(q) => router.push(q ? `/admin/empresas?q=${encodeURIComponent(q)}` : "/admin/empresas")}
      side={<AdminAssistant userName={userName} />} sideLabel="Assistente"
      actions={<NotificationBell onNavigate={(p) => router.push(p.startsWith("/admin") ? p : "/admin/visao-geral")} />}>
      {slug === "visao-geral" && <AdminOverview userName={userName} ov={ov.data} />}
      {slug === "projeto" && <AdminProject canEdit={can("project.edit")} canDecide={can("project.decide")} />}
      {slug === "empresas" && <><PageHead eyebrow="CLIENTES" title="Empresas" desc="Assinaturas, uso e status de cada empresa." /><AdminTenants /></>}
      {slug === "cadastros" && <><PageHead eyebrow="CLIENTES" title="Cadastros" desc="Quem se cadastrou pela landing e ainda não fez o primeiro acesso." /><AdminSignups /></>}
      {slug === "planos" && <><PageHead eyebrow="COMERCIAL" title="Planos" /><AdminPlans /></>}
      {slug === "demonstracoes" && <AdminDemos />}
      {slug === "profissionais" && <><PageHead eyebrow="MARKETPLACE" title="Profissionais" desc="Perfis de renda extra. Bloquear tira o profissional do marketplace." /><AdminPros /></>}
      {slug === "vagas" && <AdminOpportunities />}
      {slug === "equipe" && <AdminStaff />}
      {slug === "atividade" && <AdminActivityPage />}
      {slug === "pedidos" && <AdminRequests role={role} />}
      {slug === "ia" && <AdminAiUsage canEditKey={can("ai.key")} />}
      {slug === "faturas" && <AdminInvoices />}
      {slug === "verificacao" && <AdminVerification />}
      {slug === "tipos-documento" && <AdminDocTypes canEdit={can("verification.types")} />}
      {slug === "termos" && <AdminLegal />}
      {slug === "seguranca" && <><PageHead eyebrow="SISTEMA" title="Segurança" desc="Sua verificação em duas etapas." /><Panel title="Verificação em duas etapas"><TwoFactorPanel /></Panel></>}
    </Shell>
    </MeCtx.Provider>
  );
}

/** Equipe Tavat sem a verificação em duas etapas: ativa (ou confirma o código) antes de entrar. */
function MfaGate({ onLogout }: { onLogout: () => void }) {
  return (
    <main className="auth">
      <div className="box" style={{ maxWidth: 480 }}>
        <img className="logo" src="/assets/logo-blue.png" alt="Tavat" />
        <h1>Proteja o backoffice</h1>
        <p className="sub">A equipe Tavat entra com senha e um código do celular. Ative o aplicativo autenticador para continuar.</p>
        <TwoFactorPanel compact onEnabled={() => window.location.reload()} />
        <p className="alt">Já ativou? Saia e entre de novo com o código. <a href="#" onClick={(e) => { e.preventDefault(); onLogout(); }}>Sair</a></p>
      </div>
    </main>
  );
}

const greeting = () => { const h = new Date().getHours(); return h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite"; };

function AdminOverview({ userName, ov }: { userName: string; ov: Overview | null }) {
  const t = useApi<TenantRow[]>("/admin/tenants");
  const plans = useApi<Plan[]>("/admin/plans");
  const [filter, setFilter] = useState<"all" | "paid" | "trial">("all");
  const [creating, setCreating] = useState<"demo" | "paid" | null>(null);
  const [msg, setMsg] = useState("");
  const rows = t.data ?? [];
  const paid = rows.filter((r) => r.subscription_status === "active").length;
  const trial = rows.filter((r) => r.subscription_status === "trial").length;
  const demos = rows.filter((r) => r.ends_at).sort((a, b) => a.ends_at!.localeCompare(b.ends_at!));
  const shown = rows.filter((r) => filter === "all" || (filter === "paid" ? r.subscription_status === "active" : r.subscription_status === "trial"));
  const byPlan = Object.entries(rows.reduce<Record<string, number>>((acc, r) => {
    const k = r.plan_name ?? "Sem plano"; acc[k] = (acc[k] ?? 0) + 1; return acc; }, {})).sort((a, b) => b[1] - a[1]);
  const COLORS = ["var(--acc)", "#f08c00", "#6d5ef5", "#1e8e4a", "#c2410c", "#94a3b8"];
  return (
    <>
      <PageHead eyebrow="VISÃO GERAL" title={`${greeting()}, ${userName.split(" ")[0]}`}
        desc="Números das empresas e do marketplace. Dados pessoais dos colaboradores ficam fora daqui.">
        <button className="btn ghost" onClick={() => setCreating("demo")}><Icon name="plus" size={16} /> Nova demonstração</button>
        <button className="btn" onClick={() => setCreating("paid")}><Icon name="plus" size={16} /> Nova empresa</button>
      </PageHead>
      {msg && <Alert kind="ok">{msg}</Alert>}
      <div className="kpis">
        <Kpi icon="cash" label="MRR ESTIMADO" value={ov ? brl(ov.mrr_estimate) : "…"} sub="assinaturas pagas ativas" />
        <Kpi icon="bldg" tone="violet" label="EMPRESAS ATIVAS" value={ov ? ov.active_tenants : "…"}
          sub={`${paid} paga${paid === 1 ? "" : "s"} · ${trial} em teste`} pct={ov && ov.tenants ? (ov.active_tenants / ov.tenants) * 100 : null} />
        <Kpi icon="team" tone="green" label="COLABORADORES" value={ov ? ov.employees.toLocaleString("pt-BR") : "…"} sub="em todas as empresas" />
        <Kpi icon="brief" tone="amber" label="VAGAS ABERTAS" value={ov ? ov.open_opportunities : "…"}
          sub={ov ? `${ov.active_professionals} profissional(is) ativo(s) · comissão 30d ${brl(ov.commission_30d)}` : ""} />
      </div>
      <div className="cols">
        <Panel title="Demonstrações e POCs" sub="Empresas testando a Tavat agora" flush
          action={<Link href="/admin/demonstracoes" className="lnk">Ver todas</Link>}>
          <DemoTable rows={demos.slice(0, 5)} onChange={t.reload} />
        </Panel>
        <Panel title="Atividade recente" action={<Link href="/admin/atividade" className="lnk">Ver tudo</Link>}>
          <ActivityFeed limit={7} />
        </Panel>
      </div>
      <div className="cols">
        <Panel title="Empresas" flush action={
          <div className="seg sm" role="group" aria-label="Filtrar empresas">
            {([["all", "Todas"], ["paid", "Pagas"], ["trial", "Em teste"]] as const).map(([k, l]) => (
              <button key={k} className={filter === k ? "on" : ""} aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>))}
          </div>}>
          <div className="scroll">
            <table className="tbl">
              <thead><tr><th>Empresa</th><th>Plano</th><th>Pessoas</th><th>Status</th><th className="r">Mensal</th></tr></thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.tenant_id}>
                    <td><b>{r.name}</b><div className="muted small">{r.companies} empresa(s) · {r.users} usuário(s)</div></td>
                    <td>{r.plan_name ?? "—"}</td>
                    <td>{r.employees}{r.max_employees ? ` / ${r.max_employees}` : ""}</td>
                    <td><SubTag row={r} /></td>
                    <td className="r"><b>{brl(r.monthly_estimate)}</b></td>
                  </tr>))}
                {!shown.length && <tr><td colSpan={5} className="muted">{t.data ? "Nenhuma empresa nesse filtro." : "Carregando…"}</td></tr>}
              </tbody>
            </table>
          </div>
        </Panel>
        <Panel title="Empresas por plano" action={<Link href="/admin/planos" className="lnk">Gerenciar planos</Link>}>
          {rows.length > 0 && (
            <>
              <div className="stack" aria-hidden="true">
                {byPlan.map(([k, n], i) => <i key={k} style={{ flex: n, background: COLORS[i % COLORS.length] }} />)}
              </div>
              <ul className="legend-list">
                {byPlan.map(([k, n], i) => <li key={k}><span style={{ background: COLORS[i % COLORS.length] }} />{k}<b>{n}</b></li>)}
              </ul>
            </>
          )}
        </Panel>
      </div>
      {creating && plans.data && (
        <NewTenant plans={plans.data} initialKind={creating === "demo" ? "trial" : "paid"}
          onClose={(m) => { setCreating(null); t.reload(); if (m) setMsg(m); }} />
      )}
    </>
  );
}

function SubTag({ row }: { row: TenantRow }) {
  if (row.status !== "active") return <span className="tag bad">Suspensa</span>;
  if (row.ends_at && new Date(row.ends_at) < new Date()) return <span className="tag bad">Vencida</span>;
  const s = row.subscription_status;
  return s ? <span className={`tag ${SUB[s]?.[1]}`}>{SUB[s]?.[0]}</span> : <span className="tag">Sem plano</span>;
}

function timeLeft(iso: string) {
  const h = (new Date(iso).getTime() - Date.now()) / 36e5;
  if (h <= 0) return "vencida";
  return h >= 48 ? `${Math.round(h / 24)} dias` : `${Math.max(1, Math.round(h))} h`;
}

function DemoTable({ rows, onChange }: { rows: TenantRow[]; onChange: () => void }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  async function extend(r: TenantRow) {
    setBusy(r.tenant_id); setErr("");
    try { await api(`/admin/tenants/${r.tenant_id}/extend`, { method: "POST", body: JSON.stringify({ hours: 48 }) }); onChange(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(""); }
  }
  if (!rows.length) return <p className="muted pad">Nenhuma demonstração ou POC em andamento.</p>;
  return (
    <div className="scroll">
      {err && <div className="pad"><Alert>{err}</Alert></div>}
      <table className="tbl">
        <thead><tr><th>Empresa</th><th>Plano</th><th>Uso</th><th>Termina</th><th /></tr></thead>
        <tbody>{rows.map((r) => {
          const pct = r.max_employees ? (r.employees / r.max_employees) * 100 : 0;
          const left = timeLeft(r.ends_at!);
          return (
            <tr key={r.tenant_id}>
              <td><b>{r.name}</b><div className="muted small">desde {fmtDate(r.created_at)}</div></td>
              <td><span className="tag warn">{r.plan_name}</span></td>
              <td style={{ minWidth: 130 }}>
                <div className="small muted">{r.employees}{r.max_employees ? ` de ${r.max_employees}` : ""} pessoas</div>
                {r.max_employees && <div className="meter sm" aria-hidden="true"><i style={{ width: `${Math.max(2, Math.min(100, pct))}%` }} /></div>}
              </td>
              <td><b className={left === "vencida" ? "bad-txt" : ""}>{left}</b></td>
              <td className="r"><button className="btn ghost sm" disabled={busy === r.tenant_id} onClick={() => extend(r)}>+48 h</button></td>
            </tr>);
        })}</tbody>
      </table>
    </div>
  );
}

function AdminDemos() {
  const t = useApi<TenantRow[]>("/admin/tenants");
  const rows = (t.data ?? []).filter((r) => r.ends_at).sort((a, b) => a.ends_at!.localeCompare(b.ends_at!));
  return (
    <>
      <PageHead eyebrow="COMERCIAL" title="Demonstrações e POCs"
        desc="Empresas em teste, do prazo mais curto para o mais longo. Prorrogar soma horas a partir de agora ou do fim atual." />
      <Panel title={`${rows.length} em andamento`} flush><DemoTable rows={rows} onChange={t.reload} /></Panel>
    </>
  );
}

type Activity = { at: string; tenant_id: string | null; tenant_name: string | null; entity: string; action: string; n: number;
  detail: string | null; tavat_actor: string | null };

const plural = (n: number, one: string, many: string) => (n === 1 ? `1 ${one}` : `${n} ${many}`);

function describe(a: Activity): string {
  const n = a.n;
  switch (a.entity) {
    case "workforce.employees":
      return a.action === "ACTIVATION_CODE_CREATED" ? `gerou ${plural(n, "código de primeiro acesso", "códigos de primeiro acesso")}`
        : `cadastrou ${plural(n, "colaborador", "colaboradores")}`;
    case "scheduling.schedule_versions":
      if (a.action === "STATUS_published") return n === 1 ? "publicou uma escala" : `publicou ${n} escalas`;
      if (a.action === "STATUS_discarded") return "descartou um rascunho de escala";
      if (a.action.startsWith("STATUS_")) return "mudou o status de uma escala";
      return a.detail === "assistant" ? "pediu ao assistente um rascunho de escala" : `gerou ${plural(n, "rascunho de escala", "rascunhos de escala")}`;
    case "marketplace.opportunities":
      if (a.action === "INSERT") return n === 1 && a.detail ? `abriu a vaga “${a.detail}”` : `abriu ${plural(n, "vaga", "vagas")}`;
      return "atualizou vagas";
    case "marketplace.applications":
      return a.action === "INSERT" ? `recebeu ${plural(n, "candidatura", "candidaturas")}` : "respondeu candidaturas";
    case "engagements.engagements":
      return a.action === "INSERT" ? `contratou ${plural(n, "profissional", "profissionais")}` : "atualizou trabalhos do marketplace";
    case "billing.subscriptions": {
      const [op, st] = [a.action.split("_")[0], a.action.split("_").slice(1).join("_")];
      return `${op === "INSERT" ? "assinatura criada" : "assinatura alterada"}${a.detail ? `: ${a.detail}` : ""}${st ? ` (${SUB[st]?.[0] ?? st})` : ""}`;
    }
    case "platform.tenants": return "empresa criada pela equipe Tavat";
    case "identity.memberships": return `ganhou ${plural(n, "novo acesso", "novos acessos")}`;
    case "scheduling.transfers": return `remanejou ${plural(n, "pessoa", "pessoas")} entre equipes`;
    case "organization.branches": return a.action === "INSERT" ? `criou ${plural(n, "unidade", "unidades")}` : "ajustou unidades";
    case "organization.teams": return a.action === "INSERT" ? `criou ${plural(n, "equipe", "equipes")}` : "ajustou equipes";
    case "workforce.absences": return `registrou ${plural(n, "ausência", "ausências")}`;
    default: return `${a.action.toLowerCase()} em ${a.entity}`;
  }
}

function ago(iso: string) {
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 6e4);
  if (m < 1) return "agora";
  if (m < 60) return `há ${m} min`;
  const h = Math.round(m / 60);
  if (h < 24) return `há ${h} h`;
  const d = Math.round(h / 24);
  return d === 1 ? "ontem" : `há ${d} dias`;
}

const TONES = ["acc", "amber", "green", "violet"];
function tone(s: string) { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) >>> 0; return TONES[h % TONES.length]; }

function ActivityFeed({ limit }: { limit: number }) {
  const a = useApi<Activity[]>(`/admin/activity?limit=${limit}`);
  if (!a.data) return <p className="muted">{a.error || "Carregando…"}</p>;
  if (!a.data.length) return <p className="muted">Nada nos últimos 90 dias.</p>;
  return (
    <ul className="feed">
      {a.data.map((x, i) => {
        const who = x.tavat_actor ?? x.tenant_name ?? "Tavat";
        return (
          <li key={i}>
            <span className={`av ${tone(who)}`}>{initials(who)}</span>
            <div><p><b>{who}</b> {describe(x)}</p><small>{ago(x.at)}{x.tavat_actor && x.tenant_name ? ` · ${x.tenant_name}` : ""}</small></div>
          </li>);
      })}
    </ul>
  );
}

function AdminActivityPage() {
  return (
    <>
      <PageHead eyebrow="SISTEMA" title="Atividade"
        desc="O que aconteceu nas empresas nos últimos 90 dias, agrupado. Sem nomes nem dados dos colaboradores." />
      <Panel title="Últimos eventos"><ActivityFeed limit={100} /></Panel>
    </>
  );
}

function AdminOpportunities() {
  const [status, setStatus] = useState("open");
  const o = useApi<{ id: string; tenant_name: string; title: string; area: string; work_date: string; start_time: string;
    end_time: string; slots: number; daily_rate: number; city: string; state: string | null; status: string; source: string;
    applicants: number; accepted: number }[]>(`/admin/opportunities${status ? `?status_=${status}` : ""}`);
  const ST: Record<string, [string, string]> = { open: ["Aberta", "acc"], filled: ["Preenchida", "ok"], cancelled: ["Cancelada", ""], closed: ["Encerrada", ""] };
  return (
    <>
      <PageHead eyebrow="MARKETPLACE" title="Vagas" desc="Vagas abertas pelas empresas no marketplace de profissionais." />
      <Panel title={o.data ? plural(o.data.length, "vaga", "vagas") : "Vagas"} flush action={
        <div className="seg sm" role="group" aria-label="Filtrar vagas">
          {([["open", "Abertas"], ["filled", "Preenchidas"], ["", "Todas"]] as const).map(([k, l]) => (
            <button key={l} className={status === k ? "on" : ""} aria-pressed={status === k} onClick={() => setStatus(k)}>{l}</button>))}
        </div>}>
        <div className="scroll">
          <table className="tbl">
            <thead><tr><th>Vaga</th><th>Empresa</th><th>Quando</th><th>Vagas</th><th>Candidaturas</th><th className="r">Diária</th><th>Status</th></tr></thead>
            <tbody>
              {(o.data ?? []).map((r) => (
                <tr key={r.id}>
                  <td><b>{r.title}</b><div className="muted small">{r.area}{r.source === "coverage_gap" ? " · lacuna da escala" : ""}</div></td>
                  <td>{r.tenant_name}<div className="muted small">{[r.city, r.state].filter(Boolean).join(" · ")}</div></td>
                  <td>{fmtDate(r.work_date, { weekday: "short", day: "2-digit", month: "2-digit" })}<div className="muted small">{r.start_time.slice(0, 5)}–{r.end_time.slice(0, 5)}</div></td>
                  <td>{r.slots}</td>
                  <td>{r.applicants}{r.accepted ? ` · ${r.accepted} aceita(s)` : ""}</td>
                  <td className="r"><b>{brl(r.daily_rate)}</b></td>
                  <td><span className={`tag ${ST[r.status]?.[1] ?? ""}`}>{ST[r.status]?.[0] ?? r.status}</span></td>
                </tr>))}
              {o.data && !o.data.length && <tr><td colSpan={7} className="muted">Nenhuma vaga.</td></tr>}
              {!o.data && <tr><td colSpan={7} className="muted">{o.error || "Carregando…"}</td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}

function AdminStaff() {
  const can = useCan();
  const me = useContext(MeCtx);
  const s = useApi<StaffRow[]>("/admin/staff");
  const roles = useApi<{ role: string; label: string; description: string | null }[]>("/admin/roles");
  const [inviting, setInviting] = useState(false);
  const [code, setCode] = useState<{ name: string; code: string } | null>(null);
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  const manage = can("staff.manage");
  async function patch(r: StaffRow, body: object) {
    setMsg(null);
    try { await api(`/admin/staff/${r.user_id}`, { method: "PATCH", body: JSON.stringify(body) }); s.reload(); }
    catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }
  async function reset2fa(r: StaffRow) {
    if (!window.confirm(`Redefinir a verificação em duas etapas de ${r.full_name}? A pessoa ativa de novo no próximo login.`)) return;
    try { await api(`/admin/staff/${r.user_id}/reset-2fa`, { method: "POST" }); setMsg({ kind: "ok", text: "Verificação redefinida e sessões encerradas." }); }
    catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }
  return (
    <>
      <PageHead eyebrow="SISTEMA" title="Equipe Tavat" desc="Quem tem acesso ao backoffice e com qual papel.">
        {manage && <button className="btn" onClick={() => setInviting(true)}><Icon name="plus" size={16} /> Incluir pessoa</button>}
      </PageHead>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <Panel title="Pessoas" flush>
        <div className="scroll">
          <table className="tbl">
            <thead><tr><th>Nome</th><th>Papel</th><th>Carteira</th><th>Último acesso</th><th>Status</th>{manage && <th />}</tr></thead>
            <tbody>{(s.data ?? []).map((r) => (
              <tr key={r.user_id}>
                <td><b>{r.full_name}</b><br /><span className="muted small">{r.email ?? "—"}</span></td>
                <td>{manage && r.user_id !== me?.user_id && r.active ? (
                  <select className="input sm" value={r.role} onChange={(e) => patch(r, { role: e.target.value })} aria-label={`Papel de ${r.full_name}`}>
                    {(roles.data ?? []).map((x) => <option key={x.role} value={x.role}>{x.label}</option>)}
                  </select>) : r.role_label ?? ROLE_NAME[r.role] ?? r.role}</td>
                <td>{r.accounts ? `${r.accounts} empresa(s)` : <span className="muted">—</span>}</td>
                <td className="small">{r.last_sign_in_at ? new Date(r.last_sign_in_at).toLocaleDateString("pt-BR") : <span className="muted">nunca</span>}</td>
                <td><span className={`tag ${r.active ? "ok" : ""}`}>{r.active ? "Ativo" : "Inativo"}</span></td>
                {manage && (
                  <td className="row" style={{ flexWrap: "nowrap", justifyContent: "flex-end" }}>
                    {r.user_id !== me?.user_id && r.active && <button className="btn ghost sm" onClick={() => reset2fa(r)}>Redefinir 2 etapas</button>}
                    {r.user_id !== me?.user_id && (
                      <button className="btn ghost sm" onClick={() => (r.active ? window.confirm(`Tirar o acesso de ${r.full_name} ao backoffice? As empresas da carteira ficam sem responsável.`) : true) && patch(r, { active: !r.active })}>
                        {r.active ? "Desativar" : "Reativar"}</button>
                    )}
                  </td>
                )}
              </tr>))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel title="Papéis">
        <ul className="role-list">
          {(roles.data ?? []).map((x) => <li key={x.role}><b>{x.label}</b>{x.description && <span className="muted"> · {x.description}</span>}</li>)}
        </ul>
      </Panel>
      {inviting && roles.data && <StaffInvite roles={roles.data} onClose={(r) => {
        setInviting(false); s.reload();
        if (r?.code) setCode({ name: r.name, code: r.code }); else if (r) setMsg({ kind: "ok", text: `${r.name} já tinha conta: o backoffice aparece no próximo login.` });
      }} />}
      {code && (
        <Modal title="Código de primeiro acesso" onClose={() => setCode(null)}>
          <p className="muted">Enviamos para o WhatsApp ou e-mail de {code.name}. Se não chegar, entregue este código (vale uma vez):</p>
          <div className="code">{code.code}</div>
          <p className="muted small">No primeiro login, o backoffice pede para ativar a verificação em duas etapas.</p>
        </Modal>
      )}
    </>
  );
}

function StaffInvite({ roles, onClose }: { roles: { role: string; label: string }[]; onClose: (r?: { name: string; code?: string }) => void }) {
  const [f, setF] = useState({ cpf: "", full_name: "", email: "", phone: "", role: "cs" });
  const [error, setError] = useState("");
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const r = await api<{ code?: string }>("/admin/staff", { method: "POST", body: JSON.stringify({
        ...f, cpf: f.cpf.replace(/\D/g, ""), phone: f.phone || null }) });
      onClose({ name: f.full_name, code: r.code });
    } catch (err) { setError(errMsg(err)); }
  }
  return (
    <Modal title="Incluir pessoa na equipe Tavat" onClose={() => onClose()}>
      <form onSubmit={save}>
        <div className="two">
          <label className="field"><span className="lbl">CPF</span>
            <input className="input" required inputMode="numeric" value={f.cpf} onChange={(e) => setF({ ...f, cpf: e.target.value })} /></label>
          <label className="field"><span className="lbl">Nome completo</span>
            <input className="input" required minLength={3} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></label>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">E-mail</span>
            <input className="input" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
          <label className="field"><span className="lbl">Celular (WhatsApp)</span>
            <input className="input" inputMode="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></label>
        </div>
        <label className="field"><span className="lbl">Papel</span>
          <select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>
            {roles.map((r) => <option key={r.role} value={r.role}>{r.label}</option>)}
          </select></label>
        <Alert>{error}</Alert>
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn">Incluir</button></div>
      </form>
    </Modal>
  );
}

type AdminInvoice = { id: string; tenant_id: string; tenant_name: string; description: string | null; amount: number;
  due_date: string; status: string; billing_type: string | null; invoice_url: string | null; paid_at: string | null; provider: string };
const INV_ST: Record<string, [string, string]> = { pending: ["A vencer", "warn"], overdue: ["Vencida", "bad"], paid: ["Paga", "ok"],
  refunded: ["Estornada", ""], cancelled: ["Cancelada", ""] };

function AdminInvoices() {
  const [st, setSt] = useState("");
  const inv = useApi<AdminInvoice[]>(`/admin/billing/invoices${st ? `?status_=${st}` : ""}`);
  const rows = inv.data ?? [];
  const sum = (k: string) => rows.filter((r) => r.status === k).reduce((a, r) => a + r.amount, 0);
  return (
    <>
      <PageHead eyebrow="COMERCIAL" title="Faturas" desc="Cobranças das assinaturas (Asaas). Atualiza sozinho pelo webhook." />
      <div className="kpis">
        <Kpi icon="cash" label="Recebido (lista)" value={brl(sum("paid"))} tone="green" />
        <Kpi icon="clock" label="A vencer" value={brl(sum("pending"))} tone="amber" />
        <Kpi icon="cash" label="Vencido" value={brl(sum("overdue"))} tone="violet" />
      </div>
      <div className="row" style={{ margin: "12px 0" }}>
        {([["", "Todas"], ["overdue", "Vencidas"], ["pending", "A vencer"], ["paid", "Pagas"]] as const).map(([k, l]) => (
          <button key={k} className={`chip${st === k ? " on" : ""}`} onClick={() => setSt(k)}>{l}</button>))}
      </div>
      <div className="card scroll">
        {!inv.data ? <p className="muted">{inv.error || "Carregando…"}</p> : (
          <table className="tbl">
            <thead><tr><th>Empresa</th><th>Vencimento</th><th>Valor</th><th>Forma</th><th>Status</th><th /></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><b>{r.tenant_name}</b><br /><span className="muted small">{r.description ?? "—"}</span></td>
                  <td>{fmtDate(r.due_date, { day: "2-digit", month: "2-digit", year: "numeric" })}</td>
                  <td>{brl(r.amount)}</td>
                  <td className="small">{r.billing_type ?? "—"}{r.provider === "simulated" && <span className="muted"> · teste</span>}</td>
                  <td><span className={`tag ${INV_ST[r.status]?.[1]}`}>{INV_ST[r.status]?.[0] ?? r.status}</span></td>
                  <td>{r.invoice_url && <a className="btn ghost sm" href={r.invoice_url} target="_blank" rel="noreferrer">Abrir</a>}</td>
                </tr>
              ))}
              {rows.length === 0 && <tr><td colSpan={6} className="muted">Nenhuma fatura.</td></tr>}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}

type LegalDoc = { id: string; kind: LegalKind; version: string; title: string; summary: string | null;
  published_at: string | null; acceptances: number };

type LegalKind = "terms" | "privacy" | "marketplace";
const LEGAL_TITLE: Record<LegalKind, string> = { terms: "Termos de uso", privacy: "Política de privacidade",
  marketplace: "Termos do marketplace para empresas" };

function AdminLegal() {
  const can = useCan();
  const docs = useApi<LegalDoc[]>("/admin/legal");
  const [form, setForm] = useState<{ kind: LegalKind; version: string; title: string; summary: string; body_md: string } | null>(null);
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  async function publish(e: React.FormEvent) {
    e.preventDefault();
    if (!form || !window.confirm(form.kind === "marketplace"
      ? "Publicar? O admin de cada empresa com o marketplace ativado vai precisar aceitar a versão nova para publicar vagas."
      : "Publicar? Todos os usuários vão precisar aceitar a versão nova no próximo acesso.")) return;
    try {
      await api("/admin/legal", { method: "POST", body: JSON.stringify(form) });
      setForm(null); docs.reload(); setMsg({ kind: "ok", text: "Versão publicada." });
    } catch (err) { setMsg({ kind: "err", text: errMsg(err) }); }
  }
  async function startFrom(kind: LegalKind) {
    const cur = await api<{ version: string; title: string; body_md: string }>(`/legal/${kind}`).catch(() => null);
    const next = cur ? cur.version.replace(/(\d+)$/, (n) => String(+n + 1)) : "1.0";
    setForm({ kind, version: next, title: cur?.title ?? LEGAL_TITLE[kind],
      summary: "", body_md: cur?.body_md ?? "" });
  }
  return (
    <>
      <PageHead eyebrow="SISTEMA" title="Termos e privacidade" desc="Versões publicadas e quantas pessoas aceitaram cada uma.">
        {can("legal.publish") && <>
          <button className="btn ghost" onClick={() => startFrom("terms")}>Nova versão dos termos</button>
          <button className="btn ghost" onClick={() => startFrom("privacy")}>Nova versão da privacidade</button>
          <button className="btn ghost" onClick={() => startFrom("marketplace")}>Nova versão dos termos do marketplace</button></>}
      </PageHead>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <div className="card scroll">
        <table className="tbl">
          <thead><tr><th>Documento</th><th>Versão</th><th>Publicado</th><th>Aceites</th><th /></tr></thead>
          <tbody>{(docs.data ?? []).map((d) => (
            <tr key={d.id}>
              <td><b>{d.title}</b>{d.summary && <><br /><span className="muted small">{d.summary}</span></>}</td>
              <td>{d.version}</td>
              <td>{d.published_at ? new Date(d.published_at).toLocaleDateString("pt-BR") : "—"}</td>
              <td>{d.acceptances}</td>
              <td>{d.kind !== "marketplace" && <a className="btn ghost sm" href={d.kind === "terms" ? "/termos" : "/privacidade"} target="_blank" rel="noreferrer">Ver vigente</a>}</td>
            </tr>))}
          </tbody>
        </table>
      </div>
      <p className="muted small" style={{ marginTop: 8 }}>O texto inicial é uma minuta: passe pela revisão jurídica antes de publicar a versão definitiva.</p>
      {form && (
        <Modal title={form.kind === "terms" ? "Nova versão dos termos" : "Nova versão da privacidade"} onClose={() => setForm(null)} wide>
          <form onSubmit={publish}>
            <div className="two">
              <label className="field"><span className="lbl">Versão</span>
                <input className="input" required pattern="[0-9]+(\.[0-9]+){0,2}" value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} /></label>
              <label className="field"><span className="lbl">Título</span>
                <input className="input" required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
            </div>
            <label className="field"><span className="lbl">O que mudou (aparece no aviso para os usuários)</span>
              <input className="input" required minLength={3} value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })} /></label>
            <label className="field"><span className="lbl">Texto (markdown simples: # título, - lista, **negrito**)</span>
              <textarea className="input" rows={14} required minLength={50} value={form.body_md} onChange={(e) => setForm({ ...form, body_md: e.target.value })} /></label>
            <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn">Publicar</button></div>
          </form>
        </Modal>
      )}
    </>
  );
}

type AsstAction = { type: "extend"; tenant_id: string; hours: number; reason: string } | { type: "open_tenant"; tenant_id: string; name: string };
type AsstMsg = { role: "user" | "assistant"; text: string; actions?: AsstAction[] };
const ASST_SUGGESTIONS = ["Quais demonstrações vencem esta semana?", "Quem pode virar cliente pago?", "Resumo do marketplace"];

function AdminAssistant({ userName }: { userName: string }) {
  const router = useRouter();
  const st = useApi<{ enabled: boolean }>("/admin/assistant/status");
  const [msgs, setMsgs] = useState<AsstMsg[]>([]);
  const [conv, setConv] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [err, setErr] = useState("");
  const [done, setDone] = useState<Record<string, string>>({});
  const off = st.data ? !st.data.enabled : false;

  async function send(t: string) {
    const q = t.trim();
    if (!q || busy || off) return;
    const next = [...msgs, { role: "user" as const, text: q }];
    setMsgs(next); setText(""); setBusy(true); setErr(""); setStatus("Consultando o backoffice…");
    let streamed = "";
    const show = (t: string) => setMsgs([...next, { role: "assistant", text: t }]);
    try {
      const r = await askStream<AsstAction>("/admin/assistant", { message: q, conversation_id: conv }, {
        onText: (c) => { streamed += c; setStatus(""); show(streamed); },
        onTool: (label) => { streamed = ""; setMsgs(next); setStatus(label); },
      });
      setMsgs([...next, { role: "assistant", text: r.reply || "Pronto.", actions: r.actions }]);
      if (r.conversation_id) setConv(r.conversation_id);
    } catch (e) { setErr(errMsg(e)); setMsgs(msgs); setText(q); } finally { setBusy(false); setStatus(""); }
  }
  async function run(a: AsstAction, key: string) {
    if (a.type === "open_tenant") return router.push(`/admin/empresas?q=${encodeURIComponent(a.name)}`);
    if (!confirm(`Prorrogar a demonstração por ${a.hours} h?`)) return;
    try {
      const r = await api<{ ends_at: string }>(`/admin/tenants/${a.tenant_id}/extend`, { method: "POST", body: JSON.stringify({ hours: a.hours }) });
      setDone((d) => ({ ...d, [key]: `Prorrogada até ${new Date(r.ends_at).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}` }));
    } catch (e) { setDone((d) => ({ ...d, [key]: errMsg(e) })); }
  }
  return (
    <div className="asst">
      <div className="ah">
        <span className="ic"><Icon name="spark" /></span>
        <div><h2>Assistente Tavat</h2><p>Empresas, planos e marketplace</p></div>
        <button className="ib" onClick={() => { setMsgs([]); setConv(null); setErr(""); }} aria-label="Nova conversa" title="Nova conversa"><Icon name="plus" size={17} /></button>
      </div>
      <div className="ab" aria-live="polite">
        {!msgs.length && (
          <div className="bot"><p>Olá, {userName.split(" ")[0]}. Posso achar demonstrações perto do fim, comparar planos, resumir o marketplace e o que as empresas andam fazendo.</p></div>
        )}
        {off && <div className="alert info small">Assistente desligado: falta a chave do Claude. Coloque a chave da plataforma em Uso da IA.</div>}
        {msgs.map((m, i) => m.role === "user"
          ? <div key={i} className="me">{m.text}</div>
          : (
            <div key={i} className="bot">
              <p>{m.text}</p>
              {!!m.actions?.length && (
                <div className="acts">{m.actions.map((a, j) => {
                  const key = `${i}-${j}`;
                  return done[key] ? <span key={key} className="small ok-txt">{done[key]}</span> : (
                    <button key={key} className={`btn sm${a.type === "extend" ? "" : " ghost"}`} onClick={() => run(a, key)}
                      title={a.type === "extend" ? a.reason : undefined}>
                      {a.type === "extend" ? `Prorrogar ${a.hours >= 48 && a.hours % 24 === 0 ? `${a.hours / 24} dias` : `${a.hours} h`}` : `Abrir ${a.name}`}
                    </button>);
                })}</div>
              )}
            </div>))}
        {busy && status && <div className="bot typing">{status}</div>}
        {err && <Alert>{err}</Alert>}
      </div>
      <div className="af">
        <div className="chips">
          {ASST_SUGGESTIONS.map((s) => <button key={s} className="chip" disabled={busy || off} onClick={() => send(s)}>{s}</button>)}
        </div>
        <form className="box" onSubmit={(e) => { e.preventDefault(); send(text); }}>
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} disabled={busy || off}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }}
            placeholder="Ex.: quais demonstrações vencem esta semana?" aria-label="Mensagem para o assistente" />
          <button className="btn" disabled={busy || off || !text.trim()} aria-label="Enviar"><Icon name="send" size={16} /></button>
        </form>
        <p className="muted small">Vê números das empresas, nunca dados pessoais dos colaboradores. Toda ação pede sua confirmação.</p>
      </div>
    </div>
  );
}

function AdminTenants() {
  const q = (useSearchParams().get("q") ?? "").toLowerCase();
  const t = useApi<TenantRow[]>("/admin/tenants");
  const plans = useApi<Plan[]>("/admin/plans");
  const can = useCan();
  const me = useContext(MeCtx);
  const [mine, setMine] = useState(false);
  const [stage, setStage] = useState("");
  const [sales, setSales] = useState<TenantRow | null>(null);
  const [charge, setCharge] = useState<TenantRow | null>(null);
  const [edit, setEdit] = useState<TenantRow | null>(null);
  const [mkt, setMkt] = useState<TenantRow | null>(null);
  const [creating, setCreating] = useState(false);
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  async function toggle(row: TenantRow) {
    setMsg(null);
    try {
      await api(`/admin/tenants/${row.tenant_id}`, { method: "PATCH",
        body: JSON.stringify({ status: row.status === "active" ? "suspended" : "active" }) });
      t.reload();
    } catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }
  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        {q && <span className="chip on">Busca: {q} <Link href="/admin/empresas" aria-label="Limpar busca">×</Link></span>}
        <button className={`chip${mine ? " on" : ""}`} onClick={() => setMine(!mine)}>Minhas contas</button>
        <select className="input sm" style={{ width: "auto" }} value={stage} onChange={(e) => setStage(e.target.value)} aria-label="Etapa do funil">
          <option value="">Todas as etapas</option>
          {Object.entries(STAGE).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <span style={{ flex: 1 }} />
        {can("tenants.create") && <button className="btn" onClick={() => setCreating(true)}><Icon name="plus" size={16} /> Nova empresa</button>}
      </div>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <div className="card scroll">
        {!t.data ? <p className="muted">{t.error || "Carregando…"}</p> : (
          <table className="tbl">
            <thead><tr><th>Empresa</th><th>Comercial</th><th>Colab.</th><th>Plano</th><th>Mensal</th><th>Marketplace 30d</th><th>Status</th><th /></tr></thead>
            <tbody>
              {t.data.filter((r) => (!q || `${r.name} ${r.slug}`.toLowerCase().includes(q))
                && (!mine || r.account_manager_id === me?.user_id) && (!stage || r.sales_stage === stage)).map((r) => (
                <tr key={r.tenant_id}>
                  <td><b>{r.name}</b><br /><span className="muted small">{r.slug} · desde {fmtDate(r.created_at, { month: "short", year: "numeric" })}</span></td>
                  <td>{r.sales_stage && <span className={`tag ${STAGE[r.sales_stage]?.[1]}`}>{STAGE[r.sales_stage]?.[0]}</span>}
                    <br /><span className="muted small">{r.account_manager_name ?? "sem responsável"}{r.lead_source && ` · ${r.lead_source}`}</span></td>
                  <td>{r.employees}<br /><span className="muted small">{r.users} usuário(s)</span></td>
                  <td>{r.plan_name ?? "—"} {r.subscription_status && <span className={`tag ${SUB[r.subscription_status]?.[1]}`}>{SUB[r.subscription_status]?.[0]}</span>}
                    <br /><span className="muted small">{r.max_employees ? `${r.employees}/${r.max_employees} pessoas` : `${r.seats ?? 0} vidas`}
                    {r.ends_at && (new Date(r.ends_at) < new Date() ? " · vencida" : ` · até ${new Date(r.ends_at).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}`)}</span></td>
                  <td>{brl(r.monthly_estimate)}</td>
                  <td>{r.opportunities_30d} vagas · {brl(r.gmv_30d)}</td>
                  <td><SubTag row={r} /></td>
                  <td className="row" style={{ flexWrap: "nowrap" }}>
                    {can("tenants.sales") && <button className="btn ghost sm" onClick={() => setSales(r)}>Comercial</button>}
                    {can("subscriptions.edit") && <button className="btn ghost sm" onClick={() => setEdit(r)}>Assinatura</button>}
                    {can("subscriptions.edit") && <button className="btn ghost sm" onClick={() => setMkt(r)}>Marketplace</button>}
                    {can("subscriptions.edit") && !!r.monthly_estimate && r.plan !== null && <button className="btn ghost sm" onClick={() => setCharge(r)}>Cobrar</button>}
                    {can("tenants.status") && <button className="btn ghost sm" onClick={() => toggle(r)}>{r.status === "active" ? "Suspender" : "Reativar"}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {edit && plans.data && <SubscriptionForm row={edit} plans={plans.data} onClose={() => { setEdit(null); t.reload(); }} />}
      {sales && <SalesForm row={sales} onClose={() => { setSales(null); t.reload(); }} />}
      {mkt && <MarketplaceForm row={mkt} onClose={(m) => { setMkt(null); if (m) setMsg({ kind: "ok", text: m }); }} />}
      {charge && <ChargeForm row={charge} onClose={(m) => { setCharge(null); t.reload(); if (m) setMsg({ kind: "ok", text: m }); }} />}
      {creating && plans.data && <NewTenant plans={plans.data} onClose={(m) => { setCreating(false); t.reload(); if (m) setMsg({ kind: "ok", text: m }); }} />}
    </>
  );
}

/** Percentual da reserva paga deste cliente (padrão 20% da diária, decidido pela Tavat). */
function MarketplaceForm({ row, onClose }: { row: TenantRow; onClose: (m?: string) => void }) {
  const st = useApi<{ active: boolean; activated: boolean; reserve_fee_pct: number | null; default_reserve_fee_pct: number }>(
    `/admin/tenants/${row.tenant_id}/marketplace`);
  const [pct, setPct] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const value = pct ?? (st.data?.reserve_fee_pct != null ? String(st.data.reserve_fee_pct) : "");
  async function save() {
    setMsg("");
    try {
      await api(`/admin/tenants/${row.tenant_id}/marketplace`, { method: "PUT",
        body: JSON.stringify({ reserve_fee_pct: value === "" ? null : +value }) });
      onClose(value === "" ? "Reserva volta ao percentual padrão." : `Reserva de ${row.name}: ${value}% da diária.`);
    } catch (e) { setMsg(errMsg(e)); }
  }
  return (
    <Modal title={`Marketplace · ${row.name}`} onClose={() => onClose()}>
      {!st.data ? <p className="muted">{st.error || "Carregando…"}</p> : !st.data.activated ? (
        <p className="muted">Esta empresa ainda não ativou o marketplace. O percentual da reserva só pode ser definido depois da ativação.</p>
      ) : (
        <>
          <p className="muted small">{st.data.active ? "Marketplace ativo." : "Marketplace desativado pela empresa."} A reserva paga é
            um percentual da diária pago ao profissional que fica disponível, acionado ou não.</p>
          <label className="field"><span className="lbl">Reserva (% da diária)</span>
            <input className="input" type="number" min={0} max={100} step="0.5" value={value}
              placeholder={`padrão: ${st.data.default_reserve_fee_pct}%`} onChange={(e) => setPct(e.target.value)} /></label>
          <p className="muted small">Deixe em branco para usar o padrão ({st.data.default_reserve_fee_pct}%). Vale para as reservas aceitas daqui em diante.</p>
          <Alert>{msg}</Alert>
          <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn" onClick={save}>Salvar</button></div>
        </>
      )}
    </Modal>
  );
}

const LEAD_SOURCES = ["Landing", "Indicação", "Evento", "Prospecção ativa", "Parceiro", "Outro"];

function SalesForm({ row, onClose }: { row: TenantRow; onClose: () => void }) {
  const staff = useApi<StaffRow[]>("/admin/staff");
  const [f, setF] = useState({ account_manager_id: row.account_manager_id ?? "", sales_stage: row.sales_stage ?? "lead",
    lead_source: row.lead_source ?? "", lost_reason: row.lost_reason ?? "" });
  const [msg, setMsg] = useState("");
  async function save() {
    try {
      await api(`/admin/tenants/${row.tenant_id}`, { method: "PATCH", body: JSON.stringify({
        ...f, lead_source: f.lead_source || null, lost_reason: f.sales_stage === "lost" ? f.lost_reason || null : null }) });
      onClose();
    } catch (e) { setMsg(errMsg(e)); }
  }
  return (
    <Modal title={`Comercial · ${row.name}`} onClose={onClose}>
      <label className="field"><span className="lbl">Responsável pela conta</span>
        <select className="input" value={f.account_manager_id} onChange={(e) => setF({ ...f, account_manager_id: e.target.value })}>
          <option value="">Sem responsável</option>
          {(staff.data ?? []).filter((x) => x.active && ["owner", "account_manager", "sales", "cs"].includes(x.role)).map((x) => (
            <option key={x.user_id} value={x.user_id}>{x.full_name} · {x.role_label}</option>))}
        </select></label>
      <div className="two">
        <label className="field"><span className="lbl">Etapa</span>
          <select className="input" value={f.sales_stage} onChange={(e) => setF({ ...f, sales_stage: e.target.value })}>
            {Object.entries(STAGE).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select></label>
        <label className="field"><span className="lbl">Origem</span>
          <select className="input" value={f.lead_source} onChange={(e) => setF({ ...f, lead_source: e.target.value })}>
            <option value="">—</option>
            {LEAD_SOURCES.map((x) => <option key={x}>{x}</option>)}
          </select></label>
      </div>
      {f.sales_stage === "lost" && (
        <label className="field"><span className="lbl">Motivo da perda</span>
          <input className="input" value={f.lost_reason} onChange={(e) => setF({ ...f, lost_reason: e.target.value })} /></label>
      )}
      {row.stage_changed_at && <p className="muted small">Nesta etapa desde {new Date(row.stage_changed_at).toLocaleDateString("pt-BR")}.</p>}
      <Alert>{msg}</Alert>
      <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn" onClick={save}>Salvar</button></div>
    </Modal>
  );
}

/** Liga a assinatura negociada ao Asaas: cria o cliente e a cobrança mensal recorrente. */
function ChargeForm({ row, onClose }: { row: TenantRow; onClose: (msg?: string) => void }) {
  const [f, setF] = useState({ billing_name: row.name, cpf_cnpj: "", email: "", billing_type: "UNDEFINED" });
  const [msg, setMsg] = useState("");
  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      const r = await api<{ monthly_value: number; first_due_date: string; provider: string }>(
        `/admin/tenants/${row.tenant_id}/billing/link`, { method: "POST", body: JSON.stringify(f) });
      onClose(`Cobrança mensal de ${brl(r.monthly_value)} criada${r.provider === "simulated" ? " (modo de teste)" : " no Asaas"}. Primeira fatura em ${fmtDate(r.first_due_date)}.`);
    } catch (err) { setMsg(errMsg(err)); }
  }
  return (
    <Modal title={`Cobrar · ${row.name}`} onClose={() => onClose()}>
      <form onSubmit={save}>
        <p className="muted small" style={{ marginBottom: 12 }}>Usa o plano, as vidas e o preço da assinatura. A fatura e a nota fiscal vão para o e-mail abaixo.</p>
        <label className="field"><span className="lbl">Razão social</span>
          <input className="input" required value={f.billing_name} onChange={(e) => setF({ ...f, billing_name: e.target.value })} /></label>
        <div className="two">
          <label className="field"><span className="lbl">CNPJ</span>
            <input className="input" required value={f.cpf_cnpj} onChange={(e) => setF({ ...f, cpf_cnpj: e.target.value })} /></label>
          <label className="field"><span className="lbl">E-mail do financeiro</span>
            <input className="input" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
        </div>
        <label className="field"><span className="lbl">Forma de pagamento</span>
          <select className="input" value={f.billing_type} onChange={(e) => setF({ ...f, billing_type: e.target.value })}>
            <option value="UNDEFINED">Cliente escolhe (boleto, Pix ou cartão)</option><option value="BOLETO">Boleto</option>
            <option value="PIX">Pix</option><option value="CREDIT_CARD">Cartão de crédito</option>
          </select></label>
        <Alert>{msg}</Alert>
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn">Criar cobrança</button></div>
      </form>
    </Modal>
  );
}

function SubscriptionForm({ row, plans, onClose }: { row: TenantRow; plans: Plan[]; onClose: () => void }) {
  const [f, setF] = useState({ plan_id: row.plan ?? "starter", status: row.subscription_status ?? "trial",
    seats: row.seats ?? row.employees, price_per_employee: "" as number | "", notes: "",
    ends_at: row.ends_at as string | null });
  const [msg, setMsg] = useState("");
  async function save() {
    try {
      await api(`/admin/tenants/${row.tenant_id}/subscription`, { method: "PUT", body: JSON.stringify({
        ...f, price_per_employee: f.price_per_employee === "" ? null : f.price_per_employee, notes: f.notes || null,
        ends_at: f.ends_at }) });
      onClose();
    } catch (e) { setMsg(errMsg(e)); }
  }
  return (
    <Modal title={`Assinatura · ${row.name}`} onClose={onClose}>
      <label className="field"><span className="lbl">Plano</span>
        <select className="input" value={f.plan_id} onChange={(e) => setF({ ...f, plan_id: e.target.value })}>
          {plans.map((p) => <option key={p.id} value={p.id}>{planLabel(p)}</option>)}
        </select></label>
      <div className="row" style={{ marginBottom: 12 }}>
        <span className="small" style={{ flex: 1 }}>Validade: {f.ends_at ? new Date(f.ends_at).toLocaleString("pt-BR") : "sem prazo"}</span>
        <button type="button" className="btn ghost sm" onClick={() => setF({ ...f, ends_at: new Date(Math.max(Date.now(), f.ends_at ? new Date(f.ends_at).getTime() : 0) + 48 * 36e5).toISOString() })}>+48 h</button>
        <button type="button" className="btn ghost sm" onClick={() => setF({ ...f, ends_at: new Date(Math.max(Date.now(), f.ends_at ? new Date(f.ends_at).getTime() : 0) + 30 * 864e5).toISOString() })}>+30 dias</button>
        <button type="button" className="btn ghost sm" onClick={() => setF({ ...f, ends_at: null })}>Sem prazo</button>
      </div>
      <div className="two">
        <label className="field"><span className="lbl">Status</span>
          <select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            {Object.entries(SUB).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select></label>
        <label className="field"><span className="lbl">Vidas contratadas</span>
          <input className="input" type="number" min={0} value={f.seats} onChange={(e) => setF({ ...f, seats: +e.target.value })} /></label>
      </div>
      <label className="field"><span className="lbl">Preço negociado por colaborador (opcional)</span>
        <input className="input" type="number" min={0} step="0.1" value={f.price_per_employee}
          onChange={(e) => setF({ ...f, price_per_employee: e.target.value === "" ? "" : +e.target.value })} /></label>
      <label className="field"><span className="lbl">Observação</span>
        <input className="input" value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
      <Alert>{msg}</Alert>
      <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn" onClick={save}>Salvar</button></div>
    </Modal>
  );
}

function NewTenant({ plans, onClose, initialKind = "trial" }: { plans: Plan[]; onClose: (msg?: string) => void; initialKind?: PlanKind }) {
  const [f, setF] = useState({ name: "", cnpj: "", city: "", state: "", admin_cpf: "", admin_name: "", admin_phone: "",
    plan_id: plans.find((p) => p.kind === initialKind && p.active)?.id ?? plans[0]?.id ?? "starter", seats: 0 });
  const [msg, setMsg] = useState("");
  const [code, setCode] = useState<string | null>(null);
  async function save(e: React.FormEvent) {
    e.preventDefault(); setMsg("");
    try {
      const r = await api<{ admin: string; code?: string }>("/admin/tenants", { method: "POST",
        body: JSON.stringify({ ...f, state: f.state || null, city: f.city || null, admin_phone: f.admin_phone || null }) });
      if (r.code) setCode(r.code); else onClose("Empresa criada. O administrador já tinha conta e foi vinculado.");
    } catch (err) { setMsg(errMsg(err)); }
  }
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setF({ ...f, [k]: e.target.type === "number" ? +e.target.value : e.target.value });
  if (code) return (
    <Modal title="Empresa criada" onClose={() => onClose("Empresa criada.")}>
      <p>Envie ao administrador o código de primeiro acesso. Ele entra em <b>app › Primeiro acesso</b> com o CPF.</p>
      <div className="code">{code}</div>
      <p className="muted small">Válido por 72 horas. Na etapa 2, vai automaticamente por WhatsApp.</p>
    </Modal>
  );
  return (
    <Modal title={initialKind === "trial" ? "Nova demonstração" : "Nova empresa"} onClose={() => onClose()} wide>
      <form onSubmit={save}>
        <div className="two">
          <label className="field"><span className="lbl">Nome da empresa</span><input className="input" required value={f.name} onChange={set("name")} /></label>
          <label className="field"><span className="lbl">CNPJ</span><input className="input" required value={f.cnpj} onChange={set("cnpj")} inputMode="numeric" /></label>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">Cidade</span><input className="input" value={f.city} onChange={set("city")} /></label>
          <label className="field"><span className="lbl">UF</span><input className="input" maxLength={2} value={f.state} onChange={set("state")} /></label>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">CPF do administrador</span><input className="input" required value={f.admin_cpf} onChange={set("admin_cpf")} inputMode="numeric" /></label>
          <label className="field"><span className="lbl">Nome do administrador</span><input className="input" required value={f.admin_name} onChange={set("admin_name")} /></label>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">Plano</span>
            <select className="input" value={f.plan_id} onChange={set("plan_id")}>{plans.filter((p) => p.active).map((p) => <option key={p.id} value={p.id}>{planLabel(p)}</option>)}</select></label>
          <label className="field"><span className="lbl">Vidas</span><input className="input" type="number" min={0} value={f.seats} onChange={set("seats")} /></label>
        </div>
        <p className="muted small">Demonstrações e POCs vencem sozinhas no prazo do plano e respeitam o limite de pessoas.</p>
        <Alert>{msg}</Alert>
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn">Criar empresa</button></div>
      </form>
    </Modal>
  );
}

function AdminSignups() {
  const [status, setStatus] = useState("pending");
  const s = useApi<{ id: string; kind: string; full_name: string; email: string | null; phone: string | null;
    company: string | null; city: string | null; status: string; created_at: string }[]>(`/admin/signups?status_=${status}`);
  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        <select className="input" style={{ width: 200 }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="pending">Aguardando primeiro acesso</option><option value="activated">Ativados</option><option value="cancelled">Cancelados</option>
        </select>
      </div>
      <div className="card scroll">
        {!s.data ? <p className="muted">{s.error || "Carregando…"}</p> : !s.data.length ? <p className="muted">Nenhum cadastro.</p> : (
          <table className="tbl">
            <thead><tr><th>Quando</th><th>Tipo</th><th>Nome</th><th>Empresa / região</th><th>Contato</th></tr></thead>
            <tbody>{s.data.map((r) => (
              <tr key={r.id}>
                <td>{fmtDate(r.created_at)}</td>
                <td><span className="tag">{r.kind === "company" ? "Empresa" : "Profissional"}</span></td>
                <td>{r.full_name}</td>
                <td>{r.company ?? r.city ?? "—"}</td>
                <td className="small">{[r.phone, r.email].filter(Boolean).join(" · ")}</td>
              </tr>))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}

function AdminPros() {
  const p = useApi<{ user_id: string; full_name: string; phone: string | null; city: string | null; state: string | null;
    status: string; areas: string | null; avg_rating: number | null; jobs_done: number }[]>("/admin/professionals");
  async function set(id: string, status: string) {
    await api(`/admin/professionals/${id}/status`, { method: "POST", body: JSON.stringify({ status }) });
    p.reload();
  }
  return (
    <div className="card scroll">
      {!p.data ? <p className="muted">{p.error || "Carregando…"}</p> : (
        <table className="tbl">
          <thead><tr><th>Profissional</th><th>Áreas</th><th>Região</th><th>Reputação</th><th>Status</th><th /></tr></thead>
          <tbody>{p.data.map((r) => (
            <tr key={r.user_id}>
              <td><b>{r.full_name}</b><br /><span className="muted small">{r.phone ?? ""}</span></td>
              <td className="small">{r.areas ?? "—"}</td>
              <td>{[r.city, r.state].filter(Boolean).join(" · ") || "—"}</td>
              <td>{r.avg_rating ? `★ ${r.avg_rating}` : "—"} · {r.jobs_done}</td>
              <td><span className={`tag ${r.status === "active" ? "ok" : r.status === "blocked" ? "bad" : "warn"}`}>{r.status}</span></td>
              <td>{r.status !== "blocked"
                ? <button className="btn ghost sm" onClick={() => set(r.user_id, "blocked")}>Bloquear</button>
                : <button className="btn ghost sm" onClick={() => set(r.user_id, "active")}>Desbloquear</button>}</td>
            </tr>))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function planLabel(p: Plan) {
  const lim = p.max_employees ? `até ${p.max_employees} pessoas` : "sem limite";
  const dur = duration(p.duration_hours);
  const price = p.contact_sales ? "sob consulta" : p.price_per_employee ? `${brl(p.price_per_employee)}/pessoa` : "grátis";
  return `${p.name} · ${[dur, lim, price].filter(Boolean).join(" · ")}`;
}

const EMPTY_PLAN: Plan = { id: "", name: "", kind: "trial", description: "", price_per_employee: 0, min_monthly: 0,
  max_employees: 10, duration_hours: 48, contact_sales: false, public: true, active: true, sort: 100,
  features: { escala: true, planejamento: true, marketplace: true } };

function AdminPlans() {
  const p = useApi<Plan[]>("/admin/plans");
  const [edit, setEdit] = useState<{ plan: Plan; isNew: boolean } | null>(null);
  if (!p.data) return <p className="muted">{p.error || "Carregando…"}</p>;
  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        <p className="muted small" style={{ flex: 1 }}>Demonstrações e POCs têm prazo e limite de pessoas, garantidos no banco. Planos “sob consulta” levam o cliente a falar com a Tavat.</p>
        <button className="btn ghost" onClick={() => setEdit({ plan: { ...EMPTY_PLAN, max_employees: 10, id: "demo-10", name: "Demonstração 10 pessoas" }, isNew: true })}>Nova demonstração</button>
        <button className="btn" onClick={() => setEdit({ plan: { ...EMPTY_PLAN, kind: "paid", duration_hours: null, max_employees: 100, price_per_employee: 5 }, isNew: true })}>Novo plano</button>
      </div>
      <div className="plans">
        {p.data.map((x) => (
          <div key={x.id} className="plan-card" style={x.active ? undefined : { opacity: 0.55 }}>
            <div className="row"><span className={`tag ${KIND[x.kind][1]}`}>{KIND[x.kind][0]}</span>{!x.public && <span className="tag">interno</span>}{!x.active && <span className="tag">inativo</span>}</div>
            <h3>{x.name}</h3>
            <div className="price">{x.contact_sales ? "Fale com a gente" : x.price_per_employee ? `${brl(x.price_per_employee)}` : "Grátis"}
              {!x.contact_sales && !!x.price_per_employee && <small className="muted" style={{ fontSize: 13 }}> /pessoa/mês</small>}</div>
            {x.min_monthly > 0 && <span className="muted small">mínimo {brl(x.min_monthly)}/mês</span>}
            <span className="small"><b>{x.max_employees ? `Até ${x.max_employees} pessoas` : "Sem limite de pessoas"}</b>{x.duration_hours ? ` · ${duration(x.duration_hours)}` : ""}</span>
            {x.description && <p className="small muted">{x.description}</p>}
            <ul>{FEATURES.map(([k, l]) => <li key={k} className={x.features[k] ? "" : "muted"}>{x.features[k] ? "✓" : "–"} {l}</li>)}</ul>
            <div className="row" style={{ marginTop: 6 }}>
              <span className="muted small" style={{ flex: 1 }}>{x.tenants ?? 0} empresa(s)</span>
              <button className="btn ghost sm" onClick={() => setEdit({ plan: x, isNew: false })}>Editar</button>
            </div>
          </div>
        ))}
      </div>
      {edit && <PlanForm initial={edit.plan} isNew={edit.isNew} onClose={() => { setEdit(null); p.reload(); }} />}
    </>
  );
}

function PlanForm({ initial, isNew, onClose }: { initial: Plan; isNew: boolean; onClose: () => void }) {
  const [f, setF] = useState<Plan>(initial);
  const [msg, setMsg] = useState("");
  const timed = f.kind === "trial" || f.kind === "poc";
  async function save(e: React.FormEvent) {
    e.preventDefault(); setMsg("");
    const body = { ...f, duration_hours: timed ? f.duration_hours : null,
      price_per_employee: f.contact_sales ? null : f.price_per_employee, description: f.description || null };
    delete (body as Partial<Plan>).tenants;
    try {
      await api(isNew ? "/admin/plans" : `/admin/plans/${f.id}`, { method: isNew ? "POST" : "PUT", body: JSON.stringify(body) });
      onClose();
    } catch (err) { setMsg(errMsg(err)); }
  }
  const num = (v: string) => (v === "" ? null : +v);
  return (
    <Modal title={isNew ? "Novo plano" : `Editar ${initial.name}`} onClose={onClose} wide>
      <form onSubmit={save}>
        <div className="two">
          <label className="field"><span className="lbl">Nome</span><input className="input" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="field"><span className="lbl">Código</span><input className="input" required pattern="[a-z0-9-]{2,40}" disabled={!isNew} value={f.id}
            onChange={(e) => setF({ ...f, id: e.target.value.toLowerCase() })} placeholder="ex.: demo-20" /></label>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">Tipo</span>
            <select className="input" value={f.kind} onChange={(e) => { const kind = e.target.value as PlanKind; setF({ ...f, kind, contact_sales: kind === "enterprise" ? true : f.contact_sales, duration_hours: kind === "trial" ? 48 : kind === "poc" ? 720 : null }); }}>
              {Object.entries(KIND).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
            </select></label>
          <label className="field"><span className="lbl">Limite de pessoas (vazio = sem limite)</span>
            <input className="input" type="number" min={1} value={f.max_employees ?? ""} onChange={(e) => setF({ ...f, max_employees: num(e.target.value) })} /></label>
        </div>
        {timed && (
          <div className="field"><span className="lbl">Validade</span>
            <div className="row">
              {[24, 48, 72, 168, 720].map((h) => <button type="button" key={h} className={`chip ${f.duration_hours === h ? "on" : ""}`} onClick={() => setF({ ...f, duration_hours: h })}>{duration(h)}</button>)}
              <input className="input" style={{ width: 110 }} type="number" min={1} value={f.duration_hours ?? ""} onChange={(e) => setF({ ...f, duration_hours: num(e.target.value) })} aria-label="Horas" /> <span className="small muted">horas</span>
            </div>
          </div>
        )}
        <div className="two">
          <label className="field"><span className="lbl">Preço por pessoa/mês (R$)</span>
            <input className="input" type="number" min={0} step="0.1" disabled={f.contact_sales} value={f.price_per_employee ?? ""} onChange={(e) => setF({ ...f, price_per_employee: num(e.target.value) })} /></label>
          <label className="field"><span className="lbl">Mínimo mensal (R$)</span>
            <input className="input" type="number" min={0} disabled={f.contact_sales} value={f.min_monthly} onChange={(e) => setF({ ...f, min_monthly: +e.target.value })} /></label>
        </div>
        <label className="field"><span className="lbl">Descrição (aparece para o cliente)</span>
          <input className="input" value={f.description ?? ""} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
        <span className="lbl">Recursos</span>
        <div className="chips" style={{ margin: "6px 0 10px" }}>
          {FEATURES.map(([k, l]) => <button type="button" key={k} className={`chip ${f.features[k] ? "on" : ""}`} onClick={() => setF({ ...f, features: { ...f.features, [k]: !f.features[k] } })}>{l}</button>)}
        </div>
        <label className="ck"><input type="checkbox" checked={f.contact_sales} onChange={(e) => setF({ ...f, contact_sales: e.target.checked })} /> Preço sob consulta (“fale com a gente”)</label>
        <label className="ck"><input type="checkbox" checked={f.public} onChange={(e) => setF({ ...f, public: e.target.checked })} /> Visível para clientes (página de preços e cadastro)</label>
        <label className="ck"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> Ativo (pode ser usado em novas assinaturas)</label>
        <Alert>{msg}</Alert>
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 8 }}><button className="btn">Salvar plano</button></div>
      </form>
    </Modal>
  );
}

// ---------------------------------------------------------------- pedidos da documentação
type ProductRequest = { id: string; created_at: string; tenant_name: string | null; requester_kind: string; source: string;
  title: string; description: string; question: string | null; page: string | null; status: string;
  clickup_status: string; clickup_url: string | null; clickup_error: string | null };
const REQ_ST: Record<string, [string, string]> = { new: ["Novo", "acc"], planned: ["Planejado", "warn"], done: ["Feito", "ok"], declined: ["Recusado", ""] };
const REQ_KIND: Record<string, string> = { tenant_admin: "Administrador", hr: "RH", manager: "Gerente", employee: "Colaborador",
  profissional: "Profissional", equipe_tavat: "Equipe Tavat", usuario: "Usuário" };

/** Pedidos registrados pela IA da documentação ("ainda não é possível") e avaliação das páginas. */
function AdminRequests({ role }: { role: string }) {
  const [status, setStatus] = useState("new");
  const r = useApi<ProductRequest[]>(`/admin/requests${status ? `?status=${status}` : ""}`);
  const fb = useApi<{ page: string; helpful: number; not_helpful: number; last_at: string; last_comment: string | null }[]>("/admin/docs-feedback");
  const [msg, setMsg] = useState("");
  const canEdit = role === "owner" || role === "support";
  async function setReq(id: string, st: string) {
    setMsg("");
    try { await api(`/admin/requests/${id}`, { method: "PATCH", body: JSON.stringify({ status: st }) }); r.reload(); }
    catch (e) { setMsg(errMsg(e)); }
  }
  async function retry(id: string) {
    setMsg("");
    try { await api(`/admin/requests/${id}/clickup`, { method: "POST" }); setMsg("Nova tentativa enviada para o ClickUp."); r.reload(); }
    catch (e) { setMsg(errMsg(e)); }
  }
  return (
    <>
      <PageHead eyebrow="SISTEMA" title="Pedidos e documentação"
        desc="O que as pessoas pediram à IA da documentação e ainda não existe, e como cada página está sendo avaliada. Sem nomes nem CPFs.">
        <a className="btn ghost sm" href="/docs" target="_blank" rel="noreferrer"><Icon name="book" size={16} />Abrir a documentação</a>
      </PageHead>
      <Alert kind="info">{msg}</Alert>
      <Panel title={r.data ? plural(r.data.length, "pedido", "pedidos") : "Pedidos"} flush action={
        <div className="seg sm" role="group" aria-label="Filtrar pedidos">
          {([["new", "Novos"], ["planned", "Planejados"], ["done", "Feitos"], ["", "Todos"]] as const).map(([k, l]) => (
            <button key={l} className={status === k ? "on" : ""} aria-pressed={status === k} onClick={() => setStatus(k)}>{l}</button>))}
        </div>}>
        <div className="scroll">
          <table className="tbl">
            <thead><tr><th>Pedido</th><th>Quem pediu</th><th>Página</th><th>ClickUp</th><th>Status</th></tr></thead>
            <tbody>
              {(r.data ?? []).map((x) => (
                <tr key={x.id}>
                  <td style={{ maxWidth: 420 }}>
                    <b>{x.title}</b>
                    <div className="small">{x.description}</div>
                    {x.question && <div className="muted small">Pergunta: “{x.question}”</div>}
                    <div className="muted small">{fmtDate(x.created_at, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</div>
                  </td>
                  <td>{REQ_KIND[x.requester_kind] ?? x.requester_kind}<div className="muted small">{x.tenant_name ?? "sem empresa"}</div></td>
                  <td>{x.page ? <a href={x.page} target="_blank" rel="noreferrer" className="small">{x.page.replace(/^\/docs\//, "")}</a> : "—"}</td>
                  <td>
                    {x.clickup_status === "created" && x.clickup_url && <a href={x.clickup_url} target="_blank" rel="noreferrer" className="tag ok">Tarefa criada</a>}
                    {x.clickup_status === "pending" && <span className="tag warn" title={x.clickup_error ?? ""}>Enviando</span>}
                    {x.clickup_status === "disabled" && <span className="tag" title="Configure CLICKUP_API_TOKEN e CLICKUP_LIST_ID na API">Desligado</span>}
                    {x.clickup_status === "failed" && <>
                      <span className="tag bad" title={x.clickup_error ?? ""}>Falhou</span>
                      {canEdit && <button className="btn ghost sm" style={{ marginLeft: 6 }} onClick={() => retry(x.id)}>Tentar de novo</button>}
                    </>}
                  </td>
                  <td>
                    {canEdit
                      ? <select className="input" style={{ height: 34, width: 130 }} value={x.status} onChange={(e) => setReq(x.id, e.target.value)} aria-label="Status do pedido">
                        {Object.entries(REQ_ST).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
                      </select>
                      : <span className={`tag ${REQ_ST[x.status]?.[1] ?? ""}`}>{REQ_ST[x.status]?.[0] ?? x.status}</span>}
                  </td>
                </tr>))}
              {r.data && !r.data.length && <tr><td colSpan={5} className="muted">Nenhum pedido.</td></tr>}
              {!r.data && <tr><td colSpan={5} className="muted">{r.error || "Carregando…"}</td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel title="Avaliação das páginas" sub="“Esta página ajudou?”, últimos 180 dias. As piores primeiro." flush>
        <div className="scroll">
          <table className="tbl">
            <thead><tr><th>Página</th><th className="r">Ajudou</th><th className="r">Não muito</th><th>Último comentário</th></tr></thead>
            <tbody>
              {(fb.data ?? []).map((f) => (
                <tr key={f.page}>
                  <td><a href={f.page} target="_blank" rel="noreferrer">{f.page.replace(/^\/docs\/?/, "") || "início"}</a></td>
                  <td className="r">{f.helpful}</td>
                  <td className="r"><b>{f.not_helpful}</b></td>
                  <td className="small muted">{f.last_comment ?? "—"}</td>
                </tr>))}
              {fb.data && !fb.data.length && <tr><td colSpan={4} className="muted">Nenhuma avaliação ainda.</td></tr>}
              {!fb.data && <tr><td colSpan={4} className="muted">{fb.error || "Carregando…"}</td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}

// ---------------------------------------------------------------- uso da IA (fase 6 do plano da IA)
type AiUsage = { tenant_id: string | null; tenant_name: string | null; use: string; questions: number; errors: number;
  refusals: number; input_tokens: number; output_tokens: number; cache_read_tokens: number; cache_write_tokens: number;
  cache_hit_pct: number | null; avg_duration_ms: number | null; last_at: string; cost_usd: number; own_key: boolean };
const AI_USE: Record<string, string> = { assistant: "Assistente da empresa", admin_assistant: "Backoffice", docs: "Documentação",
  onboarding: "Cadastro do site" };

/** Uso da IA por empresa e assistente: perguntas, falhas, cache e custo estimado. Só números, sem o texto das conversas. */
function AdminAiUsage({ canEditKey }: { canEditKey: boolean }) {
  const [days, setDays] = useState(30);
  const r = useApi<AiUsage[]>(`/admin/ai-usage?days=${days}`);
  const rows = r.data ?? [];
  const sum = (k: keyof AiUsage) => rows.reduce((a, x) => a + (Number(x[k]) || 0), 0);
  // Custo da Tavat: sem as perguntas feitas com a chave da própria empresa (o custo é dela).
  const tavatCost = rows.reduce((a, x) => a + (x.own_key ? 0 : x.cost_usd), 0);
  const prompt = sum("input_tokens") + sum("cache_read_tokens") + sum("cache_write_tokens");
  const usd = (v: number) => v.toLocaleString("pt-BR", { style: "currency", currency: "USD", maximumFractionDigits: 2 });
  const tok = (v: number) => v >= 1e6 ? `${(v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mi`
    : v >= 1e3 ? `${(v / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 0 })} mil` : String(v);
  return (
    <>
      <PageHead eyebrow="SISTEMA" title="Uso da IA"
        desc="Perguntas, falhas, aproveitamento do cache e custo estimado, por empresa e assistente. Só números: o texto das conversas não aparece aqui." />
      <div className="kpis" style={{ marginBottom: 16 }}>
        <div className="kpi"><span className="kl">Perguntas</span><b className="kv">{sum("questions").toLocaleString("pt-BR")}</b></div>
        <div className="kpi"><span className="kl">Custo estimado (Tavat)</span><b className="kv">{usd(tavatCost)}</b></div>
        <div className="kpi"><span className="kl">Cache aproveitado</span><b className="kv">{prompt ? `${Math.round((100 * sum("cache_read_tokens")) / prompt)}%` : "—"}</b></div>
        <div className="kpi"><span className="kl">Falhas</span><b className="kv">{sum("errors").toLocaleString("pt-BR")}</b></div>
      </div>
      <Panel title="Por empresa e assistente" flush action={
        <div className="seg sm" role="group" aria-label="Período">
          {[7, 30, 90].map((d) => (
            <button key={d} className={days === d ? "on" : ""} aria-pressed={days === d} onClick={() => setDays(d)}>{d} dias</button>))}
        </div>}>
        <div className="scroll">
          <table className="tbl">
            <thead><tr><th>Empresa</th><th>Assistente</th><th>Perguntas</th><th>Falhas</th><th>Tokens (entrada / saída)</th>
              <th>Cache</th><th>Tempo médio</th><th>Custo</th></tr></thead>
            <tbody>
              {rows.map((x) => (
                <tr key={`${x.tenant_id}-${x.use}-${x.own_key}`}>
                  <td>{x.tenant_name ?? <span className="muted">sem empresa</span>}</td>
                  <td>{AI_USE[x.use] ?? x.use}{x.own_key && <> <span className="tag acc" title="Pago pela empresa, fora do limite do plano">chave da empresa</span></>}</td>
                  <td>{x.questions}</td>
                  <td>{x.errors + x.refusals > 0 ? <span className="tag warn" title={`${x.refusals} recusas`}>{x.errors + x.refusals}</span> : "0"}</td>
                  <td className="small">{tok(x.input_tokens + x.cache_read_tokens + x.cache_write_tokens)} / {tok(x.output_tokens)}</td>
                  <td>{x.cache_hit_pct == null ? "—" : `${x.cache_hit_pct}%`}</td>
                  <td>{x.avg_duration_ms == null ? "—" : `${(x.avg_duration_ms / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`}</td>
                  <td>{usd(x.cost_usd)}</td>
                </tr>))}
              {r.data && !rows.length && <tr><td colSpan={8} className="muted">Nenhuma pergunta no período.</td></tr>}
              {!r.data && <tr><td colSpan={8} className="muted">{r.error || "Carregando…"}</td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
      <p className="muted small" style={{ marginTop: 8 }}>
        Custo pelo preço de referência configurado na API (AI_PRICE_*), em dólares. Confira a fatura da Anthropic para o valor real.
        Linhas com “chave da empresa” saem da conta da própria empresa e não entram no custo da Tavat.
      </p>
      <div style={{ marginTop: 16 }}>
        <AiKeyPanel path="/admin/ai/key" scope="plataforma" canEdit={canEditKey} />
      </div>
    </>
  );
}
