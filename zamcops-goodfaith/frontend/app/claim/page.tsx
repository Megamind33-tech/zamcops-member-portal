"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthFrame } from "@/components/AuthFrame";
import { Alert, Field } from "@/components/ui";
import { post } from "@/lib/api";
import { SessionProvider, useSession } from "@/lib/session";

function Form() {
  const { adopt } = useSession();
  const router = useRouter();
  const [f, setF] = useState({ email: "", phone: "", otp: "", password: "", consent: false });
  const [to, setTo] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    const who = { email: f.email.trim().toLowerCase(), phone: f.phone };
    try {
      if (!to) { setTo((await post<{ to: string }>("/claim-account/", who)).to); return; }
      await post("/claim-account/", { ...who, otp: f.otp, password: f.password, consent: f.consent });
      await adopt();
      router.replace("/membership");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not claim the account."); }
    finally { setBusy(false); }
  }
  if (to) return (
    <form onSubmit={submit} noValidate>
      <h1 className="auth-h">Check your email</h1>
      <p className="auth-sub">Step 2 of 2. We sent a 6-digit code to <b>{to}</b>. It works for 15 minutes.</p>
      {error && <Alert kind="red">{error}</Alert>}
      <Field label="Code from the email" htmlFor="co"><input id="co" className="input mono" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={f.otp} onChange={(e) => setF({ ...f, otp: e.target.value.replace(/\D/g, "") })} required /></Field>
      <Field label="Choose a password" htmlFor="cw" hint="At least 12 characters"><input id="cw" className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>
      <label className="consent">
        <input type="checkbox" checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} />
        <span className="small">I agree to ZAMCOPS handling my personal data as set out in the privacy notice.</span>
      </label>
      <button className="btn wide" disabled={busy || f.otp.length !== 6 || f.password.length < 12 || !f.consent}>{busy ? "Opening…" : "Open my account"}</button>
      <div className="auth-or">or</div>
      <button type="button" className="btn ghost wide" disabled={busy} onClick={() => { setTo(""); setError(""); setF({ ...f, otp: "", password: "", consent: false }); }}>Didn&apos;t get it? Send a new code</button>
    </form>
  );
  return (
    <form onSubmit={submit} noValidate>
      <h1 className="auth-h">Claim your account</h1>
      <p className="auth-sub">ZAMCOPS has already added you and your works. Enter the email and mobile number we hold, and we email you a code. Already claimed? <Link href="/login">Sign in</Link></p>
      {error && <Alert kind="red">{error}</Alert>}
      <Field label="Email" htmlFor="ce"><input id="ce" className="input" type="email" inputMode="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
      <Field label="Mobile number" htmlFor="cp"><input id="cp" className="input" type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} required /></Field>
      <button className="btn wide" disabled={busy || !f.email || !f.phone}>{busy ? "Checking…" : "Send me a code"}</button>
      <div className="auth-or">or</div>
      <Link href="/register" className="btn ghost wide">Not on the list? Register as a new member</Link>
    </form>
  );
}
export default function ClaimPage() {
  return <SessionProvider><AuthFrame title="Welcome back to ZAMCOPS."><Form /></AuthFrame></SessionProvider>;
}
