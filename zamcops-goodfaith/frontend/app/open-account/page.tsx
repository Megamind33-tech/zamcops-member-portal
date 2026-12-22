"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AuthFrame } from "@/components/AuthFrame";
import { Alert, Field } from "@/components/ui";
import { post } from "@/lib/api";
import { SessionProvider, useSession } from "@/lib/session";

type Start = { method: "email"; to: string } | { method: "office" };

function Form() {
  const { adopt } = useSession();
  const router = useRouter();
  const invited = (useSearchParams().get("code") ?? "").slice(0, 40);
  const [code, setCode] = useState(invited);
  const [sent, setSent] = useState<Start | null>(null);
  const [f, setF] = useState({ otp: "", password: "", consent: false });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function start(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { setSent(await post<Start>("/open-account/", { code: code.trim() })); }
    catch (err) { setError(err instanceof Error ? err.message : "Could not check that number."); }
    finally { setBusy(false); }
  }
  async function finish(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      await post("/open-account/finish/", { code: code.trim(), otp: f.otp.trim(), password: f.password, consent: f.consent });
      await adopt();
      router.replace("/wipo");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not open the account."); }
    finally { setBusy(false); }
  }

  if (sent?.method === "office")
    return (
      <div>
        <h1 className="auth-h">We need to check it&apos;s you</h1>
        <p className="auth-sub">ZAMCOPS holds no email address for this number, so we cannot send you a code. Visit or call the ZAMCOPS office with your NRC. An officer will add your email to your record, then come back here and enter your number again.</p>
        <button className="btn ghost wide" onClick={() => { setSent(null); setCode(""); }}>Use a different number</button>
      </div>
    );

  if (sent?.method === "email")
    return (
      <form onSubmit={finish} noValidate>
        <h1 className="auth-h">Check your email</h1>
        <p className="auth-sub">Step 2 of 2. We sent a 6-digit code to <b>{sent.to}</b>, the address ZAMCOPS holds for you. It works for 15 minutes. You will sign in with this email address.</p>
        {error && <Alert kind="red">{error}</Alert>}
        <Field label="Code from the email" htmlFor="oo"><input id="oo" className="input mono" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={f.otp} onChange={(e) => setF({ ...f, otp: e.target.value.replace(/\D/g, "") })} required /></Field>
        <Field label="Choose a password" htmlFor="ow" hint="At least 12 characters"><input id="ow" className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>
        <label className="consent">
          <input type="checkbox" checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} />
          <span className="small">I agree to ZAMCOPS handling my personal data as set out in the privacy notice.</span>
        </label>
        <button className="btn wide" disabled={busy || f.otp.length !== 6 || f.password.length < 12 || !f.consent}>{busy ? "Opening…" : "Open my account"}</button>
        <div className="auth-or">or</div>
        <button type="button" className="btn ghost wide" disabled={busy} onClick={() => { setSent(null); setF({ otp: "", password: "", consent: false }); }}>Didn&apos;t get it? Send a new code</button>
      </form>
    );

  return (
    <form onSubmit={start} noValidate>
      <h1 className="auth-h">Open your account</h1>
      <p className="auth-sub">{invited ? "Step 1 of 2. Your number is filled in. Press the button and we email you a code." : "Already a ZAMCOPS member? Enter your IPI number. No IPI number? Use your WIPO ID instead."} Already opened it? <Link href="/login">Sign in</Link></p>
      {error && <Alert kind="red">{error}</Alert>}
      <Field label="IPI number or WIPO ID" htmlFor="oc" hint="e.g. 01382281056, or 133-10302-R / 133-10793-N from your ZAMCOPS letter">
        <input id="oc" className="input mono" autoComplete="off" value={code} onChange={(e) => setCode(e.target.value)} required />
      </Field>
      <button className="btn wide" disabled={busy || code.trim().length < 4}>{busy ? "Checking…" : "Send me a code"}</button>
      <p className="small muted">We email a code to the address ZAMCOPS holds for you, so only you can open the account.</p>
      <div className="auth-or">or</div>
      <Link href="/register" className="btn ghost wide">Not a ZAMCOPS member yet? Register</Link>
    </form>
  );
}
export default function OpenAccountPage() {
  return <SessionProvider><AuthFrame title="Your music, your account."><Suspense><Form /></Suspense></AuthFrame></SessionProvider>;
}
