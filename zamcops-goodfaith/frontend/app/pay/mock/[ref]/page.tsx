"use client";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { PublicFrame } from "@/components/PublicFrame";
import { Alert } from "@/components/ui";
import { post } from "@/lib/api";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Payment } from "@/lib/types";

/** Development-only stand-in for a payment provider's hosted page. The API refuses it when MOCK_PROVIDER_ENABLED is off. */
export default function MockGateway() {
  const { ref } = useParams<{ ref: string }>();
  const router = useRouter();
  const { data: p, error } = useApi<Payment>(`/payments/${ref}/`);
  const [err, setErr] = useState("");
  const settle = async (outcome: "pay" | "fail") => {
    try {
      await post(`/payments/${ref}/mock-settle/`, { outcome });
      router.replace(`/payments?ref=${ref}`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed");
    }
  };
  return (
    <PublicFrame home="/home">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Test payment page</b></div>
          <div className="fig mn num">{p ? kwacha(p.amount, p.currency) : "—"}</div>
          <div className="s">{p ? p.purpose_label : "One moment…"} · This simulates a payment provider. No money moves, and it exists only while the mock provider is enabled.</div>
        </div>
        {error && <Alert kind="red">{error}</Alert>}
        {err && <Alert kind="red">{err}</Alert>}
      </section>
      {p && (
        <section className="phone">
          <div className="pf-head"><h2>Confirm payment</h2></div>
          <div className="row"><button className="btn" onClick={() => settle("pay")}>Simulate successful payment</button><button className="btn ghost" onClick={() => settle("fail")}>Simulate failure</button></div>
        </section>
      )}
    </PublicFrame>
  );
}
