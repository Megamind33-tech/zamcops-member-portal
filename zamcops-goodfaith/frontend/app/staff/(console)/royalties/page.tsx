"use client";
import { useState } from "react";
import { Alert, Badge, Field, Loading, LoadError } from "@/components/ui";
import { ApiError, api, post, upload } from "@/lib/api";
import { date, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type Payout = { id: number; amount: string; status: string; status_label: string; method_label: string; account_name: string; account_number: string; bank_name: string; requested_at: string; processed_at: string | null; reference: string; reject_reason: string; member_name: string; member_number: string };
type Entry = { id: number; period: string; amount: string; description: string; posted_at: string; member_name: string; member_number: string };
type Data = { totals: { posted: string; paid: string; awaiting: string; awaiting_count: number; still_owed: string }; open: Payout[]; recent_payouts: Payout[]; recent_entries: Entry[] };
type Hit = { member_number: string; name: string; category: string; available: string };
type Imp = { posted: number; total: string; problems: { row: number; problem: string }[]; more: number };

const msgOf = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : "Failed");

function OpenPayout({ p, done }: { p: Payout; done: (m: string) => void }) {
  const [mode, setMode] = useState<"" | "pay" | "reject">("");
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  async function go() {
    try {
      await post(`/staff/royalties/payouts/${p.id}/${mode === "pay" ? "pay" : "reject"}/`, mode === "pay" ? { reference: text } : { reason: text });
      done(mode === "pay" ? `Marked ${p.member_name}'s ${kwacha(p.amount)} as paid.` : "Request declined. The member has been told.");
    } catch (e) { setErr(msgOf(e)); }
  }
  return (
    <li style={{ padding: "12px 0", borderTop: "1px solid var(--line)" }}>
      <div className="row spread">
        <div>
          <b>{p.member_name}</b> <span className="muted num">{p.member_number}</span> · <b className="num">{kwacha(p.amount)}</b>
          <div className="small">{p.method_label} · {p.account_name} · <b className="num">{p.account_number}</b>{p.bank_name ? ` · ${p.bank_name}` : ""}</div>
          <div className="small muted">Asked {date(p.requested_at)}</div>
        </div>
        {!mode && <div className="row"><button className="btn small" onClick={() => setMode("pay")}>Mark paid</button><button className="btn small ghost" onClick={() => setMode("reject")}>Decline</button></div>}
      </div>
      {mode && (
        <div style={{ marginTop: 8 }}>
          {err && <Alert kind="red">{err}</Alert>}
          <p className="small muted" style={{ margin: "0 0 6px" }}>{mode === "pay" ? "Pay it from your own mobile-money or bank account first, then enter the transaction reference here. The system moves no money." : "Say why. The member sees this reason."}</p>
          <div className="row">
            <input className="input" style={{ maxWidth: 340 }} aria-label={mode === "pay" ? "Payment reference" : "Reason"} placeholder={mode === "pay" ? "Transaction reference" : "Reason"} value={text} onChange={(e) => setText(e.target.value)} />
            <button className="btn small" disabled={!text.trim()} onClick={() => void go()}>{mode === "pay" ? "Confirm paid" : "Confirm decline"}</button>
            <button className="btn small ghost" onClick={() => { setMode(""); setText(""); setErr(""); }}>Cancel</button>
          </div>
        </div>
      )}
    </li>
  );
}

function PostEntry({ done }: { done: (m: string) => void }) {
  const now = new Date();
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [pick, setPick] = useState<Hit | null>(null);
  const [f, setF] = useState({ year: String(now.getFullYear()), quarter: String(Math.floor(now.getMonth() / 3) + 1), amount: "", description: "" });
  const [err, setErr] = useState("");
  async function search(v: string) {
    setQ(v); setPick(null);
    if (v.trim().length < 2) return setHits([]);
    try { setHits(await api<Hit[]>(`/staff/royalties/lookup/?q=${encodeURIComponent(v)}`)); } catch { setHits([]); }
  }
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try {
      await post("/staff/royalties/entries/", { member_number: pick?.member_number, ...f });
      done(`Posted ${kwacha(f.amount)} to ${pick?.name}.`); setF({ ...f, amount: "", description: "" }); setPick(null); setQ(""); setHits([]);
    } catch (x) { setErr(msgOf(x)); }
  }
  return (
    <form onSubmit={submit} noValidate>
      <div className="pf-head"><h2>Post royalties to one member</h2></div>
      {err && <Alert kind="red">{err}</Alert>}
      <Field label="Member" htmlFor="rm" hint="Search by name or member number">
        <input id="rm" className="input" value={pick ? `${pick.name} · ${pick.member_number}` : q} onChange={(e) => void search(e.target.value)} autoComplete="off" />
      </Field>
      {!pick && hits.length > 0 && <ul style={{ listStyle: "none", margin: "-6px 0 12px", padding: 0 }}>{hits.map((h) => <li key={h.member_number}><button type="button" className="btn small ghost" style={{ width: "100%", justifyContent: "space-between" }} onClick={() => setPick(h)}>{h.name} · {h.member_number} · {h.category}</button></li>)}</ul>}
      {pick && <p className="small muted" style={{ marginTop: -6 }}>Currently available to them: <b className="num">{kwacha(pick.available)}</b></p>}
      <div className="grid g3">
        <Field label="Year" htmlFor="ry"><input id="ry" className="input num" inputMode="numeric" value={f.year} onChange={(e) => setF({ ...f, year: e.target.value })} /></Field>
        <Field label="Quarter" htmlFor="rq"><select id="rq" className="input" value={f.quarter} onChange={(e) => setF({ ...f, quarter: e.target.value })}>{[1, 2, 3, 4].map((n) => <option key={n} value={n}>Q{n}</option>)}</select></Field>
        <Field label="Amount (ZMW)" htmlFor="ra" hint="Use a minus to correct an earlier posting"><input id="ra" className="input num" inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
      </div>
      <Field label="Note" htmlFor="rd" hint="Required for corrections. Shown on the member's statement."><input id="rd" className="input" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
      <button className="btn" disabled={!pick || !Number(f.amount)}>Post</button>
    </form>
  );
}

