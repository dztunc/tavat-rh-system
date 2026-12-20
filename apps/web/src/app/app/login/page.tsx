"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError, maskCpf, onlyDigits } from "@/lib/api";
import { MfaStep, startSession, type LoginResult } from "@/components/account";

export default function LoginPage() {
  const router = useRouter();
  const [cpf, setCpf] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mfa, setMfa] = useState<LoginResult | null>(null);

  function go() {
    // Volta para onde a pessoa estava (ex.: a documentação), só para caminhos deste mesmo site.
    const next = new URLSearchParams(window.location.search).get("next") ?? "";
    if (/^\/(?!\/)[^\\]*$/.test(next)) window.location.assign(next);
    else router.replace("/");
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const s = await api<LoginResult>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ cpf: onlyDigits(cpf), password }),
      });
      if (startSession(s)) go();
      else setMfa(s);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível entrar.");
    } finally {
      setBusy(false);
    }
  }

  if (mfa) return <main className="auth"><MfaStep session={mfa} onDone={go} onCancel={() => setMfa(null)} /></main>;

  return (
    <main className="auth">
      <form className="box" onSubmit={submit}>
        <img className="logo" src="/assets/logo-blue.png" alt="Tavat" />
        <h1>Entrar</h1>
        <p className="sub">Use seu CPF e sua senha.</p>
        {error && <div className="alert err" role="alert">{error}</div>}
        <div className="field">
          <label htmlFor="cpf">CPF</label>
          <input id="cpf" className="input" inputMode="numeric" autoComplete="username" placeholder="000.000.000-00"
            value={cpf} onChange={(e) => setCpf(maskCpf(e.target.value))} required />
        </div>
        <div className="field">
          <label htmlFor="pw">Senha</label>
          <input id="pw" className="input" type="password" autoComplete="current-password"
            value={password} onChange={(e) => setPassword(e.target.value)} required />
        </div>
        <button className="btn full" disabled={busy || onlyDigits(cpf).length !== 11 || !password}>
          {busy ? "Entrando…" : "Entrar"}
        </button>
        <p className="alt">
          <a href="/esqueci-senha">Esqueci a senha</a> · <a href="/primeiro-acesso">Primeiro acesso com código</a>
        </p>
        <p className="alt small"><a href="/termos">Termos de uso</a> · <a href="/privacidade">Privacidade</a></p>
      </form>
    </main>
  );
}
