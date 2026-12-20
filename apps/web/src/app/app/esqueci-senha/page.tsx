"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError, maskCpf, onlyDigits } from "@/lib/api";
import { MfaStep, startSession, type LoginResult } from "@/components/account";

/* Esqueci a senha: 1) CPF → código por WhatsApp ou e-mail (vale 1 hora); 2) código + senha nova. */
export default function ForgotPage() {
  const router = useRouter();
  const [step, setStep] = useState<"cpf" | "code">("cpf");
  const [cpf, setCpf] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [info, setInfo] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mfa, setMfa] = useState<LoginResult | null>(null);

  async function ask(e?: React.FormEvent) {
    e?.preventDefault();
    setError("");
    setBusy(true);
    try {
      const r = await api<{ message: string; sent_to?: string | null; dev_code?: string }>("/auth/forgot", {
        method: "POST", body: JSON.stringify({ cpf: onlyDigits(cpf) }),
      });
      setInfo(r.sent_to ? `Enviamos um código para ${r.sent_to}. Ele vale por 1 hora.` : r.message);
      if (r.dev_code) setCode(r.dev_code);      // só em desenvolvimento
      setStep("code");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível enviar o código.");
    } finally {
      setBusy(false);
    }
  }

  async function reset(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (password.length < 8) return setError("A senha precisa ter pelo menos 8 caracteres.");
    if (password !== confirm) return setError("As senhas não conferem.");
    setBusy(true);
    try {
      const s = await api<LoginResult>("/auth/activate", {
        method: "POST", body: JSON.stringify({ cpf: onlyDigits(cpf), code: onlyDigits(code), password }),
      });
      if (startSession(s)) router.replace("/");
      else setMfa(s);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível trocar a senha.");
    } finally {
      setBusy(false);
    }
  }

  if (mfa) return <main className="auth"><MfaStep session={mfa} onDone={() => router.replace("/")} onCancel={() => setMfa(null)} /></main>;

  return (
    <main className="auth">
      {step === "cpf" ? (
        <form className="box" onSubmit={ask}>
          <img className="logo" src="/assets/logo-blue.png" alt="Tavat" />
          <h1>Esqueci a senha</h1>
          <p className="sub">Informe seu CPF. Mandamos um código para o celular (WhatsApp) ou e-mail cadastrado.</p>
          {error && <div className="alert err" role="alert">{error}</div>}
          <div className="field">
            <label htmlFor="cpf">CPF</label>
            <input id="cpf" className="input" inputMode="numeric" autoComplete="username" placeholder="000.000.000-00"
              value={cpf} onChange={(e) => setCpf(maskCpf(e.target.value))} required autoFocus />
          </div>
          <button className="btn full" disabled={busy || onlyDigits(cpf).length !== 11}>{busy ? "Enviando…" : "Enviar código"}</button>
          <p className="alt"><a href="#" onClick={(e) => { e.preventDefault(); setStep("code"); }}>Já tenho o código</a></p>
          <p className="alt">Sem celular ou e-mail cadastrado? Peça ao RH um código de acesso.</p>
          <p className="alt"><a href="/login">Voltar para o login</a></p>
        </form>
      ) : (
        <form className="box" onSubmit={reset}>
          <img className="logo" src="/assets/logo-blue.png" alt="Tavat" />
          <h1>Criar senha nova</h1>
          {info && <div className="alert info" role="status">{info}</div>}
          {error && <div className="alert err" role="alert">{error}</div>}
          <div className="field">
            <label htmlFor="cpf2">CPF</label>
            <input id="cpf2" className="input" inputMode="numeric" autoComplete="username" placeholder="000.000.000-00"
              value={cpf} onChange={(e) => setCpf(maskCpf(e.target.value))} required />
          </div>
          <div className="field">
            <label htmlFor="code">Código</label>
            <input id="code" className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
              value={code} onChange={(e) => setCode(onlyDigits(e.target.value))} required autoFocus />
          </div>
          <div className="field">
            <label htmlFor="pw">Nova senha</label>
            <input id="pw" className="input" type="password" autoComplete="new-password" minLength={8}
              value={password} onChange={(e) => setPassword(e.target.value)} required />
          </div>
          <div className="field">
            <label htmlFor="pw2">Repita a senha</label>
            <input id="pw2" className="input" type="password" autoComplete="new-password"
              value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
          </div>
          <button className="btn full" disabled={busy || code.length !== 6 || onlyDigits(cpf).length !== 11}>{busy ? "Salvando…" : "Trocar senha e entrar"}</button>
          <p className="alt">Não chegou? <a href="#" onClick={(e) => { e.preventDefault(); if (onlyDigits(cpf).length === 11) ask(); else setStep("cpf"); }}>Enviar de novo</a> · <a href="/login">Voltar</a></p>
        </form>
      )}
    </main>
  );
}
