"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { Alert, Badge, Empty, Loading, LoadError, PageHead } from "@/components/ui";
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

  return (
    <>
      <PageHead title="Payments" lead="Fees, confirmations and receipts. A payment counts only once ZAMCOPS has confirmed it with the payment provider." />
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {data.length === 0 ? <Empty title="No payments yet">When you pay a registration fee, renewal or catalogue fee it will appear here with its receipt.</Empty> : (
        <table className="table card" style={{ padding: 8 }}>
          <thead><tr><th>Reference</th><th>For</th><th>Amount</th><th>Status</th><th>Date</th><th /></tr></thead>
          <tbody>
            {data.map((p) => (
              <tr key={p.reference}>
                <td data-label="Reference" className="num">{p.reference}</td>
                <td data-label="For">{p.purpose_label}{p.catalogue ? ` — ${p.catalogue}` : ""}</td>
                <td data-label="Amount" className="num">{kwacha(p.amount, p.currency)}</td>
                <td data-label="Status"><Badge status={p.status} label={p.status_label} /></td>
                <td data-label="Date">{dateTime(p.created_at)}</td>
                <td>
                  {p.status === "PENDING" && <button className="btn small copper" onClick={() => act(() => startPayment(p.reference))}>Pay now</button>}
                  {p.has_receipt && <button className="btn small ghost" onClick={() => act(() => download(`/payments/${p.reference}/receipt.pdf`, `receipt-${p.reference}.pdf`))}>Receipt</button>}
                  {p.status === "PENDING" && <button className="btn small ghost" style={{ marginLeft: 6 }} onClick={() => act(async () => { await post(`/payments/${p.reference}/verify/`); await reload(); })}>Check status</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {pending.length > 0 && <p className="muted small" style={{ marginTop: 12 }}>Paid but still showing as pending? Use “Check status” — we ask the provider directly.</p>}
    </>
  );
}

export default function PaymentsPage() {
  return <Suspense fallback={<Loading />}><Body /></Suspense>;
}
