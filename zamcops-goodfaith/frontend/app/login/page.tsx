"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthFrame } from "@/components/AuthFrame";
import { Alert, Field } from "@/components/ui";
import { SessionProvider, useSession } from "@/lib/session";

function Form() {
  const { login } = useSession();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(email, password);
      router.replace("/home");
    } catch (err) {
      setError(err instanceof Error && err.message !== "Bad Request" ? err.message : "Email or password is incorrect.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} noValidate>
      <h2 style={{ fontSize: 28, margin: "0 0 4px" }}>Sign in</h2>
      <p className="muted" style={{ marginTop: 0 }}>Use the email you registered with.</p>
      {error && <Alert kind="red">{error}</Alert>}
      <div style={{ height: 14 }} />
      <Field label="Email" htmlFor="email"><input id="email" className="input" type="email" autoComplete="username" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
      <Field label="Password" htmlFor="pw"><input id="pw" className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
      <button className="btn copper" style={{ width: "100%" }} disabled={busy || !email || !password}>{busy ? "Signing in…" : "Sign in"}</button>
      <p className="muted small" style={{ marginTop: 18 }}>New to ZAMCOPS? <Link href="/register"><b>Register as a member</b></Link></p>
      <p className="muted small" style={{ marginTop: 6 }}>Already added by ZAMCOPS? <Link href="/claim"><b>Claim your account</b></Link></p>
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
