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
    if (!email || !password) { setError("Enter your email and password."); return; }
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
      <h1 className="auth-h">Sign in</h1>
      <p className="auth-sub">Don&apos;t have an account? <Link href="/register">Sign up</Link></p>
      {error && <Alert kind="red">{error}</Alert>}
      <Field label="Email address" htmlFor="email"><input id="email" className="input" placeholder="Enter your email" type="email" autoComplete="username" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
      <Field label="Password" htmlFor="pw"><input id="pw" className="input" placeholder="Enter your password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
      <div className="auth-row">
        <button className="btn" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        <Link href="/claim">Already added by ZAMCOPS?</Link>
      </div>
      <div className="auth-or">or</div>
      <Link href="/open-account" className="btn ghost wide">ZAMCOPS member? Open your account with your IPI number</Link>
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
