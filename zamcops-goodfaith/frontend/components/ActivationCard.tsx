"use client";
import { useState } from "react";
import { Alert, Badge } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import type { Payment } from "@/lib/types";

/** For members ZAMCOPS added from its own register: pay the K50 activation fee, then a ZAMCOPS officer activates the account. */
export function ActivationCard() {
  const pays = useApi<Payment[]>("/payments/");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const act = (pays.data ?? []).filter((p) => p.purpose === "ACTIVATION");
  const paid = act.some((p) => p.status === "SUCCEEDED" || p.status === "PARTIALLY_REFUNDED");
  async function pay() {
    setBusy(true); setErr("");
    try { const p = await post<Payment>("/me/activation/pay/"); await startPayment(p.reference); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not start payment."); setBusy(false); }
  }
  return (
    <section className="card" style={{ marginBottom: 18 }}>
      <h2>Activate your ZAMCOPS account</h2>
      <p className="muted" style={{ marginTop: -6 }}>ZAMCOPS has already added you and your works from its register. Your works stay on hold until your account is active.</p>
      {err && <Alert kind="red">{err}</Alert>}
      {paid ? (
        <p><Badge status="VERIFIED" label="K50 paid" /> Thank you. A ZAMCOPS officer will activate your account — your works are registered as soon as they do.</p>
      ) : (
        <button className="btn copper" onClick={pay} disabled={busy || pays.loading}>{busy ? "Starting payment…" : "Pay K50 to activate"}</button>
      )}
    </section>
  );
}
