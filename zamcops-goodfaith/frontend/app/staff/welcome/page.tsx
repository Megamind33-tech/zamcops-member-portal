"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AuthFrame } from "@/components/AuthFrame";
import { Alert, Field, Loading } from "@/components/ui";
import { post } from "@/lib/api";

/** Where the emailed invitation leads. The key is after the # in the address, so it never reaches a server log. */
export default function StaffWelcome() {
  const router = useRouter();
  const [who, setWho] = useState<{ name: string; email: string } | null>(null);
  const [closed, setClosed] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const accept = <T,>(body: object) => post<T>("/api/auth/staff-invite/", { invite: window.location.hash.slice(1), ...body });

  useEffect(() => {
    accept<{ name: string; email: string }>({}).then(setWho).catch((e) => setClosed(e instanceof Error ? e.message : "Could not open the invitation. Try again."));
  }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { await accept({ password }); router.replace("/staff/security"); }
    catch (err) { setError(err instanceof Error ? err.message : "Could not save your password. Try again."); setBusy(false); }
  }
  return (
    <AuthFrame title="Review with care." kicker="Staff console" facts={false} home="/staff/login" blurb="Applications, works, ISWC requests and payments. Everything you do here is recorded in the audit log.">
      {closed ? (
        <div className="stack">
          <h1 className="auth-h">This invitation cannot be used</h1>
          <p className="auth-sub">{closed}</p>
          <Link className="btn wide" href="/staff/login">Go to staff sign in</Link>
        </div>
      ) : !who ? <Loading /> : (
        <form onSubmit={save} noValidate>
          <h1 className="auth-h">Welcome, {who.name}</h1>
          <p className="auth-sub">Choose a password for <b>{who.email}</b>. Next, you set up an authenticator app on your phone.</p>
          {error && <Alert kind="red">{error}</Alert>}
          <input type="hidden" name="username" autoComplete="username" value={who.email} readOnly />
          <Field label="Choose a password" htmlFor="wp" hint="At least 12 characters"><input id="wp" className="input" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
          <button className="btn wide" disabled={busy || password.length < 12}>{busy ? "Saving…" : "Save password"}</button>
        </form>
      )}
    </AuthFrame>
  );
}
