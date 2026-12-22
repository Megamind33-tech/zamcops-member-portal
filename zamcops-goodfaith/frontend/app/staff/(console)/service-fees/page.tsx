"use client";
import { useState } from "react";
import { Alert, Field, LoadError, Loading, Empty } from "@/components/ui";
import { download, post } from "@/lib/api";
import { date, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type Statement = {
  month: string; closed: boolean; lines: { label: string; count: number; total: string }[];
  earned: string; reversed: string; moved: string; due: string; split: boolean; settled: { amount: string; reference: string; at: string } | null;
};

const name = (m: string) => new Date(`${m}-15T00:00:00`).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
const step = (m: string, by: number) => { const [y, n] = m.split("-").map(Number); const d = new Date(Date.UTC(y, n - 1 + by, 1)); return d.toISOString().slice(0, 7); };
const message = (x: unknown) => (x instanceof Error ? x.message : "That did not work. Try again.");

export default function ServiceFees() {
  const [month, setMonth] = useState("");
  const { data: s, error, loading, reload } = useApi<Statement>(`/staff/service-fees/${month ? `?month=${month}` : ""}`);
  const [ref, setRef] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  if (loading) return <Loading />;
  if (error || !s) return <LoadError message={error} retry={reload} />;

  const go = (by: number) => { setErr(""); setRef(""); setMonth(step(s.month, by)); };
  async function settle(e: React.FormEvent) {
    e.preventDefault();
    if (!s || !window.confirm(`Record ${kwacha(s.due)} as paid for ${name(s.month)}? This cannot be changed.`)) return;
    setBusy(true); setErr("");
    try { await post("/staff/service-fees/", { month: s.month, reference: ref }); await reload(); } catch (x) { setErr(message(x)); } finally { setBusy(false); }
  }
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Portal service fees</h1></div>
          <div className="fig num">{kwacha(s.due)}</div>
          <div className="s">{s.settled ? `${name(s.month)}, paid ${date(s.settled.at)}. Reference ${s.settled.reference}.` : Number(s.moved) > 0 && Number(s.due) === 0 ? `All of ${name(s.month)} has been moved.` : s.closed ? `Due for ${name(s.month)}.` : `${name(s.month)} so far.`}</div>
        </div>
        {err && <Alert kind="red">{err}</Alert>}
        <div className="tools">
          <button className="btn ghost" onClick={() => go(-1)}>Earlier month</button>
          <button className="btn ghost" disabled={!s.closed} onClick={() => go(1)}>Later month</button>
          <button className="btn ghost" onClick={() => download(`/staff/service-fees.csv?month=${s.month}`, `service-fees-${s.month}.csv`).catch((x) => setErr(message(x)))}>Download list</button>
        </div>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>{name(s.month)}</h2></div>
        {s.lines.length === 0 && Number(s.reversed) === 0 ? <Empty title="No service fees">Nothing was paid by members this month.</Empty> : (
          <>
            {s.lines.map((l) => (
              <div key={l.label} className="row spread lined"><div><b>{l.label}</b><div className="small muted">{l.count} {l.count === 1 ? "payment" : "payments"}</div></div><span className="num">{kwacha(l.total)}</span></div>
            ))}
            {Number(s.reversed) > 0 && <div className="row spread lined"><div><b>Refunded to members</b><div className="small muted">Taken off this month</div></div><span className="num">{kwacha(-Number(s.reversed))}</span></div>}
            {Number(s.moved) > 0 && <div className="row spread lined"><div><b>Moved by the portal</b><div className="small muted">Already in the service fee account</div></div><span className="num">{kwacha(-Number(s.moved))}</span></div>}
            <div className="row spread lined"><b>{Number(s.moved) > 0 ? "Left to pay" : "Total"}</b><b className="num">{kwacha(s.due)}</b></div>
          </>
        )}
      </section>
      {s.closed && !s.settled && Number(s.due) > 0 && (
        <section className="panel">
          <h2 className="panel-title">Record payment</h2>
          <p className="muted">Pay {kwacha(s.due)} from the ZAMCOPS bank account first. {s.split ? "The portal did not move this part." : "The portal does not send money."}</p>
          <form onSubmit={settle}>
            <Field label="Bank or mobile money reference" htmlFor="sr"><input id="sr" className="input" required maxLength={120} value={ref} onChange={(e) => setRef(e.target.value)} /></Field>
            <button className="btn" disabled={busy || !ref.trim()}>{busy ? "Saving…" : "Record as paid"}</button>
          </form>
        </section>
      )}
    </div>
  );
}
