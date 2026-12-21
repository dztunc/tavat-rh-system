"use client";

import { useParams, useRouter } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { api, ApiError, getSession, maskCpf, setSession } from "@/lib/api";
import { AdminApp } from "@/components/admin";
import { AiKeyPanel } from "@/components/ai-key";
import { Assistant } from "@/components/assistant";
import { CompanyOpportunities } from "@/components/marketplace";
import { ProfessionalApp } from "@/components/pro";
import { PlanBanner, Planner } from "@/components/planner";
import { MySchedule, SchedulesPanel } from "@/components/schedules";
import { CompanyAttendance, MyAttendance, useMyAttendance } from "@/components/attendance";
import { CompanyReports } from "@/components/reports";
import { PendingTerms, SecurityModal, type PendingLegal } from "@/components/account";
import { BillingPanel, EmployeeEditModal, MembersPanel } from "@/components/company-admin";
import { NotificationBell } from "@/components/notifications";
import { Icon, PageHead, Shell, type NavGroup, type NavItem } from "@/components/shell";
import { CompanyVerification, CompanyVerifiedNotice } from "@/components/verification";

type Membership = { tenant_id: string; tenant_name: string; slug: string; role: Role };
type Role = "tenant_admin" | "hr" | "manager" | "employee" | "it" | "finance" | "buyer" | "viewer";
type Me = { profile: { cpf: string; full_name: string }; memberships: Membership[];
  platform_role: string | null; professional_status: string | null; pending_legal?: PendingLegal[] };
type Employee = {
  id: string; cpf: string; full_name: string; email: string | null; phone: string | null;
  registration: string | null; job_title: string | null; team_id: string | null; team_name: string | null;
  status: string; admission_date: string | null; has_access: boolean;
};
type ImportResult = { created: number; updated: number; valid_rows: number; dry_run: boolean;
  errors: { line: number; message: string }[] };
type Org = {
  companies: { id: string; legal_name: string; cnpj: string | null }[];
  branches: { id: string; company_id: string; name: string; city: string | null; state: string | null }[];
  departments: { id: string; branch_id: string; name: string }[];
  teams: { id: string; department_id: string; name: string; employees: number }[];
};

const ROLE_LABEL: Record<Role, string> = {
  tenant_admin: "Administrador", hr: "RH", manager: "Gerente", employee: "Colaborador",
  it: "TI", finance: "Financeiro", buyer: "Compras", viewer: "Leitura",
};
const isDev = () => typeof window !== "undefined" && /localhost|127\.0\.0\.1/.test(window.location.hostname);
const isHr = (r: Role) => r === "hr" || r === "tenant_admin";


/* Uma pessoa (um CPF) pode ter vários "espaços": empresas onde trabalha ou administra,
   o perfil de renda extra (marketplace) e, para a equipe Tavat, o backoffice. */
type Space = { key: string; label: string; kind: "tenant" | "pro" | "admin"; membership?: Membership };

