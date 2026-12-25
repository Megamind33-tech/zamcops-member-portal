"use client";
import { useState } from "react";
import { Alert, Badge } from "@/components/ui";
import { post } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import { useSession } from "@/lib/session";
import type { Payment } from "@/lib/types";

/** Activation fee: K55 for members already on ZAMCOPS' register, K105 for first-time registrants (publishers K1,050). Non-refundable; the 3-month registration window applies. */
export function ActivationCard({ amount, deadline, lapsed }: { amount?: string | null; deadline?: string | null; lapsed?: boolean }) {
  const { member } = useSession();
  const existing = !!member?.legacy_import;
  const pays = useApi<Payment[]>("/payments/");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const act = (pays.data ?? []).filter((p) => p.purpose === "ACTIVATION");
  const paid = !lapsed && act.some((p) => p.status === "SUCCEEDED" || p.status === "PARTIALLY_REFUNDED");
  async function pay() {
    setBusy(true); setErr("");
    try { const p = await post<Payment>("/me/activation/pay/"); await startPayment(p.reference); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not start payment."); setBusy(false); }
  }
  return (
    <div className="page">
      <section className="panel">
        <div className="balance">
          <div className="k">{lapsed ? "Registration window ended" : "Account activation"}</div>
          <div className="fig">{lapsed ? "Pay again to restart" : paid ? "Fee paid" : amount ? `K${Number(amount)}` : "Activation fee"}</div>
          <div className="s">{lapsed ? "The 3-month window ended before your registration was completed. The fee is non-refundable: pay it again to start a new 3-month window." : paid ? "Thank you. There is nothing more to pay." : existing ? "You are already a ZAMCOPS member. The fee is non-refundable. Pay it" : "The activation fee is non-refundable. To become a member, pay it and get your first work approved"}{!lapsed && !paid && deadline ? ` by ${date(deadline)}.` : !lapsed && !paid ? " within 3 months." : ""}</div>
        </div>
        {err && <Alert kind="red">{err}</Alert>}
        {paid ? (
          <p><Badge status="VERIFIED" label="Fee paid" /> {existing ? "ZAMCOPS is finishing your activation." : "Register your first work now."}</p>
        ) : (
          <button className="btn" onClick={pay} disabled={busy || pays.loading}>{busy ? "Starting payment…" : amount ? `Pay K${Number(amount)} activation fee` : "Pay the activation fee"}</button>
        )}
      </section>
    </div>
  );
}
