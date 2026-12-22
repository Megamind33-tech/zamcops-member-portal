"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthFrame } from "@/components/AuthFrame";
import { Alert, Field } from "@/components/ui";
import { post } from "@/lib/api";

export default function StaffLogin() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function go(e: React.FormEvent) {
    e.preventDefault();
    if (pending ? !code : !email || !password) { setError(pending ? "Enter the 6-digit code from your authenticator app." : "Enter your email and password."); return; }
    setBusy(true); setError("");
    try {
      if (!pending) {
        const r = await post<{ token?: string; pending_token?: string; requires_2fa?: boolean; requires_code?: boolean }>("/api/auth/login/", { username: email.trim().toLowerCase(), password });
        if (r.requires_2fa && r.pending_token) { setPending(r.pending_token); return; }
        if (r.requires_code) { setError("This is a member account. Sign in on the member sign-in page."); return; }
        if (r.token) router.replace("/staff");
      } else {
        await post<{ token: string }>("/api/auth/2fa/verify/", { pending_token: pending, code });
        router.replace("/staff");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
      if (pending && /expired/i.test(String(err))) setPending(null);
    } finally { setBusy(false); }
  }
  return (
    <AuthFrame title="Review with care." kicker="Staff console" facts={false} home="/staff/login" blurb="Applications, works, ISWC requests and payments. Everything you do here is recorded in the audit log.">
        <form onSubmit={go} noValidate>
          <h1 className="auth-h">Staff sign in</h1>
          <p className="auth-sub">{pending ? "Enter the 6-digit code from your authenticator app, or a backup code." : "Officer accounts need two-factor sign-in."}</p>
          {error && <Alert kind="red">{error}</Alert>}
          {!pending ? (<>
            <Field label="Email" htmlFor="e"><input id="e" className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
            <Field label="Password" htmlFor="p"><input id="p" className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          </>) : (
            <Field label="Authenticator code" htmlFor="c"><input id="c" className="input" inputMode="numeric" autoComplete="one-time-code" autoFocus value={code} onChange={(e) => setCode(e.target.value)} /></Field>
          )}
          <div className="auth-row">
            <button className="btn" disabled={busy}>{busy ? "Checking…" : pending ? "Verify" : "Continue"}</button>
            {!pending && <Link href="/staff/forgot">Forgot password?</Link>}
          </div>
        </form>
    </AuthFrame>
  );
}