export default function Home() {
  const router = useRouter();
  const path = (useParams().path as string[] | undefined) ?? [];
  const inAdmin = path[0] === "admin";
  const [me, setMe] = useState<Me | null>(null);
  const [spaceKey, setSpaceKey] = useState<string>("");
  const [error, setError] = useState("");
  const [security, setSecurity] = useState(false);

  useEffect(() => {
    if (!getSession()) return router.replace("/login");
    api<Me>("/me")
      .then((m) => {
        setMe(m);
        const saved = localStorage.getItem("tavat.space");
        setSpaceKey(saved ?? (m.platform_role ? "admin" : m.memberships[0] ? `t:${m.memberships[0].tenant_id}` : "pro"));
      })
      .catch((e) => (e instanceof ApiError && e.status === 401 ? router.replace("/login") : setError(e.message)));
  }, [router]);

  // /admin só para a equipe Tavat; quem escolheu o backoffice vai para /admin.
  useEffect(() => {
    if (!me) return;
    // navegação completa: o app.* é reescrito para /app no servidor e o router do cliente
    // às vezes ignora um replace logo depois do login
    if (inAdmin && !me.platform_role) window.location.replace("/");
    else if (!inAdmin && me.platform_role) {
      // espaço salvo que não existe mais (ex.: de outro login neste navegador) cai no primeiro, o backoffice
      const known = spaceKey === "pro" || me.memberships.some((m) => `t:${m.tenant_id}` === spaceKey);
      if (!known) window.location.replace("/admin/visao-geral");
    }
  }, [me, inAdmin, spaceKey, router]);

  function logout() {
    setSession(null);
    localStorage.removeItem("tavat.space");
    router.replace("/login");
  }

  if (error) return <main className="wrap"><div className="alert err">{error}</div></main>;
  if (!me) return <main className="wrap muted">Carregando…</main>;
  if (me.pending_legal?.length)
    return <PendingTerms items={me.pending_legal} onLogout={logout} onDone={() => setMe({ ...me, pending_legal: [] })} />;

  const spaces: Space[] = [
    ...(me.platform_role ? [{ key: "admin", label: "Backoffice Tavat", kind: "admin" as const }] : []),
    ...me.memberships.map((m) => ({ key: `t:${m.tenant_id}`, label: `${m.tenant_name} · ${ROLE_LABEL[m.role]}`, kind: "tenant" as const, membership: m })),
    { key: "pro", label: me.professional_status ? "Renda extra" : "Renda extra (criar perfil)", kind: "pro" as const },
  ];
  const space = spaces.find((s) => s.key === spaceKey) ?? spaces[0];
  const choose = (k: string) => {
    setSpaceKey(k); localStorage.setItem("tavat.space", k);
    router.push(k === "admin" ? "/admin/visao-geral" : "/");
  };

  // Backoffice Tavat: telas com menu lateral e endereço próprio (/admin/<página>).
  if (inAdmin || space.kind === "admin") {
    if (!me.platform_role || !inAdmin) return null;   // o efeito abaixo redireciona
    return (
      <Suspense>
        <AdminApp page={path[1] ?? "visao-geral"} role={me.platform_role} userName={me.profile.full_name}
          spaces={spaces} spaceKey="admin" onSpace={choose} onLogout={logout} />
      </Suspense>
    );
  }

  // Empresa (admin, RH, gerente, TI, financeiro, compras, leitura): o mesmo esqueleto do backoffice, com menu
  // lateral e endereço próprio por página. Colaborador e profissional seguem no layout pensado para o celular.
  if (space.kind === "tenant" && space.membership!.role !== "employee") {
    const m = space.membership!;
    return (
      <>
        <CompanyShell key={space.key} role={m.role as Exclude<Role, "employee">} tenantId={m.tenant_id} tenantName={m.tenant_name}
          page={path[0]} userName={me.profile.full_name} spaces={spaces} spaceKey={space.key} onSpace={choose}
          onLogout={logout} onSecurity={() => setSecurity(true)} />
        {security && <SecurityModal onClose={() => setSecurity(false)} />}
      </>
    );
  }

  return (
    <>
      <header className="top">
        <div className="in">
          <img src="/assets/logo-blue.png" alt="Tavat" />
          {spaces.length > 1 && (
            <select className="input" style={{ width: "auto", maxWidth: 320, height: 36 }} value={space.key}
              aria-label="Espaço" onChange={(e) => choose(e.target.value)}>
              {spaces.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
            </select>
          )}
          <span className="sp" />
          <div className="who">
            <b>{me.profile.full_name}</b>
            {maskCpf(me.profile.cpf)}
          </div>
          <NotificationBell />
          <button className="btn ghost sm" onClick={() => setSecurity(true)}>Segurança</button>
          <button className="btn ghost sm" onClick={logout}>Sair</button>
        </div>
      </header>
      {security && <SecurityModal onClose={() => setSecurity(false)} />}
      <main className={space.kind === "pro" ? "wrap pro-wrap" : "wrap"}>
        {space.kind === "pro" ? <ProfessionalApp name={me.profile.full_name} start={path[0]} />
          : <EmployeeView />}
      </main>
    </>
  );
}

type CompanyTab = "planner" | "schedules" | "assistant" | "attendance" | "reports" | "vagas" | "people" | "import" | "org" | "users" | "billing" | "verification" | "ai";

/* Páginas da empresa: endereço, rótulo, ícone, grupo do menu e descrição. */
const PAGES: Record<CompanyTab, { slug: string; label: string; icon: NavItem["icon"]; group: string; desc: string }> = {
  planner: { slug: "planejamento", label: "Planejamento 5x2", icon: "grid", group: "ESCALA",
    desc: "Compare os cenários da 5x2 e gere os rascunhos de escala da unidade." },
  schedules: { slug: "escalas", label: "Escalas", icon: "cal", group: "ESCALA",
    desc: "Rascunhos e escalas publicadas de cada equipe, com as regras da CLT conferidas." },
  assistant: { slug: "assistente", label: "Assistente", icon: "spark", group: "ESCALA",
    desc: "Peça ajustes na escala em português. Nada é publicado sem a sua revisão." },
  attendance: { slug: "ponto", label: "Ponto", icon: "clock", group: "EQUIPE",
    desc: "Marcações do app comparadas com a escala publicada. Controle de presença, não ponto oficial." },
  people: { slug: "colaboradores", label: "Colaboradores", icon: "team", group: "EQUIPE",
    desc: "Quem é da empresa, em que equipe está e se já tem acesso ao app." },
  import: { slug: "importar", label: "Importar CSV", icon: "upload", group: "EQUIPE",
    desc: "Traga os colaboradores de uma planilha." },
  org: { slug: "estrutura", label: "Estrutura", icon: "tree", group: "EQUIPE",
    desc: "Empresas, unidades, departamentos e equipes." },
  vagas: { slug: "vagas", label: "Vagas", icon: "brief", group: "MARKETPLACE",
    desc: "Trabalhos pontuais com profissionais autônomos verificados." },
  verification: { slug: "verificacao", label: "Verificação", icon: "inbox", group: "MARKETPLACE",
    desc: "Dados e documentos da empresa para publicar vagas no marketplace." },
  reports: { slug: "relatorios", label: "Relatórios", icon: "log", group: "EMPRESA",
    desc: "Escala, cobertura, folgas, ponto e marketplace por período. Prévia na tela e exportação em CSV." },
  users: { slug: "usuarios", label: "Usuários", icon: "user", group: "EMPRESA",
    desc: "Quem acessa o painel e com qual papel." },
  billing: { slug: "assinatura", label: "Assinatura", icon: "cash", group: "EMPRESA",
    desc: "Plano, faturas e dados de cobrança." },
  ai: { slug: "ia", label: "IA", icon: "spark", group: "EMPRESA",
    desc: "Chave do Claude da empresa para o assistente." },
};
const GROUP_ORDER = ["ESCALA", "EQUIPE", "MARKETPLACE", "EMPRESA"];
const SLUG_TAB: Record<string, CompanyTab> = Object.fromEntries(
  (Object.entries(PAGES) as [CompanyTab, (typeof PAGES)[CompanyTab]][]).map(([k, v]) => [v.slug, k]));

/* O que cada papel da empresa vê. */
const VIEWS: Record<Exclude<Role, "employee">, CompanyTab[]> = {
  tenant_admin: ["planner", "schedules", "assistant", "attendance", "people", "import", "org", "vagas", "verification", "reports", "users", "billing", "ai"],
  hr: ["planner", "schedules", "assistant", "attendance", "people", "import", "org", "vagas", "reports", "users"],
  manager: ["schedules", "assistant", "attendance", "people", "vagas", "reports"],
  it: ["users", "org"],
  finance: ["billing", "reports"],
  buyer: ["vagas", "schedules", "reports"],
  viewer: ["schedules"],
};

function CompanyShell({ role, tenantId, tenantName, page, userName, spaces, spaceKey, onSpace, onLogout, onSecurity }: {
  role: Exclude<Role, "employee">; tenantId: string; tenantName: string; page?: string; userName: string;
  spaces: { key: string; label: string }[]; spaceKey: string; onSpace: (k: string) => void;
  onLogout: () => void; onSecurity: () => void;
}) {
  const router = useRouter();
  const [openVersion, setOpenVersion] = useState<string | null>(null);
  const tabs = VIEWS[role] ?? VIEWS.viewer;
  const wanted = page ? SLUG_TAB[page] : undefined;
  const tab: CompanyTab = wanted && tabs.includes(wanted) ? wanted : tabs[0];
  const go = (t: CompanyTab) => router.push(`/${PAGES[t].slug}`);
  const groups: NavGroup[] = GROUP_ORDER.map((g) => ({
    label: g,
    items: tabs.filter((t) => PAGES[t].group === g).map((t) => ({ href: `/${PAGES[t].slug}`, label: PAGES[t].label, icon: PAGES[t].icon })),
  })).filter((g) => g.items.length);
  const pg = PAGES[tab];
  return (
    <Shell product={tenantName} groups={groups} active={`/${pg.slug}`} crumb={pg.label}
      user={{ name: userName, role: ROLE_LABEL[role] }} spaces={spaces} spaceKey={spaceKey} onSpace={onSpace} onLogout={onLogout}
      actions={<>
        <NotificationBell onNavigate={(p) => router.push(p)} />
        <button className="ib" onClick={onSecurity} title="Segurança da conta"><Icon name="user" /><span className="hide-sm">Segurança</span></button>
      </>}>
      <PageHead eyebrow={pg.group} title={pg.label} desc={pg.desc} />
      <PlanBanner tenantId={tenantId} />
      {tab === "planner" && <Planner tenantId={tenantId} />}
      {tab === "schedules" && <SchedulesPanel tenantId={tenantId} openVersion={openVersion} />}
      {tab === "assistant" && <Assistant tenantId={tenantId} onOpenVersion={(id) => { setOpenVersion(id); go("schedules"); }} />}
      {tab === "vagas" && <>
        <CompanyVerifiedNotice tenantId={tenantId} onGo={tabs.includes("verification") ? () => go("verification") : undefined} />
        <CompanyOpportunities tenantId={tenantId} /></>}
      {tab === "reports" && <CompanyReports tenantId={tenantId} />}
      {tab === "attendance" && <CompanyAttendance tenantId={tenantId} canConfigure={isHr(role)} />}
      {tab === "people" && <EmployeeList tenantId={tenantId} canInvite={tabs.includes("import")} canEdit={isHr(role)} />}
      {tab === "import" && <ImportCsv tenantId={tenantId} onDone={() => go("people")} />}
      {tab === "org" && <OrgTree tenantId={tenantId} />}
      {tab === "users" && <MembersPanel tenantId={tenantId} />}
      {tab === "billing" && <BillingPanel tenantId={tenantId} dev={isDev()} />}
      {tab === "verification" && <CompanyVerification tenantId={tenantId} />}
      {tab === "ai" && <AiKeyPanel path={`/tenants/${tenantId}/ai/key`} scope="empresa" />}
    </Shell>
  );
}

function EmployeeView() {
  const att = useMyAttendance();
  const [tab, setTab] = useState<"ponto" | "escala">("ponto");
  const hasPonto = !!att.data?.length;
  const show = hasPonto ? tab : "escala";
  return (
    <>
      <h1>{show === "ponto" ? "Meu ponto" : "Minha escala"}</h1>
      {hasPonto && (
        <div className="row" style={{ margin: "8px 0" }} role="group" aria-label="Seções">
          <button className={`chip${show === "ponto" ? " on" : ""}`} aria-pressed={show === "ponto"} onClick={() => setTab("ponto")}>Ponto</button>
          <button className={`chip${show === "escala" ? " on" : ""}`} aria-pressed={show === "escala"} onClick={() => setTab("escala")}>Escala</button>
        </div>
      )}
      {show === "ponto" ? <MyAttendance data={att.data!} reload={att.reload} /> : <>
        <p className="muted" style={{ margin: "4px 0 16px" }}>Dias de trabalho e folgas publicados pela sua empresa.</p>
        <MySchedule />
      </>}
    </>
  );
}

function EmployeeList({ tenantId, canInvite = false, canEdit = false }: { tenantId: string; canInvite?: boolean; canEdit?: boolean }) {
  const [editing, setEditing] = useState<Employee | null>(null);
  const [q, setQ] = useState("");
  const [data, setData] = useState<{ total: number; items: Employee[] } | null>(null);
  const [page, setPage] = useState(0);
  const [code, setCode] = useState<{ name: string; code: string; expires_at: string; sent_to?: string | null } | null>(null);
  const [error, setError] = useState("");
  const size = 50;

  const load = useCallback(() => {
    const params = new URLSearchParams({ limit: String(size), offset: String(page * size) });
    if (q.trim()) params.set("q", q.trim());
    api<{ total: number; items: Employee[] }>(`/tenants/${tenantId}/employees?${params}`)
      .then(setData).catch((e) => setError(e.message));
  }, [tenantId, q, page]);

  useEffect(() => {
    const t = setTimeout(load, 250);
    return () => clearTimeout(t);
  }, [load]);

  async function invite(e: Employee) {
    setError("");
    try {
      const r = await api<{ code: string; expires_at: string; sent_to?: string | null }>(
        `/tenants/${tenantId}/employees/${e.id}/activation-code`, { method: "POST" });
      setCode({ name: e.full_name, ...r });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Erro ao gerar código");
    }
  }

  return (
    <div className="card">
      <div className="row" style={{ marginBottom: 12 }}>
        <input className="input" style={{ maxWidth: 340 }} placeholder="Buscar por nome, CPF ou matrícula"
          value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} aria-label="Buscar" />
        <span className="muted">{data ? `${data.total} colaborador(es)` : ""}</span>
      </div>
      {error && <div className="alert err">{error}</div>}
      <div className="scroll">
        <table className="tbl">
          <thead><tr><th>Nome</th><th>CPF</th><th>Cargo</th><th>Equipe</th><th>Acesso</th>{canInvite && <th />}</tr></thead>
          <tbody>
            {data?.items.map((e) => (
              <tr key={e.id}>
                <td>{e.full_name}{e.registration && <div className="muted" style={{ fontSize: 12 }}>Mat. {e.registration}</div>}
                  {e.status === "on_leave" && <span className="tag warn">Afastado</span>}</td>
                <td>{maskCpf(e.cpf)}</td>
                <td>{e.job_title ?? "—"}</td>
                <td>{e.team_name ?? "—"}</td>
                <td>{e.has_access ? <span className="tag ok">Ativo</span> : <span className="tag warn">Pendente</span>}</td>
                {canInvite && (
                  <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    {canEdit && <button className="btn ghost sm" onClick={() => setEditing(e)}>Editar</button>}
                    <button className="btn ghost sm" onClick={() => invite(e)}>
                      {e.has_access ? "Redefinir senha" : "Gerar código"}
                    </button>
                  </td>
                )}
              </tr>
            ))}
            {data && data.items.length === 0 && (
              <tr><td colSpan={6} className="muted">Nenhum colaborador encontrado.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {data && data.total > size && (
        <div className="row" style={{ marginTop: 12, justifyContent: "flex-end" }}>
          <button className="btn ghost sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Anterior</button>
          <span className="muted">Página {page + 1} de {Math.ceil(data.total / size)}</span>
          <button className="btn ghost sm" disabled={(page + 1) * size >= data.total} onClick={() => setPage(page + 1)}>Próxima</button>
        </div>
      )}
      {editing && <EmployeeEditModal tenantId={tenantId} employee={editing} canTerminate={canEdit}
        onClose={(changed) => { setEditing(null); if (changed) load(); }} />}
      {code && (
        <div className="modal" role="dialog" aria-modal="true" onClick={() => setCode(null)}>
          <div className="card" onClick={(e) => e.stopPropagation()}>
            <h2>Código de acesso</h2>
            <p className="muted" style={{ marginTop: 6 }}>{code.sent_to ? `Enviamos para ${code.sent_to}. Se não chegar, entregue` : "Entregue"} a {code.name}. Ele vale até {new Date(code.expires_at).toLocaleString("pt-BR")} e só pode ser usado uma vez.</p>
            <div className="code">{code.code}</div>
            <p className="muted" style={{ fontSize: 13 }}>No app: <b>Primeiro acesso</b> → CPF + código → criar senha.</p>
            <button className="btn full" style={{ marginTop: 14 }} onClick={() => setCode(null)}>Fechar</button>
          </div>
        </div>
      )}
    </div>
  );
}

const SAMPLE = `cpf;nome;email;telefone;matricula;cargo;data_admissao;unidade;departamento;equipe
529.982.247-25;Maria da Silva;maria@empresa.com;62999990000;1001;Vendedora;01/03/2024;Loja Goiânia;Comercial;Equipe 01`;

function ImportCsv({ tenantId, onDone }: { tenantId: string; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function send(dryRun: boolean) {
    if (!file) return;
    setBusy(true);
    setError("");
    const fd = new FormData();
    fd.append("file", file);
    try {
      setResult(await api<ImportResult>(`/tenants/${tenantId}/employees/import?dry_run=${dryRun}`, { method: "POST", body: fd }));
    } catch (e) {
      const detail = (e as ApiError).data as { detail?: { errors?: ImportResult["errors"] } } | undefined;
      if (detail?.detail?.errors) setResult({ created: 0, updated: 0, valid_rows: 0, dry_run: true, errors: detail.detail.errors });
      else setError(e instanceof ApiError ? e.message : "Erro na importação");
    } finally {
      setBusy(false);
    }
  }

  const imported = result && !result.dry_run && result.errors.length === 0;
  return (
    <div className="card">
      <h2>Importar colaboradores</h2>
      <p className="muted" style={{ marginTop: 6 }}>
        Arquivo CSV separado por ponto e vírgula ou vírgula (o Excel salva assim em “CSV”). Colunas obrigatórias: <b>cpf</b> e <b>nome</b>.
        Unidade, departamento e equipe são criados se ainda não existirem. CPFs já cadastrados são atualizados.
      </p>
      <pre className="sample">{SAMPLE}</pre>
      <div className="row" style={{ marginTop: 8 }}>
        <input type="file" accept=".csv,text/csv" aria-label="Arquivo CSV"
          onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); }} />
        <button className="btn ghost" disabled={!file || busy} onClick={() => send(true)}>Validar</button>
        <button className="btn" disabled={!file || busy || !result?.dry_run || result.errors.length > 0}
          onClick={() => send(false)}>Importar</button>
      </div>
      {busy && <p className="muted" style={{ marginTop: 10 }}>Processando…</p>}
      {error && <div className="alert err" style={{ marginTop: 12 }}>{error}</div>}
      {result && result.errors.length > 0 && (
        <div className="alert err" style={{ marginTop: 12 }}>
          {result.errors.length} linha(s) com problema. Corrija o arquivo e valide de novo; nada foi gravado.
          <ul className="err-list">
            {result.errors.slice(0, 200).map((e) => <li key={`${e.line}-${e.message}`}>Linha {e.line}: {e.message}</li>)}
          </ul>
        </div>
      )}
      {result?.dry_run && result.errors.length === 0 && (
        <div className="alert ok" style={{ marginTop: 12 }}>{result.valid_rows} linha(s) válidas. Clique em Importar para gravar.</div>
      )}
      {imported && (
        <div className="alert ok" style={{ marginTop: 12 }}>
          Importação concluída: {result.created} novo(s), {result.updated} atualizado(s).{" "}
          <button className="btn sm" onClick={onDone}>Ver colaboradores</button>
        </div>
      )}
    </div>
  );
}

function OrgTree({ tenantId }: { tenantId: string }) {
  const [org, setOrg] = useState<Org | null>(null);
  useEffect(() => { api<Org>(`/tenants/${tenantId}/org`).then(setOrg); }, [tenantId]);
  if (!org) return <p className="muted">Carregando…</p>;
  if (org.companies.length === 0) return <div className="card muted">Nenhuma empresa cadastrada.</div>;
  return (
    <div className="card tree">
      <ul>
        {org.companies.map((c) => (
          <li key={c.id}><b>{c.legal_name}</b> {c.cnpj && <span className="muted">· CNPJ {c.cnpj}</span>}
            <ul>
              {org.branches.filter((b) => b.company_id === c.id).map((b) => (
                <li key={b.id}>{b.name} <span className="muted">{[b.city, b.state].filter(Boolean).join("/")}</span>
                  <ul>
                    {org.departments.filter((d) => d.branch_id === b.id).map((d) => (
                      <li key={d.id}>{d.name}
                        <ul>
                          {org.teams.filter((t) => t.department_id === d.id).map((t) => (
                            <li key={t.id}>{t.name} <span className="tag acc">{t.employees}</span></li>
                          ))}
                        </ul>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </div>
  );
}
