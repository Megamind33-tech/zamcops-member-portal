"use client";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Alert, Badge, Loading, LoadError, Empty } from "@/components/ui";
import { Pager, Tabs } from "@/components/StaffUi";
import { post } from "@/lib/api";
import { date, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Row = { reference: string; member: string; member_number: string | null; purpose: string; amount: string; status: string; status_label: string; created_at: string; receipt: string | null; refundable: string; failure_reason: string };

function Refund({ r, done }: { r: Row; done: () => void }) {
  const [open, setOpen] = useState(false); const [amt, setAmt] = useState(r.refundable); const [why, setWhy] = useState(""); const [err, setErr] = useState("");
  if (!open) return <button className="btn small ghost" onClick={() => setOpen(true)}>Refund</button>;
  return (
    <div className="basis-full">
      {err && <Alert kind="red">{err}</Alert>}
      <div className="row">
        <input className="input max-w-30" inputMode="decimal" aria-label="Amount" value={amt} onChange={(e) => setAmt(e.target.value)} />
        <input className="input max-w-75" placeholder="Reason" aria-label="Reason" value={why} onChange={(e) => setWhy(e.target.value)} />
        <button className="btn small" disabled={!why.trim()} onClick={async () => { try { await post(`/staff/payments/${r.reference}/refund/`, { amount: amt, reason: why }); done(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } }}>Confirm refund</button>
        <button className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </div>
  );
}

type Out = { id: number; member_name: string; member_number: string; amount: string; status: string; status_label: string; method_label: string; bank_name: string; account_hint: string; reference: string; processed_at: string | null; requested_at: string };

function MoneyIn({ status, q, page, setPage }: { status: string; q: string; page: number; setPage: (n: number) => void }) {
  const [msg, setMsg] = useState("");
  const { data, error, loading, reload } = useApi<Page<Row>>(`/staff/payments/?page=${page}${status ? `&status=${status}` : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  if (data.results.length === 0) return <Empty title="No payments">Nothing matches.</Empty>;
  return (
    <>
      {msg && <Alert kind="green">{msg}</Alert>}
      {data.results.map((r) => (
        <div key={r.reference} className="row spread lined">
          <div><b>{r.member}</b> <span className="muted">{r.member_number}</span><div className="small muted">{r.purpose} · <span className="num">{r.reference}</span> · {date(r.created_at)}{r.receipt ? ` · receipt ${r.receipt}` : ""}</div>{r.failure_reason && <div className="small">{r.failure_reason}</div>}</div>
          <div className="row tight"><span className="num">{kwacha(r.amount)}</span><Badge status={r.status} label={r.status_label} /></div>
          {(r.status === "PENDING" || r.status === "FAILED") && <button className="btn small ghost" onClick={async () => { try { await post(`/staff/payments/${r.reference}/verify/`); setMsg(`Asked the provider about ${r.reference}.`); await reload(); } catch (e) { setMsg(e instanceof Error ? e.message : "Failed"); } }}>Check with provider</button>}
          {Number(r.refundable) > 0 && <Refund r={r} done={reload} />}
        </div>))}
      <Pager page={data.page} pages={data.pages} onPage={setPage} />
    </>
  );
}

function MoneyOut({ q, page, setPage }: { q: string; page: number; setPage: (n: number) => void }) {
  const { data, error, loading, reload } = useApi<Page<Out>>(`/staff/payments/out/?page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  if (data.results.length === 0) return <Empty title="Nothing paid out">Members who are paid appear here.</Empty>;
  return (
    <>
      {data.results.map((r) => (
        <div key={r.id} className="row spread lined">
          <div className="min-w-0"><b>{r.member_name}</b> <span className="muted num">{r.member_number}</span><div className="small muted wrap-anywhere">{r.method_label}{r.bank_name ? `, ${r.bank_name}` : ""} {r.account_hint}{r.reference ? ` · ${r.reference}` : ""} · {date(r.processed_at ?? r.requested_at)}</div></div>
          <div className="row tight"><span className="num">{kwacha(r.amount)}</span><Badge status={r.status === "PAID" ? "ACTIVE" : "PENDING"} label={r.status_label} /></div>
        </div>))}
      <Pager page={data.page} pages={data.pages} onPage={setPage} />
    </>
  );
}

function Inner() {
  const sp = useSearchParams();
  const [side, setSide] = useState("in");
  const [status, setStatus] = useState(sp.get("status") ?? "");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const { data: held } = useApi<{ available: string | null }>("/staff/payments/balance/");
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Payments</h1></div>
          {held?.available && <><div className="fig num">{kwacha(held.available)}</div><div className="s">in the payment account now.</div></>}
        </div>
        <Tabs value={side} onChange={(v) => { setSide(v); setPage(1); }} items={[["in", "Money in"], ["out", "Money out"]]} />
        <div className="search"><input className="input" type="search" placeholder="Reference, member or number" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        {side === "in" && <select className="input max-w-75" aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">All payments</option><option value="PENDING">Pending</option><option value="SUCCEEDED">Paid</option><option value="FAILED">Failed</option><option value="REFUNDED">Refunded</option></select>}
      </section>
      <section className="panel">{side === "in" ? <MoneyIn status={status} q={q} page={page} setPage={setPage} /> : <MoneyOut q={q} page={page} setPage={setPage} />}</section>
    </div>
  );
}
export default function Payments() { return <Suspense fallback={<Loading />}><Inner /></Suspense>; }
