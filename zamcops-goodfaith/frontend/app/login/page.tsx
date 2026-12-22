"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthFrame } from "@/components/AuthFrame";
import { Alert, Field } from "@/components/ui";
import { SessionProvider, useSession, type Step } from "@/lib/session";

function Form() {
  const { login, confirm } = useSession();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState<Step | null>(null);
  const [code, setCode] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!email || !password) { setError("Enter your email and password."); return; }
    setBusy(true);
    setError("");
    try {
      const next = await login(email, password);
      if (next) { setStep(next); setCode(""); } else router.replace("/home");
    } catch (err) {
      setError(err instanceof Error && err.message !== "Bad Request" ? err.message : "Email or password is incorrect.");
    } finally {
      setBusy(false);
    }
  }
  async function finish(e: React.FormEvent) {
    e.preventDefault();
    if (!step) return;
    setBusy(true); setError("");
    try { await confirm(step, code); router.replace("/home"); }
    catch (err) {
      setError(err instanceof Error ? err.message : "Could not check that code.");
      if (step.to === null) setStep(null); // an authenticator sign-in starts again after a wrong code
    } finally { setBusy(false); }
  }
  if (step) return (
    <form onSubmit={finish} noValidate>
      <h1 className="auth-h">{step.to === null ? "Enter your code" : "Check your email"}</h1>
      <p className="auth-sub">{step.to === null ? "Open your authenticator app and enter the 6-digit code." : <>This phone or computer is new to us. We sent a 6-digit code to <b>{step.to}</b>. We ask only once on each one you use.</>}</p>
      {error && <Alert kind="red">{error}</Alert>}
      <Field label={step.to === null ? "Authenticator or backup code" : "Code from the email"} htmlFor="sc"><input id="sc" className="input mono" inputMode={step.to === null ? "text" : "numeric"} autoComplete="one-time-code" autoFocus value={code} onChange={(e) => setCode(e.target.value)} required /></Field>
      <button className="btn wide" disabled={busy || code.trim().length < 6}>{busy ? "Checking…" : "Sign in"}</button>
      <div className="auth-or">or</div>
      <button type="button" className="btn ghost wide" disabled={busy} onClick={() => { setStep(null); setError(""); }}>Start again</button>
    </form>
  );
  return (
    <form onSubmit={submit} noValidate>
      <h1 className="auth-h">Sign in</h1>
      <p className="auth-sub">Don&apos;t have an account? <Link href="/register">Sign up</Link></p>
      {error && <Alert kind="red">{error}</Alert>}
      <Field label="Email address" htmlFor="email"><input id="email" className="input" placeholder="Enter your email" type="email" autoComplete="username" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
      <Field label="Password" htmlFor="pw"><input id="pw" className="input" placeholder="Enter your password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
      <div className="auth-row">
        <button className="btn" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        <Link href="/forgot">Forgot password?</Link>
      </div>
      <div className="auth-or">or</div>
      <Link href="/open-account" className="btn ghost wide">ZAMCOPS member? Open your account with your IPI number</Link>
      <p className="auth-sub"><Link href="/claim">Added by ZAMCOPS from a list?</Link></p>
    </form>
  );
}

export default function LoginPage() {
  return (
    <SessionProvider>
      <AuthFrame title="Your music, on the record."><Form /></AuthFrame>
    </SessionProvider>
  );
}
