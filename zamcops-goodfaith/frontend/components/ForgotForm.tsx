"use client";
import Link from "next/link";
import { useState } from "react";
import { Alert, Field } from "@/components/ui";
import { post } from "@/lib/api";

/** A code by email, then a new password. Officers need a second code, held by a senior officer, and are not signed in by it: their authenticator app is still asked for. */
export function ForgotForm({ staff = false, onSignedIn }: { staff?: boolean; onSignedIn?: () => Promise<void> }) {
  const login = staff ? "/staff/login" : "/login";
  const [done, setDone] = useState(false);
  const [f, setF] = useState({ email: "", code: "", password: "" });
  const [sent, setSent] = useState(false);
  const [senior, setSenior] = useState<{ ticket: string; sent_to: string[] } | null>(null);
  const [again, setAgain] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const email = f.email.trim().toLowerCase();

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      if (!sent) { await post("/api/auth/forgot/", { email }); setSent(true); return; }
      if (staff && !senior) { setSenior(await post("/api/auth/forgot/ask/", { email, code: f.code })); setF({ ...f, code: "" }); return; }
      const r = await post<{ token?: string }>("/api/auth/forgot/finish/", senior ? { ticket: senior.ticket, code: f.code, password: f.password } : { email, code: f.code, password: f.password });
      if (!r.token) { setDone(true); return; }
      await onSignedIn?.();
    } catch (err) { setError(err instanceof Error ? err.message : "That did not work. Try again."); }
    finally { setBusy(false); }
  }
  const restart = () => { setSent(false); setSenior(null); setAgain(false); setError(""); setF({ ...f, code: "", password: "" }); };
  async function sendAgain() {
    if (!senior) return;
    setBusy(true); setError(""); setAgain(false);
    try { setSenior(await post("/api/auth/forgot/ask/", { ticket: senior.ticket })); setAgain(true); }
    catch (err) { setError(err instanceof Error ? err.message : "That did not work. Try again."); } finally { setBusy(false); }
  }
  if (done) return (
    <div className="stack">
      <h1 className="auth-h">Your new password is saved</h1>
      <p className="auth-sub">Sign in with it now. You will be asked for the code from your authenticator app, as usual.</p>
      <Link className="btn wide" href={login}>Sign in</Link>
    </div>
  );
  if (senior) return (
    <form onSubmit={submit} noValidate>
      <h1 className="auth-h">Ask a senior officer</h1>
      <p className="auth-sub">We emailed a different code to: <b>{senior.sent_to.join(", ")}</b>. Go to them or call them. Once they are sure it is you, they give you the code. It works for 60 minutes, so keep this page open.</p>
      {error && <Alert kind="red">{error}</Alert>}
      {again && <Alert kind="green">New codes are on their way. The earlier ones no longer work.</Alert>}
      <Field label="Code from the senior officer" htmlFor="sc"><input id="sc" className="input mono" inputMode="numeric" autoComplete="off" maxLength={6} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.replace(/\D/g, "") })} required /></Field>
      <Field label="Choose a new password" htmlFor="sw" hint="At least 12 characters"><input id="sw" className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>
      <button className="btn wide" disabled={busy || f.code.length !== 6 || f.password.length < 12}>{busy ? "Saving…" : "Save password"}</button>
      <div className="auth-or">or</div>
      <button type="button" className="btn ghost wide" disabled={busy} onClick={() => void sendAgain()}>Send them a new code</button>
      <button type="button" className="btn ghost wide" disabled={busy} onClick={restart}>Start again</button>
    </form>
  );
  if (sent) return (
    <form onSubmit={submit} noValidate>
      <h1 className="auth-h">Check your email</h1>
      <p className="auth-sub">If <b>{email}</b> has an account, we sent it a 6-digit code. It works for 15 minutes. {staff ? "Nothing arrived? If you never set up an authenticator app, ask a super administrator for a new password." : <>Nothing arrived? You may not have opened your account yet: <Link href="/open-account">open it here</Link>.</>}</p>
      {error && <Alert kind="red">{error}</Alert>}
      <Field label="Code from the email" htmlFor="fc"><input id="fc" className="input mono" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.replace(/\D/g, "") })} required /></Field>
      {!staff && <Field label="Choose a new password" htmlFor="fw" hint="At least 12 characters"><input id="fw" className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>}
      <button className="btn wide" disabled={busy || f.code.length !== 6 || (!staff && f.password.length < 12)}>{busy ? (staff ? "Checking…" : "Saving…") : staff ? "Continue" : "Save and sign in"}</button>
      <div className="auth-or">or</div>
      <button type="button" className="btn ghost wide" disabled={busy} onClick={restart}>Send a new code</button>
    </form>
  );
  return (
    <form onSubmit={submit} noValidate>
      <h1 className="auth-h">Forgot your password?</h1>
      <p className="auth-sub">Enter the email address you sign in with. {staff ? "You need two codes: one sent to you, and one sent to a senior officer who checks it is you." : "We send you a code, and you choose a new password."} <Link href={login}>Back to sign in</Link></p>
      {error && <Alert kind="red">{error}</Alert>}
      <Field label="Email address" htmlFor="fe"><input id="fe" className="input" type="email" autoComplete="username" inputMode="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
      <button className="btn wide" disabled={busy || !email.includes("@")}>{busy ? "Sending…" : "Send me a code"}</button>
    </form>
  );
}
