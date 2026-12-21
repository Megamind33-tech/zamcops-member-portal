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
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (!loading && !me && !denied) router.replace("/staff/login"); }, [loading, me, denied, router]);
  if (loading || !me) return <div className="public"><Loading /></div>;

  async function begin() { setErr(""); try { setSetup(await post("/api/auth/2fa/setup/")); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } }
  async function confirm(e: React.FormEvent) {
    e.preventDefault(); setErr(""); setBusy(true);
    try { const r = await post<{ backup_codes: string[] }>("/api/auth/2fa/confirm/", { code }); setBackup(r.backup_codes); await refresh(); } catch (x) { setErr(x instanceof Error ? x.message : "Failed"); } finally { setBusy(false); }
  }
  return (
    <div style={{ minHeight: "100vh", background: "var(--night)", display: "grid", placeItems: "start center", padding: "40px 16px" }}>
      <div className="phones" data-theme="dark" style={{ width: "100%", maxWidth: 520 }}>
        <section className="phone">
          <div className="st-card">
            <div className="row"><b>ZAMCOPS staff console</b></div>
            <div className="fig" style={{ fontSize: 28 }}>{backup || me.two_factor ? "Two-factor is on" : "Two-factor sign-in"}</div>
            <div className="s">{backup ? "Save your backup codes before you leave this page." : me.two_factor ? "Your account is protected by an authenticator app." : "Staff accounts must use an authenticator app before they can open the console."}</div>
          </div>
        </section>
        <section className="phone">
          {backup ? (
            <>
              <div className="pf-head"><h2>Backup codes</h2></div>
              <Alert kind="green">Save these somewhere safe. Each works once if you lose your phone. They will not be shown again.</Alert>
              <pre className="num" style={{ background: "rgba(255,255,255,.05)", padding: 12, borderRadius: 8, fontSize: 16, lineHeight: 1.9 }}>{backup.join("\n")}</pre>
              <button className="btn" onClick={() => router.replace("/staff")}>Continue to the console</button>
            </>
          ) : me.two_factor ? (
            <>
              <div className="pf-head"><h2>Console access</h2></div>
              <button className="btn" onClick={() => router.replace("/staff")}>Back to the console</button>
            </>
          ) : (
            <>
              <div className="pf-head"><h2>Set up</h2></div>
              {err && <Alert kind="red">{err}</Alert>}
              {!setup ? <button className="btn" onClick={begin}>Set up two-factor</button> : (
                <form onSubmit={confirm}>
                  <p style={{ marginTop: 0 }}>Scan this with Google Authenticator, Microsoft Authenticator or similar.</p>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={setup.qr_code} alt="Authenticator QR code" width={200} height={200} style={{ background: "#fff", borderRadius: 8, padding: 6 }} />
                  <p className="small muted">Can&apos;t scan? Enter this key: <b className="num">{setup.secret}</b></p>
                  <Field label="6-digit code" htmlFor="c"><input id="c" className="input" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
                  <button className="btn" disabled={busy || code.length < 6}>{busy ? "Turning on…" : "Turn on"}</button>
                </form>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
export default function Security() { return <StaffProvider><Body /></StaffProvider>; }
