"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { Pager, Tabs } from "@/components/StaffUi";
import { post } from "@/lib/api";
import { date, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Row = { reference: string; member: string; member_number: string | null; purpose: string; amount: string; status: string; status_label: string; created_at: string; receipt: string | null; refundable: string; failure_reason: string; tech_fee: string | null };

function Refund({ r, done }: { r: Row; done: () => void }) {
  const [open, setOpen] = useState(false); const [amt, setAmt] = useState(r.refundable); const [why, setWhy] = useState(""); const [err, setErr] = useState("");
  if (!open) return <button className="btn small ghost" onClick={() => setOpen(true)}>Refund</button>;
  return (
    <div style={{ flexBasis: "100%" }}>
      {err && <Alert kind="red">{err}</Alert>}
      <div className="row">
        <input className="input" style={{ maxWidth: 120 }} inputMode="decimal" aria-label="Amount" value={amt} onChange={(e) => setAmt(e.target.value)} />
        <input className="input" style={{ maxWidth: 300 }} placeholder="Reason" aria-label="Reason" value={why} onChange={(e) => setWhy(e.target.value)} />
        <button className="btn small" disabled={!why.trim()} onClick={async () => { try { await post(`/staff/payments/${r.reference}/refund/`, { amount: amt, reason: why }); done(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } }}>Confirm refund</button>
        <button className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </div>
  );
}

function Inner() {
  const sp = useSearchParams();
  const [status, setStatus] = useState(sp.get("status") ?? "");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [msg, setMsg] = useState("");
  const { data, error, loading, reload } = useApi<Page<Row>>(`/staff/payments/?page=${page}${status ? `&status=${status}` : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const label = ({ "": "payments", PENDING: "pending payments", SUCCEEDED: "paid", FAILED: "failed payments", REFUNDED: "refunded" } as Record<string, string>)[status] ?? "payments";
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Payments</b></div>
          <div className="fig num">{data ? data.total : "—"}</div>
          <div className="s">{label}. A payment is only ever marked paid by the provider&apos;s own confirmation. “Check with provider” asks the provider; it cannot be forced.</div>
        </div>
        {msg && <Alert kind="green">{msg}</Alert>}
        <div className="pf-search"><input className="input" type="search" placeholder="Reference, member or number" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[["", "All"], ["PENDING", "Pending"], ["SUCCEEDED", "Paid"], ["FAILED", "Failed"], ["REFUNDED", "Refunded"]]} />
      </section>
      <section className="phone">
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No payments</h2><p className="st-empty">Nothing matches.</p></div>
        ) : (
          <>
            {data.results.map((r) => (
              <div key={r.reference} className="row spread" style={{ padding: "14px 0", borderTop: "1px solid var(--line)" }}>
                <div><b>{r.member}</b> <span className="muted">{r.member_number}</span><div className="small muted">{r.purpose} · <span className="num">{r.reference}</span> · {date(r.created_at)}{r.receipt ? ` · receipt ${r.receipt}` : ""}</div>{r.failure_reason && <div className="small">{r.failure_reason}</div>}</div>
                <div className="row" style={{ gap: 8 }}><span className="num">{kwacha(r.amount)}</span><Badge status={r.status} label={r.status_label} /></div>
                {(r.status === "PENDING" || r.status === "FAILED") && <button className="btn small ghost" onClick={async () => { try { await post(`/staff/payments/${r.reference}/verify/`); setMsg(`Asked the provider about ${r.reference}.`); await reload(); } catch (e) { setMsg(e instanceof Error ? e.message : "Failed"); } }}>Check with provider</button>}
                {Number(r.refundable) > 0 && <Refund r={r} done={reload} />}
              </div>))}
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
    </div>
  );
}
export default function Payments() { return <Suspense fallback={<Loading />}><Inner /></Suspense>; }
