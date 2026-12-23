"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { PublicFrame } from "@/components/PublicFrame";
import { BackupCodes, TwoFactorSetup } from "@/components/TwoFactor";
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
  const [backup, setBackup] = useState<string[] | null>(null);
  useEffect(() => { if (!loading && !me && !denied) router.replace("/staff/login"); }, [loading, me, denied, router]);
  if (loading || !me) return <div className="public"><Loading /></div>;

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
              <BackupCodes codes={backup} />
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
              <TwoFactorSetup onDone={(codes) => { setBackup(codes); void refresh(); }} />
            </>
          )}
        </section>
        {me.two_factor && !backup && <MyDetails />}
      </div>
    </PublicFrame>
  );
}
export default function Security() { return <StaffProvider><Body /></StaffProvider>; }
