"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, maskCpf, onlyDigits } from "@/lib/api";
import { MfaStep, startSession, type LoginResult } from "@/components/account";

export default function FirstAccessPage() {
  const router = useRouter();
  const [cpf, setCpf] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mfa, setMfa] = useState<LoginResult | null>(null);

  // Vindo do cadastro da landing: CPF (e, em desenvolvimento, o código) chegam no fragmento (#),
  // que não vai para o servidor nem para logs.
  useEffect(() => {
    const q = new URLSearchParams(window.location.hash.slice(1));
    if (q.get("cpf")) setCpf(maskCpf(q.get("cpf")!));
    if (q.get("code")) setCode(q.get("code")!);
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (password.length < 8) return setError("A senha precisa ter pelo menos 8 caracteres.");
    if (password !== confirm) return setError("As senhas não conferem.");
    setBusy(true);
    try {
      const s = await api<LoginResult>("/auth/activate", {
        method: "POST",
        body: JSON.stringify({ cpf: onlyDigits(cpf), code: onlyDigits(code), password }),
      });
      if (startSession(s)) router.replace("/");
      else setMfa(s);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível concluir.");
    } finally {
      setBusy(false);
    }
  }

  if (mfa) return <main className="auth"><MfaStep session={mfa} onDone={() => router.replace("/")} onCancel={() => setMfa(null)} /></main>;

  return (
    <main className="auth">
      <form className="box" onSubmit={submit}>
        <img className="logo" src="/assets/logo-blue.png" alt="Tavat" />
        <h1>Primeiro acesso</h1>
        <p className="sub">Digite o código de 6 dígitos que você recebeu por WhatsApp, e-mail ou do RH, e crie sua senha.</p>
        {error && <div className="alert err" role="alert">{error}</div>}
        <div className="field">
          <label htmlFor="cpf">CPF</label>
          <input id="cpf" className="input" inputMode="numeric" autoComplete="username" placeholder="000.000.000-00"
            value={cpf} onChange={(e) => setCpf(maskCpf(e.target.value))} required />
        </div>
        <div className="field">
          <label htmlFor="code">Código</label>
          <input id="code" className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
            value={code} onChange={(e) => setCode(onlyDigits(e.target.value))} required />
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
        <button className="btn full" disabled={busy}>{busy ? "Salvando…" : "Criar senha e entrar"}</button>
        <p className="alt"><a href="/login">Voltar para o login</a></p>
      </form>
    </main>
  );
}
