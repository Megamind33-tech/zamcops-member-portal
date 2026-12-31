"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert, Field, Loading, LoadError } from "@/components/ui";
import { post } from "@/lib/api";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Payment } from "@/lib/types";

const NETWORKS = [{ v: "airtel", label: "Airtel", ends: "7" }, { v: "mtn", label: "MTN", ends: "6" }, { v: "zamtel", label: "Zamtel", ends: "5" }];
const local = (phone: string) => { const n = phone.replace(/\D/g, ""); return n.startsWith("260") ? `0${n.slice(3)}` : n; };
/** 097 and 077 are Airtel, 096 and 076 MTN, 095 and 075 Zamtel. A first guess only: the member can change it. */
const guess = (phone: string) => (/^0[79]\d/.test(local(phone)) ? NETWORKS.find((n) => n.ends === local(phone)[2])?.v ?? "" : "");
const message = (x: unknown) => (x instanceof Error ? x.message : "That did not work. Try again.");

function Pay({ first, phone: known }: { first: Payment; phone: string }) {
  const router = useRouter();
  const [p, setP] = useState(first);
  const [phone, setPhone] = useState(known);
  const [picked, setPicked] = useState("");
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const network = picked || guess(phone);
  const { reference, status, waiting } = p;

  useEffect(() => { if (status === "SUCCEEDED") router.replace(`/payments?ref=${reference}`); }, [status, reference, router]);
  useEffect(() => {
    if (!waiting) return;
    const t = setInterval(() => { post<Payment>(`/payments/${reference}/verify/`).then(setP).catch(() => { /* a dropped connection: the next check tries again */ }); }, 5000);
    return () => clearInterval(t);
  }, [waiting, reference]);

  const run = async (fn: () => Promise<void>) => { setBusy(true); setErr(""); try { await fn(); } catch (x) { setErr(message(x)); } finally { setBusy(false); } };
  const send = (e: React.FormEvent) => { e.preventDefault(); void run(async () => setP(await post<Payment>(`/payments/${reference}/mobile-money/`, { phone, operator: network }))); };
  const move = (path: "retry" | "resend") => run(async () => { const n = await post<Payment>(`/payments/${reference}/${path}/`); if (n.reference === reference) setP(n); else router.replace(`/pay/${n.reference}`); });

  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>{p.purpose_label}</h1></div>
          <div className="fig num">{kwacha(p.amount, p.currency)}</div>
          <div className="s">{p.about || "Paid to ZAMCOPS"}</div>
        </div>
        {err && <Alert kind="red">{err}</Alert>}
      </section>
      <section className="panel" aria-live="polite">
        {waiting ? (
          <>
            <h2 className="panel-title">Approve it on your phone</h2>
            <p>A message is on its way to your phone. Enter your mobile money PIN there to pay. This page moves on by itself.</p>
            <p className="muted">No message? It can take a minute. You can leave this page: your payment is kept under Payments.</p>
            <Loading />
            <p className="small muted">Did the message not come, or did it fail on your phone? After 3 minutes you can send it again. Do not send it again if money has left your account.</p>
            <button className="btn ghost" disabled={busy} onClick={() => void move("resend")}>{busy ? "Checking…" : "Send the message again"}</button>
          </>
        ) : status === "PENDING" ? (
          <form onSubmit={send}>
            <h2 className="panel-title">Pay with mobile money</h2>
            <Field label="Mobile money number" htmlFor="mm"><input id="mm" className="input" type="tel" inputMode="tel" autoComplete="tel" required placeholder="0977 123 456" value={phone} onChange={(e) => setPhone(e.target.value)} /></Field>
            <fieldset className="field">
              <legend className="small font-semibold">Network</legend>
              <div className="seg">{NETWORKS.map((n) => <label key={n.v}><input type="radio" name="net" checked={network === n.v} onChange={() => setPicked(n.v)} />{n.label}</label>)}</div>
            </fieldset>
            <button className="btn" disabled={busy || !phone.trim() || !network}>{busy ? "One moment…" : `Pay ${kwacha(p.amount, p.currency)}`}</button>
          </form>
        ) : status === "FAILED" ? (
          <>
            <h2 className="panel-title">The payment did not go through</h2>
            <p>{p.failure_reason || "The network gave no reason."}</p>
            <button className="btn" disabled={busy} onClick={() => void move("retry")}>{busy ? "One moment…" : "Try again"}</button>
          </>
        ) : status === "SUCCEEDED" ? <Loading /> : <p>This payment is closed. <Link href="/payments">See your payments</Link></p>}
      </section>
    </div>
  );
}

export default function PayPage() {
  const { ref } = useParams<{ ref: string }>();
  const { member } = useSession();
  const { data, error, loading, reload } = useApi<Payment>(`/payments/${ref}/`);
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  return <Pay key={data.reference} first={data} phone={member?.phone ?? ""} />;
}
