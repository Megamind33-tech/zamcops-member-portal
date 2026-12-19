"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthFrame } from "@/components/AuthFrame";
import { Alert, Field } from "@/components/ui";
import { download, post } from "@/lib/api";
import { SessionProvider, useSession } from "@/lib/session";

function Form() {
  const { adopt } = useSession();
  const router = useRouter();
  const [f, setF] = useState({ email: "", phone: "", password: "", consent: false });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const r = await post<{ token: string }>("/claim-account/", { email: f.email.trim().toLowerCase(), phone: f.phone, password: f.password, consent: f.consent });
      await adopt(r.token);
      await download("/me/application.pdf", "ZAMCOPS-application-form.pdf").catch(() => {});
      router.replace("/membership");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not claim the account."); }
    finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} noValidate>
      <h2 style={{ fontSize: 28, margin: "0 0 4px" }}>Claim your account</h2>
      <p className="muted" style={{ marginTop: 0 }}>ZAMCOPS has already added you and your works. Confirm the email and mobile number we hold, and choose a password.</p>
      {error && <Alert kind="red">{error}</Alert>}
      <div style={{ height: 14 }} />
      <Field label="Email" htmlFor="ce"><input id="ce" className="input" type="email" inputMode="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
      <Field label="Mobile number" htmlFor="cp"><input id="cp" className="input" type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} required /></Field>
      <Field label="Choose a password" htmlFor="cw" hint="At least 12 characters"><input id="cw" className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>
      <label className="row" style={{ gap: 10, alignItems: "flex-start", margin: "6px 0 14px" }}>
        <input type="checkbox" style={{ width: 22, height: 22, marginTop: 2 }} checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} />
        <span className="small">I agree to ZAMCOPS handling my personal data as set out in the privacy notice.</span>
      </label>
      <button className="btn copper" style={{ width: "100%" }} disabled={busy || !f.email || !f.phone || f.password.length < 12 || !f.consent}>{busy ? "Checking…" : "Claim account"}</button>
      <p className="muted small" style={{ marginTop: 18 }}>Not on the list? <Link href="/register"><b>Register as a new member</b></Link> · <Link href="/login">Sign in</Link></p>
    </form>
  );
}
export default function ClaimPage() {
  return <SessionProvider><AuthFrame title="Welcome back to ZAMCOPS."><Form /></AuthFrame></SessionProvider>;
}
