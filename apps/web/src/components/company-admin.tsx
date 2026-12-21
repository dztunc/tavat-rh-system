"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Alert, brl, errMsg, fmtDate, Modal, useApi } from "./ui";

/* Administração da empresa: usuários e papéis, assinatura e faturas, edição e desligamento de colaboradores. */

type Org = {
  branches: { id: string; name: string }[];
  teams: { id: string; department_id: string; name: string }[];
};
type Member = { membership_id: string; user_id: string; full_name: string; cpf_masked: string | null; email: string | null;
  phone: string | null; role: string; role_label: string; active: boolean; created_at: string; last_sign_in_at: string | null;
  team_ids: string[] | null; branch_ids: string[] | null };
type Members = { my_role: string; can_manage: boolean; roles: Record<string, string>; items: Member[] };

const ROLE_HELP: Record<string, string> = {
  tenant_admin: "Tudo, inclusive usuários e assinatura.",
  hr: "Colaboradores, escalas e vagas de todas as equipes.",
  manager: "Escalas e vagas só das equipes ou unidades escolhidas.",
  it: "Usuários e estrutura. Não vê escalas nem salários.",
  finance: "Assinatura, faturas e notas fiscais.",
  buyer: "Abre e aprova vagas no marketplace.",
  viewer: "Só consulta escalas.",
};
const INVITABLE = ["tenant_admin", "hr", "manager", "it", "finance", "buyer", "viewer"];

