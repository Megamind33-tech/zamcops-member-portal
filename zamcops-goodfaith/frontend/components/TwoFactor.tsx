"use client";
import { useState } from "react";
import { post } from "@/lib/api";
import { Alert, Field } from "./ui";

/** Scan or type the key, then prove it works. Used by officers, who must, and by members, who may. */
export function TwoFactorSetup({ onDone }: { onDone: (backup: string[]) => void }) {
  const [setup, setSetup] = useState<{ secret: string; qr_code: string; provisioning_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function begin() { setErr(""); try { setSetup(await post("/api/auth/2fa/setup/")); } catch (e) { setErr(e instanceof Error ? e.message : "Could not start. Try again."); } }
  async function confirm(e: React.FormEvent) {
    e.preventDefault(); setErr(""); setBusy(true);
    try { onDone((await post<{ backup_codes: string[] }>("/api/auth/2fa/confirm/", { code })).backup_codes); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not turn it on. Try again."); setBusy(false); }
  }
  return (
    <>
      {err && <Alert kind="red">{err}</Alert>}
      {!setup ? <div><button type="button" className="btn" onClick={begin}>Set up two-factor</button></div> : (
        <form onSubmit={confirm}>
          <p>Scan this with Google Authenticator, Microsoft Authenticator or similar.</p>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className="qr" src={setup.qr_code} alt="Authenticator QR code" width={200} height={200} />
          <p><a className="btn small ghost" href={setup.provisioning_uri}>App on this phone? Open it</a></p>
          <p className="small muted">Can&apos;t scan? Enter this key: <b className="num">{setup.secret}</b></p>
          <Field label="6-digit code" htmlFor="c"><input id="c" className="input" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
          <button className="btn" disabled={busy || code.length < 6}>{busy ? "Turning on…" : "Turn on"}</button>
        </form>
      )}
    </>
  );
}

export function BackupCodes({ codes }: { codes: string[] }) {
  return (
    <>
      <Alert kind="green">Save these somewhere safe. Each works once if you lose your phone. They will not be shown again.</Alert>
      <pre className="num codes">{codes.join("\n")}</pre>
    </>
  );
}

/** For members it is their choice: recommended, and they can turn it off again. */
export function MemberTwoFactor({ on, refresh }: { on: boolean; refresh: () => Promise<unknown> }) {
  const [backup, setBackup] = useState<string[] | null>(null);
  const [off, setOff] = useState(false);
  const [f, setF] = useState({ password: "", code: "" });
  const [err, setErr] = useState("");
  async function turnOff(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try { await post("/api/auth/2fa/disable/", f); setOff(false); setF({ password: "", code: "" }); await refresh(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not turn it off. Try again."); }
  }
  if (backup) return <><BackupCodes codes={backup} /><div><button className="btn" onClick={() => { setBackup(null); void refresh(); }}>I have saved them</button></div></>;
  if (!on) return <><p className="muted">Protects your royalties even if someone learns your password. You need a free app such as Google Authenticator. No app? You can leave this off: we email you a code when you sign in on a new phone or computer.</p><TwoFactorSetup onDone={setBackup} /></>;
  if (!off) return <><p className="muted">Each time you sign in, we ask for the code in your authenticator app.</p><div><button className="btn small ghost" onClick={() => setOff(true)}>Turn off</button></div></>;
  return (
    <form onSubmit={turnOff}>
      {err && <Alert kind="red">{err}</Alert>}
      <Field label="Your password" htmlFor="tp"><input id="tp" className="input" type="password" autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
      <Field label="Authenticator or backup code" htmlFor="tc"><input id="tc" className="input" autoComplete="one-time-code" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} /></Field>
      <div className="row"><button className="btn danger" disabled={!f.password || !f.code}>Turn off two-factor</button><button type="button" className="btn ghost" onClick={() => setOff(false)}>Keep it on</button></div>
    </form>
  );
}