function ImportCsv({ done }: { done: (m: string) => void }) {
  const [res, setRes] = useState<Imp | null>(null);
  const [err, setErr] = useState("");
  async function pick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]; e.target.value = ""; if (!file) return;
    setErr(""); setRes(null);
    try {
      const fd = new FormData(); fd.set("file", file);
      const r = await upload<Imp>("/staff/royalties/import/", fd);
      setRes(r);
      if (r.posted) done(`Posted ${r.posted} lines, ${kwacha(r.total)} in all.`);
    } catch (x) { if (x instanceof ApiError) { setErr(x.message); } else setErr(msgOf(x)); }
  }
  const template = "data:text/csv;charset=utf-8," + encodeURIComponent("member_number,year,quarter,amount,description\nZ-00001,2026,1,250.00,Q1 radio and live\n");
  return (
    <div>
      <div className="pf-head"><h2>Import a statement (CSV)</h2></div>
      <p className="muted small" style={{ marginTop: -6 }}>One row per member per quarter. Either every row posts, or none do and each problem is listed.</p>
      {err && <Alert kind="red">{err}</Alert>}
      {res && res.problems.length > 0 && (
        <Alert kind="red"><b>Nothing was posted.</b> Fix these rows and upload again:
          <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{res.problems.map((p) => <li key={p.row}>Row {p.row}: {p.problem}</li>)}</ul>
          {res.more > 0 && <div>…and {res.more} more.</div>}
        </Alert>
      )}
      <div className="row">
        <label className="btn" style={{ cursor: "pointer" }}>Choose CSV<input type="file" hidden accept=".csv,text/csv" onChange={pick} /></label>
        <a className="btn ghost" href={template} download="royalties-template.csv">Download template</a>
      </div>
    </div>
  );
}

export default function Page() {
  const { data, error, loading, reload } = useApi<Data>("/staff/royalties/");
  const [msg, setMsg] = useState("");
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error || "Could not load."} retry={reload} />;
  const done = (m: string) => { setMsg(m); void reload(); };
  const t = data.totals;
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Royalties · still owed to members</b></div>
          <div className="fig mn num">{kwacha(t.still_owed)}</div>
          <div className="s">Post what has been collected for members, and pay out their requests. This system records; it does not move money. Pay from your own account, then mark it paid here with the reference.</div>
        </div>
        {msg && <Alert kind="green">{msg}</Alert>}
        <div className="pf-stats">
          {([["Posted to members", t.posted], ["Paid out", t.paid], [`Awaiting payment (${t.awaiting_count})`, t.awaiting]] as const).map(([l, v]) => <div key={l}><span>{l}</span><b className="num">{kwacha(v)}</b></div>)}
        </div>
      </section>
      <section className="phone">
        <div className="pf-head"><h2>Payout requests to pay</h2></div>
        {data.open.length === 0 ? <p className="st-empty">Nothing waiting. New requests from members appear here.</p> : <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>{data.open.map((p) => <OpenPayout key={p.id} p={p} done={done} />)}</ul>}
      </section>
      <section className="phone"><PostEntry done={done} /></section>
      <section className="phone"><ImportCsv done={done} /></section>
      <section className="phone">
        <div className="pf-head"><h2>Recent postings</h2></div>
        {data.recent_entries.length === 0 ? <p className="st-empty">None yet.</p> : <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>{data.recent_entries.map((e) => <li key={e.id} className="row spread" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}><div><b>{e.member_name}</b> <span className="muted num">{e.member_number}</span><div className="small muted">{e.period} · {e.description || "Royalties"} · {date(e.posted_at)}</div></div><b className="num">{kwacha(e.amount)}</b></li>)}</ul>}
        <div className="pf-head"><h2>Recently settled</h2></div>
        {data.recent_payouts.length === 0 ? <p className="st-empty">None yet.</p> : <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>{data.recent_payouts.map((p) => <li key={p.id} className="row spread" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}><div><b>{p.member_name}</b> <Badge status={p.status === "PAID" ? "ACTIVE" : "REJECTED"} label={p.status_label} /><div className="small muted">{p.status === "PAID" ? `Ref ${p.reference}` : p.reject_reason} · {date(p.processed_at)}</div></div><b className="num">{kwacha(p.amount)}</b></li>)}</ul>}
      </section>
    </div>
  );
}
