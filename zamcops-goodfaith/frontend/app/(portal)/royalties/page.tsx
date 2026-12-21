"use client";
import { useState } from "react";
import { RoyaltyLine } from "@/components/Royalties";
import { Alert, Badge, Field, Loading, LoadError, PageHead } from "@/components/ui";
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
      <button className="btn" disabled={busy || !Number(v("amount"))}>{busy ? "Sending…" : `Request ${kwacha(v("amount") || 0)}`}</button>
      <p className="muted small" style={{ marginBottom: 0 }}>ZAMCOPS checks the request and pays it by hand. This page shows when it has been sent, with the payment reference.</p>
    </form>
  );
}

function PayoutRow({ p, onCancel }: { p: Payout; onCancel: () => void }) {
  return (
    <div className="pf-item">
      <span className="pf-thumb coin" aria-hidden>K</span>
      <span>
        <b className="num">{kwacha(p.amount)}</b>
        <small>{p.method_label} · {p.account_hint} · asked {date(p.requested_at)}</small>
        {p.status === "PAID" && <small>Paid{p.processed_at ? ` ${date(p.processed_at)}` : ""}{p.reference ? " · ref " : ""}<span className="num">{p.reference}</span></small>}
        {p.status === "REJECTED" && <small className="pf-bad">Declined: {p.reject_reason}</small>}
      </span>
      {p.status === "REQUESTED" ? <button className="pf-buy mute" onClick={onCancel}>Cancel</button> : <Badge status={p.status === "PAID" ? "ACTIVE" : p.status === "REJECTED" ? "REJECTED" : "PENDING"} label={p.status_label} />}
    </div>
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
      <div className="phones" data-theme="dark">
        <section className="phone" aria-label="Statistic">
          <div className="st-top"><span aria-hidden>‹</span><b>Statistic</b><span aria-hidden>⋯</span></div>
          <div className="st-card" style={{ marginTop: 10 }}>
            <div className="row spread"><b>Available to collect</b><span aria-hidden>⋯</span></div>
            <div className="fig num">{kwacha(r.available)}</div>
            <div className="s">{Number(r.available) > 0 ? "Collected for you by ZAMCOPS and ready to be paid." : "Nothing yet. When ZAMCOPS collects royalties for you, they appear here."}</div>
            {r.can_request && <a href="#request" className="st-card-btn">Request payout</a>}
          </div>
          <div className="pf-stats" style={{ margin: "4px 0 18px" }}>
            <div><span>Paid out</span><b className="num">{kwacha(r.collected)}</b></div>
            <div><span>{r.this_quarter.label}</span><b className="num">{kwacha(r.this_quarter.amount)}</b></div>
            {Number(r.requested) > 0 && <div><span>On its way</span><b className="num">{kwacha(r.requested)}</b></div>}
          </div>
          <RoyaltyLine quarters={r.quarters} />
        </section>

        <section className="phone" aria-label="Statements and payouts">
          <div className="st-top"><span aria-hidden>‹</span><b>Statements</b><span aria-hidden>⋯</span></div>
          <h2 className="st-h">Statements</h2>
          {r.entries.length === 0 ? <p className="st-empty">No royalties posted yet. When ZAMCOPS collects royalties for your works, each posting is listed here with its quarter.</p> : r.entries.map((e) => (
            <div key={e.id} className="pf-item">
              <span className="pf-thumb coin" aria-hidden>K</span>
              <span><b>{e.period}</b><small>{e.description || "Royalties collected"} · posted {date(e.posted_at)}</small></span>
              <b className={`pf-amt num ${Number(e.amount) < 0 ? "neg" : ""}`}>{kwacha(e.amount)}</b>
            </div>
          ))}
          <h2 className="st-h" style={{ marginTop: 26 }}>Payout requests</h2>
          {r.payouts.length === 0 ? <p className="st-empty">Requests you make appear here, with their status.</p> : r.payouts.map((p) => <PayoutRow key={p.id} p={p} onCancel={() => void cancel(p.id)} />)}
        </section>

        <section className="phone" id="request">
          <div className="pf-head"><h2>Request a payout</h2></div>
          {r.can_request ? <RequestForm r={r} done={(m) => { setMsg(m); void reload(); }} /> : <p className="muted" style={{ marginBottom: 0 }}>{r.cannot_request_reason}</p>}
        </section>
      </div>
    </>
  );
}
