"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";

export const WD = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];

export const brl = (v: number | null | undefined) =>
  v == null ? "—" : v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export function fmtDate(iso: string, opts: Intl.DateTimeFormatOptions = { day: "2-digit", month: "2-digit" }) {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("pt-BR", opts);
}

export function weekday(iso: string) {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return WD[new Date(y, m - 1, d).getDay()];
}

export function nextMonth() {
  const d = new Date();
  d.setMonth(d.getMonth() + 1, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export function errMsg(e: unknown) {
  if (e instanceof ApiError) return e.message;
  return e instanceof Error ? e.message : "Algo deu errado.";
}

/** Carrega um recurso da API e permite recarregar. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const reload = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    setError("");
    try {
      setData(await api<T>(path));
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    setData(null);
    reload();
  }, [reload]);
  return { data, error, loading, reload, setData };
}

export function Alert({ kind = "err", children }: { kind?: "err" | "ok" | "info"; children: React.ReactNode }) {
  if (!children) return null;
  return <div className={`alert ${kind}`} role={kind === "err" ? "alert" : "status"}>{children}</div>;
}

export function Tabs<K extends string>({ value, onChange, items }:
  { value: K; onChange: (k: K) => void; items: readonly (readonly [K, string])[] }) {
  return (
    <nav className="tabs" role="tablist">
      {items.map(([k, l]) => (
        <button key={k} role="tab" aria-selected={value === k} className={value === k ? "on" : ""}
          onClick={() => onChange(k)}>{l}</button>
      ))}
    </nav>
  );
}

export function Modal({ title, onClose, children, wide }:
  { title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="modal" role="dialog" aria-modal="true" aria-label={title}
      onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="card" style={wide ? { maxWidth: 720 } : undefined}>
        <div className="row" style={{ marginBottom: 12 }}>
          <h2 style={{ flex: 1 }}>{title}</h2>
          <button className="btn ghost sm" onClick={onClose} aria-label="Fechar">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="stat">
      <span>{label}</span>
      <b>{value}</b>
      {hint && <small>{hint}</small>}
    </div>
  );
}