export function MembersPanel({ tenantId }: { tenantId: string }) {
  const m = useApi<Members>(`/tenants/${tenantId}/members`);
  const org = useApi<Org>(`/tenants/${tenantId}/org`);
  const [edit, setEdit] = useState<Member | "new" | null>(null);
  const [code, setCode] = useState<{ name: string; code: string; sent_to?: string | null } | null>(null);
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  const [showInactive, setShowInactive] = useState(false);

  async function reset(x: Member) {
    setMsg(null);
    try {
      const r = await api<{ code: string; sent_to: string | null }>(
        `/tenants/${tenantId}/members/${x.membership_id}/reset-password`, { method: "POST" });
      setCode({ name: x.full_name, ...r });
    } catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }
  async function toggle(x: Member) {
    setMsg(null);
    if (x.active && !window.confirm(`Tirar o acesso de ${x.full_name} a esta empresa?`)) return;
    try {
      await api(`/tenants/${tenantId}/members/${x.membership_id}`, { method: "PATCH", body: JSON.stringify({ active: !x.active }) });
      m.reload();
    } catch (e) { setMsg({ kind: "err", text: errMsg(e) }); }
  }

  if (!m.data) return <div className="card muted">{m.error || "Carregando…"}</div>;
  const rows = m.data.items.filter((x) => x.role !== "employee" && (showInactive || x.active));
  const scopeLabel = (x: Member) => {
    if (x.role !== "manager") return "Toda a empresa";
    const names = [...(x.branch_ids ?? []).map((id) => org.data?.branches.find((b) => b.id === id)?.name),
      ...(x.team_ids ?? []).map((id) => org.data?.teams.find((t) => t.id === id)?.name)].filter(Boolean);
    return names.length ? names.join(", ") : "Nenhuma equipe";
  };
  return (
    <div className="card">
      <div className="row" style={{ marginBottom: 12 }}>
        <div style={{ flex: 1 }}>
          <h2>Usuários e permissões</h2>
          <p className="muted small">Quem acessa a empresa na Tavat além dos colaboradores. Colaboradores entram pelo código da lista de colaboradores.</p>
        </div>
        <label className="check small"><input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> Mostrar inativos</label>
        {m.data.can_manage && <button className="btn" onClick={() => setEdit("new")}>Convidar usuário</button>}
      </div>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <div className="scroll">
        <table className="tbl">
          <thead><tr><th>Nome</th><th>Papel</th><th>Alcance</th><th>Último acesso</th><th>Status</th>{m.data.can_manage && <th />}</tr></thead>
          <tbody>
            {rows.map((x) => (
              <tr key={x.membership_id}>
                <td><b>{x.full_name}</b><br /><span className="muted small">{[x.cpf_masked, x.email].filter(Boolean).join(" · ")}</span></td>
                <td>{x.role_label}</td>
                <td className="small">{scopeLabel(x)}</td>
                <td className="small">{x.last_sign_in_at ? new Date(x.last_sign_in_at).toLocaleDateString("pt-BR") : <span className="muted">nunca</span>}</td>
                <td><span className={`tag ${x.active ? "ok" : ""}`}>{x.active ? "Ativo" : "Inativo"}</span></td>
                {m.data!.can_manage && (
                  <td className="row" style={{ flexWrap: "nowrap", justifyContent: "flex-end" }}>
                    {x.active && <button className="btn ghost sm" onClick={() => setEdit(x)}>Editar</button>}
                    {x.active && <button className="btn ghost sm" onClick={() => reset(x)}>Redefinir senha</button>}
                    <button className="btn ghost sm" onClick={() => toggle(x)}>{x.active ? "Desativar" : "Reativar"}</button>
                  </td>
                )}
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={6} className="muted">Ninguém além dos colaboradores.</td></tr>}
          </tbody>
        </table>
      </div>
      <details className="small" style={{ marginTop: 12 }}>
        <summary>O que cada papel pode fazer</summary>
        <ul>{INVITABLE.map((r) => <li key={r}><b>{m.data!.roles[r]}</b>: {ROLE_HELP[r]}</li>)}</ul>
      </details>
      {edit && (
        <MemberForm tenantId={tenantId} member={edit === "new" ? null : edit} roles={m.data.roles} org={org.data}
          canGrantAdmin={m.data.my_role === "tenant_admin"}
          onClose={(r) => {
            setEdit(null);
            m.reload();
            if (r?.code) setCode({ ...r, code: r.code });
            else if (r) setMsg({ kind: "ok", text: `${r.name} já tinha conta na Tavat: o acesso aparece no próximo login.` });
          }} />
      )}
      {code && (
        <Modal title="Código de acesso" onClose={() => setCode(null)}>
          <p className="muted">
            {code.sent_to ? <>Enviamos para {code.sent_to}. </> : <>Não há celular nem e-mail cadastrado: entregue o código a {code.name}. </>}
            Vale uma vez só.
          </p>
          <div className="code">{code.code}</div>
          <p className="muted small">No app: <b>Primeiro acesso</b> → CPF + código → criar senha.</p>
        </Modal>
      )}
    </div>
  );
}

function MemberForm({ tenantId, member, roles, org, canGrantAdmin, onClose }: {
  tenantId: string; member: Member | null; roles: Record<string, string>; org: Org | null; canGrantAdmin: boolean;
  onClose: (r?: { name: string; code?: string; sent_to?: string | null }) => void;
}) {
  const [f, setF] = useState({ cpf: "", full_name: member?.full_name ?? "", phone: "", email: "",
    role: member?.role ?? "manager", team_ids: member?.team_ids ?? [], branch_ids: member?.branch_ids ?? [] });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const toggle = (k: "team_ids" | "branch_ids", id: string) =>
    setF({ ...f, [k]: f[k].includes(id) ? f[k].filter((x) => x !== id) : [...f[k], id] });

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const scopes = f.role === "manager" ? { team_ids: f.team_ids, branch_ids: f.branch_ids } : { team_ids: [], branch_ids: [] };
    try {
      if (member) {
        await api(`/tenants/${tenantId}/members/${member.membership_id}`, { method: "PATCH",
          body: JSON.stringify({ role: f.role, ...scopes }) });
        onClose();
      } else {
        const r = await api<{ account: string; code?: string; sent_to?: string | null }>(`/tenants/${tenantId}/members`, {
          method: "POST", body: JSON.stringify({ cpf: f.cpf.replace(/\D/g, ""), full_name: f.full_name, role: f.role,
            phone: f.phone || null, email: f.email || null, ...scopes }) });
        onClose({ name: f.full_name, code: r.code, sent_to: r.sent_to });
      }
    } catch (err) { setError(errMsg(err)); }
    finally { setBusy(false); }
  }
  return (
    <Modal title={member ? `Editar ${member.full_name}` : "Convidar usuário"} onClose={() => onClose()} wide>
      <form onSubmit={save}>
        {!member && (
          <>
            <div className="two">
              <label className="field"><span className="lbl">CPF</span>
                <input className="input" inputMode="numeric" required value={f.cpf} onChange={(e) => setF({ ...f, cpf: e.target.value })} /></label>
              <label className="field"><span className="lbl">Nome completo</span>
                <input className="input" required minLength={3} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></label>
            </div>
            <div className="two">
              <label className="field"><span className="lbl">Celular (WhatsApp)</span>
                <input className="input" inputMode="tel" placeholder="(62) 99999-0000" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></label>
              <label className="field"><span className="lbl">E-mail</span>
                <input className="input" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
            </div>
            <p className="muted small" style={{ marginTop: -4, marginBottom: 12 }}>Se a pessoa ainda não tem conta, o código de primeiro acesso vai por WhatsApp ou e-mail.</p>
          </>
        )}
        <label className="field"><span className="lbl">Papel</span>
          <select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>
            {INVITABLE.filter((r) => canGrantAdmin || r !== "tenant_admin" || member?.role === "tenant_admin").map((r) => (
              <option key={r} value={r}>{roles[r]}</option>))}
          </select>
          <span className="muted small">{ROLE_HELP[f.role]}</span></label>
        {f.role === "manager" && org && (
          <div className="scope">
            <span className="lbl">Equipes ou unidades que gerencia</span>
            <div className="two">
              <fieldset><legend className="small muted">Unidades inteiras</legend>
                {org.branches.map((b) => (
                  <label key={b.id} className="check small"><input type="checkbox" checked={f.branch_ids.includes(b.id)} onChange={() => toggle("branch_ids", b.id)} /> {b.name}</label>))}
              </fieldset>
              <fieldset><legend className="small muted">Equipes</legend>
                {org.teams.map((t) => (
                  <label key={t.id} className="check small"><input type="checkbox" checked={f.team_ids.includes(t.id)} onChange={() => toggle("team_ids", t.id)} /> {t.name}</label>))}
              </fieldset>
            </div>
          </div>
        )}
        <Alert>{error}</Alert>
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
          <button type="button" className="btn ghost" onClick={() => onClose()}>Cancelar</button>
          <button className="btn" disabled={busy}>{member ? "Salvar" : "Convidar"}</button>
        </div>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------ assinatura
type Plan = { id: string; name: string; description: string | null; price_per_employee: number; min_monthly: number;
  features: Record<string, boolean | string> };
type Invoice = { id: string; description: string | null; amount: number; due_date: string; status: string;
  billing_type: string | null; invoice_url: string | null; bank_slip_url: string | null; paid_at: string | null;
  fiscal_invoice_url: string | null; refunded: number };
const payable = (st: string) => st === "pending" || st === "overdue";
// DEC-FIN-F: diferença proporcional do upgrade, cobrada à parte; paga, o plano novo vale na hora.
type UpgradeCharge = { invoice_id: string; amount: number; due_date: string; status: string; invoice_url: string | null };
type Billing = {
  entitlements: { plan_id: string; plan_name: string; kind: string; status: string; max_employees: number | null;
    employees: number; ends_at: string | null; expired: boolean; contact_sales: boolean } | null;
  subscription: { plan_id: string; status: string; seats: number | null; monthly_value: number | null; billing_type: string | null;
    next_due_date: string | null; past_due_since: string | null; provider: string | null;
    pending_change: { plan_id: string; plan_name: string; seats: number | null; monthly_value: number | null; since: string;
      charge: UpgradeCharge | null } | null } | null;
  customer: { billing_name: string | null; cpf_cnpj: string | null; email: string | null };
  invoices: Invoice[]; plans: Plan[]; grace_days_left: number | null; provider: "asaas" | "simulated";
};
const INV: Record<string, [string, string]> = { pending: ["A vencer", "warn"], overdue: ["Vencida", "bad"], paid: ["Paga", "ok"],
  refunded: ["Estornada", ""], cancelled: ["Cancelada", ""] };
const PAY: Record<string, string> = { UNDEFINED: "Boleto, Pix ou cartão (escolhe na fatura)", BOLETO: "Boleto", PIX: "Pix", CREDIT_CARD: "Cartão de crédito" };

export function BillingPanel({ tenantId, dev }: { tenantId: string; dev?: boolean }) {
  const b = useApi<Billing>(`/tenants/${tenantId}/billing`);
  const [pick, setPick] = useState<Plan | null>(null);
  const [msg, setMsg] = useState<{ kind: "err" | "ok"; text: string } | null>(null);
  if (!b.data) return <div className="card muted">{b.error || "Carregando…"}</div>;
  const { entitlements: e, subscription: s } = b.data;
  const paid = s && s.provider && s.monthly_value != null && s.status !== "pending" && s.status !== "trial";
  const pc = s?.pending_change;
  async function simulate(inv: Invoice, event: "paid" | "overdue") {
    try { await api(`/tenants/${tenantId}/billing/simulate/${inv.id}?event=${event}`, { method: "POST" }); b.reload(); }
    catch (err) { setMsg({ kind: "err", text: errMsg(err) }); }
  }
  return (
    <>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {s?.status === "past_due" && (
        <div className="alert err" role="alert">
          Há uma fatura em atraso. {b.data.grace_days_left ? `Em ${b.data.grace_days_left} dia(s) o acesso às escalas fica bloqueado.` : "O acesso às escalas está bloqueado até o pagamento."}
        </div>
      )}
      {pc && (
        <div className="alert" role="status">
          {s?.status === "pending"
            ? `Contratação do plano ${pc.plan_name} aguardando o pagamento da primeira fatura. O acesso é liberado assim que o pagamento for confirmado.`
            : pc.charge && (pc.charge.status === "pending" || pc.charge.status === "overdue")
              ? <>Mudança para o plano {pc.plan_name}{pc.monthly_value != null ? ` (${brl(pc.monthly_value)}/mês)` : ""}: pague a diferença
                  de {brl(pc.charge.amount)} até {fmtDate(pc.charge.due_date, { day: "2-digit", month: "2-digit" })} para liberar agora.
                  {" "}{pc.charge.invoice_url && <a href={pc.charge.invoice_url} target="_blank" rel="noreferrer">Pagar a diferença</a>}
                  {" "}Se preferir, o plano novo começa a valer com a próxima mensalidade.</>
              : `Mudança para o plano ${pc.plan_name}${pc.monthly_value != null ? ` (${brl(pc.monthly_value)}/mês)` : ""} aguardando pagamento. Até lá, continua valendo o plano atual.`}
        </div>
      )}
      <div className="card">
        <h2>Assinatura</h2>
        {e ? (
          <div className="bill-sum">
            <div><span className="muted small">Plano</span><b>{e.plan_name}</b></div>
            <div><span className="muted small">Colaboradores ativos</span><b>{e.employees}{e.max_employees ? ` de ${e.max_employees}` : s?.seats ? ` · ${s.seats} contratados` : ""}</b></div>
            {paid && <div><span className="muted small">Mensalidade</span><b>{brl(s!.monthly_value)}</b></div>}
            {paid && <div><span className="muted small">Pagamento</span><b className="small">{PAY[s!.billing_type ?? "UNDEFINED"]}</b></div>}
            {e.ends_at && <div><span className="muted small">{e.expired ? "Terminou em" : "Válido até"}</span><b>{new Date(e.ends_at).toLocaleDateString("pt-BR")}</b></div>}
            {s?.next_due_date && <div><span className="muted small">Próximo vencimento</span><b>{fmtDate(s.next_due_date, { day: "2-digit", month: "2-digit", year: "numeric" })}</b></div>}
          </div>
        ) : <p className="muted">Sem plano definido. Fale com a Tavat.</p>}
        {b.data.provider === "simulated" && <p className="muted small" style={{ marginTop: 8 }}>Ambiente de teste: nenhuma cobrança é feita de verdade.</p>}
      </div>

      <div className="card">
        <h2>{paid ? "Trocar de plano" : "Escolher um plano"}</h2>
        <p className="muted small" style={{ marginBottom: 12 }}>Preço por colaborador ativo, com mínimo mensal. Para mais de 500 pessoas, condições especiais com a equipe Tavat.</p>
        <div className="plans">
          {b.data.plans.map((p) => (
            <div key={p.id} className={`plan${e?.plan_id === p.id ? " on" : ""}`}>
              <b>{p.name}</b>
              <div className="price">{brl(p.price_per_employee)} <span className="muted small">por colaborador/mês</span></div>
              <div className="muted small">mínimo {brl(p.min_monthly)}</div>
              {p.description && <p className="small">{p.description}</p>}
              <button className="btn sm" onClick={() => setPick(p)} disabled={e?.plan_id === p.id && !!paid}>
                {e?.plan_id === p.id && paid ? "Plano atual" : "Contratar"}</button>
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <h2>Faturas</h2>
        <div className="scroll">
          <table className="tbl">
            <thead><tr><th>Vencimento</th><th>Descrição</th><th>Valor</th><th>Status</th><th /></tr></thead>
            <tbody>
              {b.data.invoices.map((i) => (
                <tr key={i.id}>
                  <td>{fmtDate(i.due_date, { day: "2-digit", month: "2-digit", year: "numeric" })}</td>
                  <td className="small">{i.description ?? "Mensalidade Tavat"}</td>
                  <td>{brl(i.amount)}</td>
                  <td><span className={`tag ${INV[i.status]?.[1]}`}>{INV[i.status]?.[0] ?? i.status}</span>
                    {i.paid_at && <span className="muted small"> em {new Date(i.paid_at).toLocaleDateString("pt-BR")}</span>}
                    {i.status === "paid" && i.refunded > 0 && <><br /><span className="muted small">{brl(i.refunded)} devolvido</span></>}</td>
                  <td className="row" style={{ flexWrap: "nowrap", justifyContent: "flex-end" }}>
                    {i.invoice_url && payable(i.status) && <a className="btn sm" href={i.invoice_url} target="_blank" rel="noreferrer">Pagar</a>}
                    {i.bank_slip_url && payable(i.status) && <a className="btn ghost sm" href={i.bank_slip_url} target="_blank" rel="noreferrer">Boleto</a>}
                    {i.fiscal_invoice_url && <a className="btn ghost sm" href={i.fiscal_invoice_url} target="_blank" rel="noreferrer">Nota fiscal</a>}
                    {dev && b.data!.provider === "simulated" && payable(i.status) && (
                      <>
                        <button className="btn ghost sm" onClick={() => simulate(i, "paid")} title="Só no ambiente de teste">Simular pagamento</button>
                        <button className="btn ghost sm" onClick={() => simulate(i, "overdue")} title="Só no ambiente de teste">Simular atraso</button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
              {b.data.invoices.length === 0 && <tr><td colSpan={5} className="muted">Nenhuma fatura ainda.</td></tr>}
            </tbody>
          </table>
        </div>
        <p className="muted small" style={{ marginTop: 8 }}>A nota fiscal de serviço é emitida automaticamente depois de cada pagamento.</p>
      </div>
      {pick && <SubscribeForm tenantId={tenantId} plan={pick} billing={b.data}
        onClose={(ok) => { setPick(null); if (ok) { b.reload(); setMsg({ kind: "ok", text: ok }); } }} />}
    </>
  );
}

function SubscribeForm({ tenantId, plan, billing, onClose }: { tenantId: string; plan: Plan; billing: Billing; onClose: (ok?: string) => void }) {
  const employees = billing.entitlements?.employees ?? 1;
  const [f, setF] = useState({ seats: Math.max(employees, billing.subscription?.seats ?? 0, 1),
    billing_name: billing.customer.billing_name ?? "", cpf_cnpj: billing.customer.cpf_cnpj ?? "",
    email: billing.customer.email ?? "", billing_type: billing.subscription?.billing_type ?? "UNDEFINED" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const value = Math.max(plan.min_monthly, f.seats * plan.price_per_employee);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await api<{ monthly_value: number; first_due_date: string; upgrade_charge: UpgradeCharge | null }>(
        `/tenants/${tenantId}/billing/subscribe`, { method: "POST", body: JSON.stringify({ plan_id: plan.id, ...f }) });
      const day = (d: string) => fmtDate(d, { day: "2-digit", month: "2-digit" });
      onClose(r.upgrade_charge
        ? `Mudança para o plano ${plan.name} registrada (${brl(r.monthly_value)} por mês). Pague a diferença de ${brl(r.upgrade_charge.amount)} até ${day(r.upgrade_charge.due_date)} para liberar agora.`
        : `Plano ${plan.name} contratado: ${brl(r.monthly_value)} por mês. A primeira fatura vence em ${day(r.first_due_date)}.`);
    } catch (err) { setError(errMsg(err)); }
    finally { setBusy(false); }
  }
  return (
    <Modal title={`Contratar ${plan.name}`} onClose={() => onClose()}>
      <form onSubmit={save}>
        <label className="field"><span className="lbl">Colaboradores contratados (vidas)</span>
          <input className="input" type="number" min={employees} value={f.seats} onChange={(e) => setF({ ...f, seats: +e.target.value })} />
          <span className="muted small">Hoje a empresa tem {employees} colaborador(es) ativo(s).</span></label>
        <div className="two">
          <label className="field"><span className="lbl">Razão social ou nome para a nota</span>
            <input className="input" required minLength={3} value={f.billing_name} onChange={(e) => setF({ ...f, billing_name: e.target.value })} /></label>
          <label className="field"><span className="lbl">CNPJ ou CPF</span>
            <input className="input" required inputMode="numeric" value={f.cpf_cnpj} onChange={(e) => setF({ ...f, cpf_cnpj: e.target.value })} /></label>
        </div>
        <div className="two">
          <label className="field"><span className="lbl">E-mail do financeiro</span>
            <input className="input" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
          <label className="field"><span className="lbl">Forma de pagamento</span>
            <select className="input" value={f.billing_type} onChange={(e) => setF({ ...f, billing_type: e.target.value })}>
              {Object.entries(PAY).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select></label>
        </div>
        <div className="alert info">Mensalidade: <b>{brl(value)}</b> ({f.seats} × {brl(plan.price_per_employee)}{value === plan.min_monthly ? ", valor mínimo" : ""}). A fatura chega no e-mail do financeiro.</div>
        <Alert>{error}</Alert>
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
          <button type="button" className="btn ghost" onClick={() => onClose()}>Cancelar</button>
          <button className="btn" disabled={busy || f.seats < employees}>Contratar</button>
        </div>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------ colaborador: editar e desligar
type Employee = { id: string; full_name: string; email: string | null; phone: string | null; registration: string | null;
  job_title: string | null; team_id: string | null; status: string };

export function EmployeeEditModal({ tenantId, employee, canTerminate, onClose }: {
  tenantId: string; employee: Employee; canTerminate: boolean; onClose: (changed?: boolean) => void;
}) {
  const org = useApi<Org>(`/tenants/${tenantId}/org`);
  const [f, setF] = useState({ full_name: employee.full_name, email: employee.email ?? "", phone: employee.phone ?? "",
    registration: employee.registration ?? "", job_title: employee.job_title ?? "", team_id: employee.team_id ?? "",
    status: employee.status === "on_leave" ? "on_leave" : "active" });
  const [term, setTerm] = useState<{ last_day: string; reason: string } | null>(null);
  const [error, setError] = useState("");
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api(`/tenants/${tenantId}/employees/${employee.id}`, { method: "PATCH", body: JSON.stringify({
        ...f, email: f.email || null, phone: f.phone || null, registration: f.registration || null,
        job_title: f.job_title || null, team_id: f.team_id || null }) });
      onClose(true);
    } catch (err) { setError(errMsg(err)); }
  }
  async function terminate() {
    if (!term) return;
    setError("");
    try {
      await api(`/tenants/${tenantId}/employees/${employee.id}/terminate`, { method: "POST",
        body: JSON.stringify({ last_day: term.last_day, reason: term.reason || null }) });
      onClose(true);
    } catch (err) { setError(errMsg(err)); }
  }
  return (
    <Modal title={employee.full_name} onClose={() => onClose()} wide>
      {!term ? (
        <form onSubmit={save}>
          <div className="two">
            <label className="field"><span className="lbl">Nome</span>
              <input className="input" required minLength={3} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></label>
            <label className="field"><span className="lbl">Matrícula</span>
              <input className="input" value={f.registration} onChange={(e) => setF({ ...f, registration: e.target.value })} /></label>
          </div>
          <div className="two">
            <label className="field"><span className="lbl">Celular (WhatsApp)</span>
              <input className="input" inputMode="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></label>
            <label className="field"><span className="lbl">E-mail</span>
              <input className="input" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
          </div>
          <div className="two">
            <label className="field"><span className="lbl">Cargo</span>
              <input className="input" value={f.job_title} onChange={(e) => setF({ ...f, job_title: e.target.value })} /></label>
            <label className="field"><span className="lbl">Equipe</span>
              <select className="input" value={f.team_id} onChange={(e) => setF({ ...f, team_id: e.target.value })}>
                <option value="">Sem equipe</option>
                {org.data?.teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select></label>
          </div>
          <label className="field"><span className="lbl">Situação</span>
            <select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
              <option value="active">Ativo</option><option value="on_leave">Afastado</option>
            </select></label>
          <Alert>{error}</Alert>
          <div className="row" style={{ marginTop: 12 }}>
            {canTerminate && <button type="button" className="btn ghost danger" onClick={() => setTerm({ last_day: new Date().toISOString().slice(0, 10), reason: "" })}>Desligar…</button>}
            <span style={{ flex: 1 }} />
            <button type="button" className="btn ghost" onClick={() => onClose()}>Cancelar</button>
            <button className="btn">Salvar</button>
          </div>
        </form>
      ) : (
        <>
          <p>Desligar <b>{employee.full_name}</b> tira a pessoa das escalas em rascunho depois do último dia e encerra o acesso ao app.
            As escalas já publicadas e o histórico ficam guardados.</p>
          <div className="two">
            <label className="field"><span className="lbl">Último dia de trabalho</span>
              <input className="input" type="date" value={term.last_day} onChange={(e) => setTerm({ ...term, last_day: e.target.value })} /></label>
            <label className="field"><span className="lbl">Motivo (opcional)</span>
              <input className="input" value={term.reason} onChange={(e) => setTerm({ ...term, reason: e.target.value })} /></label>
          </div>
          <Alert>{error}</Alert>
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
            <button className="btn ghost" onClick={() => setTerm(null)}>Voltar</button>
            <button className="btn danger" onClick={terminate}>Confirmar desligamento</button>
          </div>
        </>
      )}
    </Modal>
  );
}
