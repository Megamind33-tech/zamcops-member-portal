"use client";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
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
    <div className="public">
      <div className="callout"><b>Test payment page.</b> This simulates a payment provider. No money moves. It exists only while the mock provider is enabled.</div>
      <h1 style={{ marginTop: 22 }}>Confirm payment</h1>
      {error && <Alert kind="red">{error}</Alert>}
      {err && <Alert kind="red">{err}</Alert>}
      {p && (
        <div className="card">
          <p className="muted" style={{ margin: 0 }}>{p.purpose_label}</p>
          <p className="serif num" style={{ fontSize: 40, margin: "4px 0 16px" }}>{kwacha(p.amount, p.currency)}</p>
          <div className="row"><button className="btn copper" onClick={() => settle("pay")}>Simulate successful payment</button><button className="btn ghost" onClick={() => settle("fail")}>Simulate failure</button></div>
        </div>
      )}
    </div>
  );
}
