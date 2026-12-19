"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert, Field, Loading } from "@/components/ui";
import { post } from "@/lib/api";
import { StaffProvider, useStaff } from "@/lib/staff";

function Body() {
  const { me, loading, denied, refresh } = useStaff();
  const router = useRouter();
  const [setup, setSetup] = useState<{ secret: string; qr_code: string } | null>(null);
  const [code, setCode] = useState("");
  const [backup, setBackup] = useState<string[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { if (!loading && !me && !denied) router.replace("/staff/login"); }, [loading, me, denied, router]);
  if (loading || !me) return <div className="public"><Loading /></div>;

  async function begin() { setErr(""); try { setSetup(await post("/api/auth/2fa/setup/")); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } }
  async function confirm(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try { const r = await post<{ backup_codes: string[] }>("/api/auth/2fa/confirm/", { code }); setBackup(r.backup_codes); await refresh(); } catch (x) { setErr(x instanceof Error ? x.message : "Failed"); }
  }
  return (
    <div className="public">
      <div className="eyebrow">ZAMCOPS staff</div>
      <h1>Two-factor sign-in</h1>
      {backup ? (
        <>
          <Alert kind="green"><b>Two-factor is on.</b> Save these backup codes somewhere safe. Each works once if you lose your phone. They will not be shown again.</Alert>
          <pre className="card num" style={{ fontSize: 16, lineHeight: 1.9 }}>{backup.join("\n")}</pre>
          <button className="btn copper" onClick={() => router.replace("/staff")}>Continue to the console</button>
        </>
      ) : me.two_factor ? (
        <><Alert kind="green">Two-factor sign-in is on for your account.</Alert><button className="btn" onClick={() => router.replace("/staff")}>Back to the console</button></>
      ) : (
        <>
          <p>Staff accounts must use an authenticator app before they can open the console.</p>
          {err && <Alert kind="red">{err}</Alert>}
          {!setup ? <button className="btn copper" onClick={begin}>Set up two-factor</button> : (
            <form onSubmit={confirm} className="card">
              <p style={{ marginTop: 0 }}>Scan this with Google Authenticator, Microsoft Authenticator or similar.</p>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={setup.qr_code} alt="Authenticator QR code" width={200} height={200} />
              <p className="small muted">Can&apos;t scan? Enter this key: <b className="num">{setup.secret}</b></p>
              <Field label="6-digit code" htmlFor="c"><input id="c" className="input" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
              <button className="btn copper" disabled={code.length < 6}>Turn on</button>
            </form>
          )}
        </>
      )}
    </div>
  );
}
export default function Security() { return <StaffProvider><Body /></StaffProvider>; }
