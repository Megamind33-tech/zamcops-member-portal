"use client";
import { useState } from "react";
import { PublicFrame } from "@/components/PublicFrame";
import { Alert } from "@/components/ui";
import { post } from "@/lib/api";

export default function Unsubscribe() {
  const [out, setOut] = useState(false); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const set = async (undo: boolean) => {
    setBusy(true); setErr("");
    try { setOut((await post<{ unsubscribed: boolean }>("/unsubscribe/", { t: new URLSearchParams(window.location.search).get("t") ?? "", undo: undo ? "1" : "" })).unsubscribed); }
    catch (x) { setErr(x instanceof Error ? x.message : "That did not work. Try again."); } finally { setBusy(false); }
  };
  return (
    <PublicFrame>
      <section className="panel">
        <h1>{out ? "You will not get these emails" : "Stop emails from ZAMCOPS"}</h1>
        <p>{out ? "ZAMCOPS will not send you news and notices by email." : "This stops news and notices sent to members."} You still get the codes you ask for when you open or link your account.</p>
        {err && <Alert kind="red">{err}</Alert>}
        <div className="row"><button className={out ? "btn ghost" : "btn"} disabled={busy} onClick={() => void set(out)}>{busy ? "One moment…" : out ? "Get them again" : "Stop these emails"}</button></div>
      </section>
    </PublicFrame>
  );
}
