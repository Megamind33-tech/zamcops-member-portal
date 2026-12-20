"use client";
import { useState } from "react";
import { QuarterBars, RoyaltyCards } from "@/components/Royalties";
import { Alert, Badge, Empty, Field, Loading, LoadError, PageHead } from "@/components/ui";
import { ApiError, post } from "@/lib/api";
import { date, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Payout, Royalties } from "@/lib/types";

const METHODS: [string, string][] = [["MTN_MOMO", "MTN Mobile Money"], ["AIRTEL_MONEY", "Airtel Money"], ["ZAMTEL_MONEY", "Zamtel Money"], ["BANK", "Bank transfer"]];
type Form = { amount: string; method: string; account_name: string; account_number: string; bank_name: string };

function RequestForm({ r, done }: { r: Royalties; done: (msg: string) => void }) {
  const [f, setF] = useState<Partial<Form>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const v = (k: keyof Form) => f[k] ?? (k === "amount" ? r.available : r.defaults?.[k] ?? (k === "method" ? "MTN_MOMO" : ""));
  const bank = v("method") === "BANK";
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      await post("/me/royalties/payouts/", { amount: v("amount"), method: v("method"), account_name: v("account_name"), account_number: v("account_number"), bank_name: bank ? v("bank_name") : "" });
      setF({});
      done(`Request sent for ${kwacha(v("amount"))}. ZAMCOPS will pay it to your ${METHODS.find(([k]) => k === v("method"))?.[1]} and mark it paid here.`);
    } catch (x) { setErr(x instanceof ApiError ? x.message : "Could not send the request."); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} noValidate>
      {err && <Alert kind="red">{err}</Alert>}
      <div className="grid g2">
        <Field label="Amount (ZMW)" htmlFor="pa" hint={`Up to ${kwacha(r.available)}`}>
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <input id="pa" className="input num" inputMode="decimal" value={v("amount")} onChange={(e) => setF({ ...f, amount: e.target.value })} />
            <button type="button" className="btn ghost small" onClick={() => setF({ ...f, amount: r.available })}>All</button>
          </div>
        </Field>
        <Field label="Pay me by" htmlFor="pm">
          <select id="pm" className="input" value={v("method")} onChange={(e) => setF({ ...f, method: e.target.value })}>{METHODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        </Field>
        <Field label="Name on the account" htmlFor="pn"><input id="pn" className="input" autoComplete="name" value={v("account_name")} onChange={(e) => setF({ ...f, account_name: e.target.value })} /></Field>
        <Field label={bank ? "Bank account number" : "Mobile money number"} htmlFor="pq" hint={bank ? undefined : "The number registered with your mobile-money wallet"}>
          <input id="pq" className="input num" inputMode="tel" value={v("account_number")} onChange={(e) => setF({ ...f, account_number: e.target.value })} />
        </Field>
        {bank && <Field label="Bank" htmlFor="pb"><input id="pb" className="input" value={v("bank_name")} onChange={(e) => setF({ ...f, bank_name: e.target.value })} /></Field>}
      </div>
      <button className="btn copper" disabled={busy || !Number(v("amount"))}>{busy ? "Sending…" : `Request ${kwacha(v("amount") || 0)}`}</button>
      <p className="muted small" style={{ marginBottom: 0 }}>ZAMCOPS checks the request and pays it by hand. This page shows when it has been sent, with the payment reference.</p>
    </form>
  );
}

function PayoutRow({ p, onCancel }: { p: Payout; onCancel: () => void }) {
  return (
    <li style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: 12, padding: "12px 0", borderTop: "1px solid var(--line)", alignItems: "start" }}>
      <div>
        <b className="num">{kwacha(p.amount)}</b> <Badge status={p.status === "PAID" ? "ACTIVE" : p.status === "REJECTED" ? "REJECTED" : "PENDING"} label={p.status_label} />
        <div className="small muted">{p.method_label} · {p.account_name} · {p.account_hint} · asked {date(p.requested_at)}</div>
        {p.status === "PAID" && <div className="small">Paid {date(p.processed_at)} · reference <b className="num">{p.reference}</b></div>}
        {p.status === "REJECTED" && <div className="small" style={{ color: "var(--red)" }}>Declined: {p.reject_reason}</div>}
      </div>
      {p.status === "REQUESTED" && <button className="btn small ghost" onClick={onCancel}>Cancel</button>}
    </li>
  );
}

export default function RoyaltiesPage() {
  const { data: r, error, loading, reload } = useApi<Royalties>("/me/royalties/");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  if (loading) return <Loading />;
  if (error || !r) return <LoadError message={error || "Could not load your royalties."} retry={reload} />;
  async function cancel(id: number) {
    try { await post(`/me/royalties/payouts/${id}/cancel/`); setMsg("Request cancelled. The money is back in your available balance."); await reload(); } catch (e) { setErr(e instanceof Error ? e.message : "Could not cancel."); }
  }
  return (
    <>
      <PageHead title="Royalties" lead="What ZAMCOPS has collected for you, what you have been paid, and what you can ask for now." />
      {msg && <Alert kind="green">{msg}</Alert>}
      {err && <Alert kind="red">{err}</Alert>}
      <RoyaltyCards r={r} />
      <section className="card" style={{ marginTop: 18 }} id="request">
        <h2>Request a payout</h2>
        {r.can_request ? <RequestForm r={r} done={(m) => { setMsg(m); void reload(); }} /> : <p className="muted" style={{ marginBottom: 0 }}>{r.cannot_request_reason}</p>}
      </section>
      <section className="card" style={{ marginTop: 18 }}>
        <div className="row spread"><h2 style={{ margin: 0 }}>Earned by quarter</h2><span className="small muted">Last six quarters</span></div>
        <QuarterBars quarters={r.quarters} />
      </section>
      <div className="grid g2" style={{ marginTop: 18, alignItems: "start" }}>
        <section className="card">
          <h2>Payout requests</h2>
          {r.payouts.length === 0 ? <p className="muted" style={{ marginBottom: 0 }}>Requests you make appear here, with their status.</p> : <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>{r.payouts.map((p) => <PayoutRow key={p.id} p={p} onCancel={() => void cancel(p.id)} />)}</ul>}
        </section>
        <section className="card">
          <h2>Statements</h2>
          {r.entries.length === 0 ? <Empty title="No royalties posted yet">When ZAMCOPS collects royalties for your works, each posting is listed here with its quarter.</Empty> : (
            <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
              {r.entries.map((e) => (
                <li key={e.id} className="row spread" style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
                  <div><b>{e.period}</b><div className="small muted">{e.description || "Royalties collected"} · posted {date(e.posted_at)}</div></div>
                  <b className="num" style={{ color: Number(e.amount) < 0 ? "var(--red)" : undefined }}>{kwacha(e.amount)}</b>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </>
  );
}
