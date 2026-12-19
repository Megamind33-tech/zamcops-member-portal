"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert, Field } from "@/components/ui";
import { post, tokenStore } from "@/lib/api";

export default function StaffLogin() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function go(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      if (!pending) {
        const r = await post<{ token?: string; pending_token?: string; requires_2fa?: boolean }>("/api/auth/login/", { username: email.trim().toLowerCase(), password });
        if (r.requires_2fa && r.pending_token) { setPending(r.pending_token); return; }
        if (r.token) { tokenStore.set(r.token); router.replace("/staff"); }
      } else {
        const r = await post<{ token: string }>("/api/auth/2fa/verify/", { pending_token: pending, code });
        tokenStore.set(r.token); router.replace("/staff");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
      if (pending && /expired/i.test(String(err))) setPending(null);
    } finally { setBusy(false); }
  }
  return (
    <div className="auth">
      <aside className="auth-art"><div><div className="serif" style={{ fontSize: 24, letterSpacing: ".05em" }}>ZAMCOPS</div><div className="eyebrow" style={{ color: "var(--on-night-2)", marginTop: 4 }}>Staff console</div><h1>Review with care.</h1><p className="long">Applications, works, ISWC requests and payments. Everything you do here is recorded in the audit log.</p></div></aside>
      <section className="auth-form">
        <form onSubmit={go} noValidate>
          <h2 style={{ fontSize: 28, margin: "0 0 4px" }}>Staff sign in</h2>
          <p className="muted" style={{ marginTop: 0 }}>{pending ? "Enter the 6-digit code from your authenticator app, or a backup code." : "Officer accounts need two-factor sign-in."}</p>
          {error && <Alert kind="red">{error}</Alert>}
          <div style={{ height: 14 }} />
          {!pending ? (<>
            <Field label="Email" htmlFor="e"><input id="e" className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
            <Field label="Password" htmlFor="p"><input id="p" className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          </>) : (
            <Field label="Authenticator code" htmlFor="c"><input id="c" className="input" inputMode="numeric" autoComplete="one-time-code" autoFocus value={code} onChange={(e) => setCode(e.target.value)} /></Field>
          )}
          <button className="btn copper" style={{ width: "100%" }} disabled={busy || (!pending ? !email || !password : !code)}>{busy ? "Checking…" : pending ? "Verify" : "Continue"}</button>
        </form>
      </section>
    </div>
  );
}
