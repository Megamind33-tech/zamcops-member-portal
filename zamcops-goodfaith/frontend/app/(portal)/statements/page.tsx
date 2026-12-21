"use client";
import Link from "next/link";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { SlideOver } from "@/components/StaffUi";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";

type Claim = { status: string; status_label: string; note: string; decision_note: string; decided_at: string | null };
type Line = { id: number; work_title: string; iswc: string; roles: string; amount: string; state: "OPEN" | "RECEIVED" | "CLAIMED"; claim: Claim | null };
type Dist = { id: number; code: string; name: string; start_date: string | null; end_date: string | null; closed_date: string | null; total: string; open: number; lines: Line[] };
type Data = { linked: boolean; distributions: Dist[] };

const day = (d: string | null) => (d ? new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");
const money = (v: string) => `K${Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

function ClaimForm({ line, onDone }: { line: Line; onDone: (l: Line) => void }) {
  const [note, setNote] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { onDone(await post<Line>(`/me/statements/${line.id}/claim/`, { note })); } catch (x) { setErr(x instanceof Error ? x.message : "Could not send."); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={send} className="stack">
      {err && <Alert kind="red">{err}</Alert>}
      <p><b>{line.work_title || "Untitled work"}</b> · <span className="num">{money(line.amount)}</span></p>
      <label className="field"><span>Anything finance should know (optional)</span><textarea className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. I never received the 2024 payment for this song." /></label>
      <p className="small muted">Finance checks the payment records. If you were not paid, the amount is added to your royalty balance and you can ask to be paid.</p>
      <button className="btn" disabled={busy}>{busy ? "Sending…" : "Claim this payment"}</button>
    </form>
  );
}

function LineRow({ l, onChange, onClaim }: { l: Line; onChange: (l: Line) => void; onClaim: (l: Line) => void }) {
  const [err, setErr] = useState("");
  const act = (a: string) => post<Line>(`/me/statements/${l.id}/${a}/`).then(onChange).catch((x) => setErr(x.message));
  return (
    <div className="rec-row stmt-row">
      <span>
        <b>{l.work_title || "Untitled work"}</b>
        <small className="muted">{[l.iswc, l.roles].filter(Boolean).join(" · ")}</small>
        {l.claim && l.claim.status !== "OPEN" && <small className="muted">{l.claim.status_label}{l.claim.decision_note ? `: ${l.claim.decision_note}` : ""}</small>}
        {err && <small className="err">{err}</small>}
      </span>
      <span className="row" style={{ gap: 6 }}>
        <b className="num">{money(l.amount)}</b>
        {l.state === "OPEN" && <><button className="btn small" onClick={() => act("received")}>✓ Received</button><button className="btn small ghost" onClick={() => onClaim(l)}>Claim</button></>}
        {l.state === "RECEIVED" && <><Badge status="VERIFIED" label="Received" />{!l.claim || l.claim.status !== "ACCEPTED" ? <button className="btn small ghost" aria-label="Undo received" onClick={() => act("undo")}>Undo</button> : null}</>}
        {l.state === "CLAIMED" && <Badge status="PENDING" label="Claimed" />}
      </span>
    </div>
  );
}

function Body() {
  const { data, error, loading, reload, setData } = useApi<Data>("/me/statements/");
  const [open, setOpen] = useState<number | null>(null);
  const [claiming, setClaiming] = useState<Line | null>(null);
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const put = (l: Line) => setData({ ...data, distributions: data.distributions.map((d) => ({ ...d, lines: d.lines.map((x) => (x.id === l.id ? l : x)), open: d.lines.filter((x) => (x.id === l.id ? l : x).state === "OPEN").length })) });
  const all = data.distributions.reduce((s, d) => s + Number(d.total), 0);
  const waiting = data.distributions.reduce((s, d) => s + d.open, 0);
  const cur = data.distributions.find((d) => d.id === open);
  return (
    <div className="phones">
      <section className="phone">
        <div className="st-card">
          <div className="row"><h1>Past statements</h1></div>
          <div className="fig num">{money(String(all))}</div>
          <div className="s">across {data.distributions.length} closed distribution{data.distributions.length === 1 ? "" : "s"}{waiting ? ` · ${waiting} line${waiting === 1 ? "" : "s"} to answer` : ""}</div>
        </div>
        <p className="muted small">For each song, tick <b>Received</b> if you were paid. If you were not, press <b>Claim</b> and ZAMCOPS finance will check.</p>
      </section>
      <section className="phone">
        {!data.linked ? (
          <div className="pf-empty"><h2 className="st-h">Not linked yet</h2><p className="muted">Connect your WIPO Connect record with your IPI or ZAMCOPS name number, and your past statements appear here.</p><Link className="btn" href="/wipo">Connect my record</Link></div>
        ) : data.distributions.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No past statements</h2><p className="muted">No closed distribution paid your songs.</p></div>
        ) : data.distributions.map((d) => (
          <button key={d.id} className="pf-item" onClick={() => setOpen(d.id)}>
            <span className="pf-thumb coin" aria-hidden>K</span>
            <span><b>{d.name}</b><small>{d.code} · closed {day(d.closed_date)}</small><small className="role-line">{d.lines.length} song{d.lines.length === 1 ? "" : "s"} · {money(d.total)}</small></span>
            {d.open ? <Badge status="PENDING" label={`${d.open} to answer`} /> : <Badge status="VERIFIED" label="Done" />}
          </button>
        ))}
      </section>
      {cur && (
        <SlideOver title={cur.name} eyebrow={`${cur.code} · closed ${day(cur.closed_date)}`} onClose={() => setOpen(null)}
          footer={cur.open ? <button className="btn" onClick={() => window.confirm(`Mark all ${cur.open} open line(s) as received?`) && post(`/me/statements/distributions/${cur.id}/received/`).then(reload)}>✓ I received all of it</button> : undefined}>
          <div className="stack">
            <p className="small muted">Period {day(cur.start_date)} – {day(cur.end_date)} · total <b className="num">{money(cur.total)}</b></p>
            {cur.lines.map((l) => <LineRow key={l.id} l={l} onChange={put} onClaim={setClaiming} />)}
          </div>
        </SlideOver>
      )}
      {claiming && <SlideOver title="Claim a payment" eyebrow="Past statements" onClose={() => setClaiming(null)}><ClaimForm line={claiming} onDone={(l) => { put(l); setClaiming(null); }} /></SlideOver>}
    </div>
  );
}

export default function StatementsPage() {
  return <NeedsActive><Body /></NeedsActive>;
}
