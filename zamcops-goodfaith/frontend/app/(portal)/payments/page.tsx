"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { download, post } from "@/lib/api";
import { dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import type { Payment } from "@/lib/types";

function Body() {
  const ref = useSearchParams().get("ref");
  const { data, error, loading, reload } = useApi<Payment[]>("/payments/");
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const checked = useRef(false);

  // Coming back from the gateway: ask the SERVER what happened. The URL is never trusted.
  useEffect(() => {
    if (!ref || checked.current) return;
    checked.current = true;
    post<Payment>(`/payments/${ref}/verify/`)
      .then((p) => {
        if (p.status === "SUCCEEDED") setMsg({ kind: "green", text: `Payment confirmed — ${kwacha(p.amount)} received. Your receipt is ready below.` });
        else if (p.status === "PENDING") setMsg({ kind: "", text: "We have not received confirmation of this payment yet. If you paid, check again in a minute." });
        else setMsg({ kind: "red", text: p.failure_reason || "This payment did not go through. You have not been charged." });
        void reload();
      })
      .catch((e) => setMsg({ kind: "red", text: e.message }));
  }, [ref, reload]);

  const act = (fn: () => Promise<unknown>) => fn().catch((e) => setMsg({ kind: "red", text: e.message }));
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const pending = data.filter((p) => p.status === "PENDING");
  const paid = data.filter((p) => p.status === "SUCCEEDED");
  const total = paid.reduce((a, p) => a + Number(p.amount), 0);

  return (
    <div className="phones">
      <section className="phone">
        <div className="st-top"><span /><b>Payments</b><span /></div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        <div className="st-card">
          <div className="row"><b>Paid to ZAMCOPS</b></div>
          <div className="fig num">{kwacha(total)}</div>
          <div className="s">{pending.length ? `${pending.length} waiting on you` : paid.length ? "You are all paid up." : "Nothing paid yet."}</div>
          {pending[0] && <button className="st-card-btn" onClick={() => act(() => startPayment(pending[0].reference))}>Pay {kwacha(pending[0].amount, pending[0].currency)}</button>}
        </div>
        <div className="pf-stats">
          <div><span>Receipts</span><b className="num">{paid.length}</b></div>
          <div><span>Pending</span><b className="num">{pending.length}</b></div>
          <div><span>All payments</span><b className="num">{data.length}</b></div>
        </div>
        {pending.length > 0 && <p className="st-empty" style={{ marginTop: 14 }}>Paid but still showing as pending? Use “Check status”: we ask the provider directly.</p>}
      </section>
      <section className="phone">
        <div className="pf-head"><h2>History</h2></div>
        {data.length === 0 ? (
          <div className="pf-empty">
            <h2 className="st-h">No payments yet</h2>
            <p className="st-empty">When you pay a registration fee, renewal or catalogue fee it will appear here with its receipt.</p>
          </div>
        ) : data.map((p) => (
          <div key={p.reference} className="pf-item pay">
            <span className="pf-thumb coin" aria-hidden>K</span>
            <span><b>{p.purpose_label}{p.catalogue ? ` · ${p.catalogue}` : ""}</b><small className="num">{p.reference} · {dateTime(p.created_at)}</small></span>
            <span className="pf-end">
              <span className="pf-amt num">{kwacha(p.amount, p.currency)}</span>
              <Badge status={p.status} label={p.status_label} />
              <span className="pf-tools">
                {p.status === "PENDING" && <button className="pf-buy" onClick={() => act(() => startPayment(p.reference))}>Pay now</button>}
                {p.status === "PENDING" && <button className="pf-buy mute" onClick={() => act(async () => { await post(`/payments/${p.reference}/verify/`); await reload(); })}>Check status</button>}
                {p.has_receipt && <button className="pf-buy mute" onClick={() => act(() => download(`/payments/${p.reference}/receipt.pdf`, `receipt-${p.reference}.pdf`))}>Receipt</button>}
              </span>
            </span>
          </div>
        ))}
      </section>
    </div>
  );
}

export default function PaymentsPage() {
  return <Suspense fallback={<Loading />}><Body /></Suspense>;
}
