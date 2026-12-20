"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

/* Esqueleto das telas de escritório (backoffice Tavat; depois RH e gerentes):
   menu lateral com grupos, barra superior fina e um painel lateral opcional (assistente). */

export type NavItem = { href: string; label: string; icon: keyof typeof ICONS; badge?: number | null };
export type NavGroup = { label: string; items: NavItem[] };

export const ICONS = {
  home: "M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  bldg: "M4 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16M16 9h3a1 1 0 0 1 1 1v11M8 7h4M8 11h4M8 15h4M2 21h20",
  inbox: "M22 12h-6l-2 3h-4l-2-3H2M5.5 5h13L22 12v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z",
  tag: "M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8zM7.5 7.5h.01",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  user: "M20 21a8 8 0 0 0-16 0M12 13a5 5 0 1 0 0-10 5 5 0 0 0 0 10z",
  brief: "M3 8a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2",
  team: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  log: "M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6M8 13h8M8 17h5",
  cash: "M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6",
  cal: "M3 6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM16 2v4M8 2v4M3 10h18",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z",
  upload: "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12",
  tree: "M12 3v6M5 21v-4a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v4M12 9h0M9 3h6v6H9zM2 21h6M16 21h6",
  spark: "M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-3.5-3.5",
  menu: "M4 6h16M4 12h16M4 18h10",
  out: "M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3",
  plus: "M12 5v14M5 12h14",
  send: "M5 12h14M13 6l6 6-6 6",
  x: "M18 6 6 18M6 6l12 12",
  book: "M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5zM4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5",
};

export function Icon({ name, size = 18 }: { name: keyof typeof ICONS; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[name]} /></svg>
  );
}

export const initials = (name: string) =>
  name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]?.toUpperCase()).join("") || "?";

type Space = { key: string; label: string };

export function Shell({ product, groups, active, crumb, user, spaces, spaceKey, onSpace, onLogout, onSearch,
  searchPlaceholder, side, sideLabel, actions, children }: {
  product: string; groups: NavGroup[]; active: string; crumb: string;
  user: { name: string; role: string };
  spaces: Space[]; spaceKey: string; onSpace: (k: string) => void; onLogout: () => void;
  onSearch?: (q: string) => void; searchPlaceholder?: string;
  side?: React.ReactNode; sideLabel?: string; actions?: React.ReactNode; children: React.ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const [sideOpen, setSideOpen] = useState(true);
  const [q, setQ] = useState("");
  useEffect(() => {
    setCollapsed(localStorage.getItem("tavat.nav") === "min");
    setSideOpen(localStorage.getItem("tavat.side") !== "off" && window.innerWidth >= 1200);
  }, []);
  useEffect(() => setDrawer(false), [active]);
  const toggleNav = () => {
    if (window.innerWidth < 960) return setDrawer((d) => !d);
    setCollapsed((c) => { localStorage.setItem("tavat.nav", c ? "full" : "min"); return !c; });
  };
  const toggleSide = () => setSideOpen((o) => { localStorage.setItem("tavat.side", o ? "off" : "on"); return !o; });

  return (
    <div className={`shell${collapsed ? " min" : ""}${drawer ? " drawer" : ""}`}>
      <aside className="nav" aria-label="Menu principal">
        <div className="brand">
          <img src="/assets/logo-white.png" alt="Tavat" />
          <span>{product}</span>
          <button className="nav-close" onClick={() => setDrawer(false)} aria-label="Fechar menu"><Icon name="x" /></button>
        </div>
        <nav>
          {groups.map((g) => (
            <div key={g.label} className="grp">
              <div className="grp-lbl">{g.label}</div>
              {g.items.map((it) => (
                <Link key={it.href} href={it.href} className={`nav-it${active === it.href ? " on" : ""}`}
                  aria-current={active === it.href ? "page" : undefined} title={it.label}>
                  <Icon name={it.icon} />
                  <span className="txt">{it.label}</span>
                  {!!it.badge && <span className="badge">{it.badge}</span>}
                </Link>
              ))}
            </div>
          ))}
        </nav>
        <div className="me">
          <div className="av">{initials(user.name)}</div>
          <div className="who"><b>{user.name}</b><span>{user.role}</span></div>
          <button onClick={onLogout} aria-label="Sair" title="Sair"><Icon name="out" /></button>
        </div>
        {spaces.length > 1 && (
          <select className="space" value={spaceKey} onChange={(e) => onSpace(e.target.value)} aria-label="Trocar de espaço">
            {spaces.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
          </select>
        )}
      </aside>
      <div className="scrim" onClick={() => setDrawer(false)} aria-hidden="true" />

      <div className="main">
        <header className="bar">
          <button className="ib" onClick={toggleNav} aria-label="Mostrar ou recolher o menu"><Icon name="menu" size={20} /></button>
          <div className="crumb"><span>{product}</span><span>/</span><b>{crumb}</b></div>
          <span className="sp" />
          {onSearch && (
            <form className="search" role="search" onSubmit={(e) => { e.preventDefault(); onSearch(q.trim()); }}>
              <Icon name="search" size={16} />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={searchPlaceholder ?? "Buscar…"} aria-label="Buscar" />
            </form>
          )}
          {actions}
          <a className="ib" href="/docs" target="_blank" rel="noreferrer" title="Ajuda e documentação"><Icon name="book" /><span className="hide-sm">Ajuda</span></a>
          {side && (
            <button className={`ib ai${sideOpen ? " on" : ""}`} onClick={toggleSide} aria-pressed={sideOpen}
              aria-label={sideLabel} title={sideLabel}><Icon name="spark" /><span>{sideLabel}</span></button>
          )}
        </header>
        <div className="body">
          <div className="content">{children}</div>
          {side && sideOpen && <aside className="side" aria-label={sideLabel}>{side}</aside>}
        </div>
      </div>
    </div>
  );
}

/** Cabeçalho de página: sobretítulo, título, descrição e ações. */
export function PageHead({ eyebrow, title, desc, children }: { eyebrow?: string; title: string; desc?: string; children?: React.ReactNode }) {
  return (
    <div className="phead">
      <div className="t">
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {desc && <p>{desc}</p>}
      </div>
      {children && <div className="acts">{children}</div>}
    </div>
  );
}

/** Cartão de indicador com ícone. */
export function Kpi({ icon, label, value, sub, tone = "acc", pct }: {
  icon: keyof typeof ICONS; label: string; value: React.ReactNode; sub?: React.ReactNode;
  tone?: "acc" | "violet" | "green" | "amber"; pct?: number | null;
}) {
  return (
    <div className={`kpi ${tone}`}>
      <div className="kh"><span className="ic"><Icon name={icon} /></span><span className="kl">{label}</span></div>
      <div className="kv">{value}</div>
      {sub && <div className="ks">{sub}</div>}
      {pct != null && <div className="meter" aria-hidden="true"><i style={{ width: `${Math.max(2, Math.min(100, pct))}%` }} /></div>}
    </div>
  );
}

/** Painel branco com cabeçalho. */
export function Panel({ title, sub, action, children, flush }: {
  title: string; sub?: string; action?: React.ReactNode; children: React.ReactNode; flush?: boolean;
}) {
  return (
    <section className="panel">
      <div className="ph"><div><h2>{title}</h2>{sub && <p>{sub}</p>}</div>{action}</div>
      <div className={flush ? "pb flush" : "pb"}>{children}</div>
    </section>
  );
}
