"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { PublicFrame } from "@/components/PublicFrame";
import { Alert, Field, Loading } from "@/components/ui";
import { patch, post } from "@/lib/api";
import { StaffProvider, useStaff } from "@/lib/staff";

/** The officer's own name, as colleagues see it, and their password. */
function MyDetails() {
  const { me, refresh, logout } = useStaff();
  const router = useRouter();
  const [name, setName] = useState(me && !me.name.includes("@") ? me.name : "");
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [msg, setMsg] = useState<{ kind: "red" | "green"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<void>) => { setBusy(true); setMsg(null); try { await fn(); } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not save. Try again." }); } finally { setBusy(false); } };
  return (
    <>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <section className="panel">
        <div className="panel-head"><h2>Your name</h2></div>
        <form onSubmit={(e) => { e.preventDefault(); void run(async () => { await patch("/staff/me/", { name }); await refresh(); setMsg({ kind: "green", text: "Your name is saved." }); }); }}>
          <Field label="Full name" htmlFor="n" hint={`Colleagues see this instead of ${me?.email}`}><input id="n" className="input" autoComplete="name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <button className="btn" disabled={busy || name.trim().length < 2 || name.trim() === me?.name}>Save name</button>
        </form>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Password</h2></div>
        <form onSubmit={(e) => { e.preventDefault(); void run(async () => { await post("/api/auth/password/", pw); await logout(); router.replace("/staff/login"); }); }}>
          <Field label="Current password" htmlFor="op"><input id="op" className="input" type="password" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
          <Field label="New password" htmlFor="np" hint="At least 12 characters. You sign in again afterwards."><input id="np" className="input" type="password" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
          <button className="btn" disabled={busy || !pw.current_password || pw.new_password.length < 12}>Change password</button>
        </form>
      </section>
    </>
  );
}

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
    <PublicFrame home="/staff" nav={false}>
      <div className="page">
        <section className="panel">
          <div className="top">
            <div className="row"><b>ZAMCOPS staff console</b></div>
            <h1 className="fig">{backup ? "Two-factor is on" : me.two_factor ? "My account" : "Two-factor sign-in"}</h1>
            <div className="s">{backup ? "Save your backup codes before you leave this page." : me.two_factor ? `${me.email}. Protected by an authenticator app.` : "Staff accounts must use an authenticator app before they can open the console."}</div>
          </div>
        </section>
        <section className="panel">
          {backup ? (
            <>
              <div className="panel-head"><h2>Backup codes</h2></div>
              <Alert kind="green">Save these somewhere safe. Each works once if you lose your phone. They will not be shown again.</Alert>
              <pre className="num codes">{backup.join("\n")}</pre>
              <button className="btn" onClick={() => router.replace("/staff")}>Continue to the console</button>
            </>
          ) : me.two_factor ? (
            <>
              <div className="panel-head"><h2>Console access</h2></div>
              <button className="btn" onClick={() => router.replace("/staff")}>Back to the console</button>
            </>
          ) : (
            <>
              <div className="panel-head"><h2>Set up</h2></div>
              {err && <Alert kind="red">{err}</Alert>}
              {!setup ? <button className="btn" onClick={begin}>Set up two-factor</button> : (
                <form onSubmit={confirm}>
                  <p>Scan this with Google Authenticator, Microsoft Authenticator or similar.</p>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img className="qr" src={setup.qr_code} alt="Authenticator QR code" width={200} height={200} />
                  <p className="small muted">Can&apos;t scan? Enter this key: <b className="num">{setup.secret}</b></p>
                  <Field label="6-digit code" htmlFor="c"><input id="c" className="input" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
                  <button className="btn" disabled={busy || code.length < 6}>{busy ? "Turning on…" : "Turn on"}</button>
                </form>
              )}
            </>
          )}
        </section>
        {me.two_factor && !backup && <MyDetails />}
      </div>
    </PublicFrame>
  );
}
export default function Security() { return <StaffProvider><Body /></StaffProvider>; }
