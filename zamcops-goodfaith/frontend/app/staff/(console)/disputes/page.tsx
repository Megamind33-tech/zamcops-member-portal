"use client";
import { IconScale } from "@/components/icons";
import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CaseFile, caseBadge, Due } from "@/components/CaseFile";
import { Pager, SlideOver, Tabs } from "@/components/StaffUi";
import { Alert, Badge, LoadError, Loading, Empty } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";
import type { Dispute, DisputeDetail } from "@/lib/types";

const OUTCOMES: [string, string, string][] = [
  ["UPHELD", "Upheld", "The complaint is right."],
  ["DISMISSED", "Dismissed", "The registration stands."],
  ["SETTLED", "Settled", "The parties agreed."],
];

function Decide({ d, onDone }: { d: DisputeDetail; onDone: (x: DisputeDetail) => void }) {
  const [outcome, setOutcome] = useState(""); const [text, setText] = useState(""); const [remove, setRemove] = useState<number[]>([]);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const live = d.claims.filter((c) => c.current);
  const save = async () => {
    if (remove.length && !window.confirm(`Remove ${remove.length} claim(s) from the song? This cannot be undone here.`)) return;
    setBusy(true); setErr("");
    try { onDone(await post<DisputeDetail>(`/staff/disputes/${d.id}/decide/`, { outcome, decision: text, reject_claim_ids: remove })); } catch (x) { setErr(x instanceof Error ? x.message : "Could not save."); } finally { setBusy(false); }
  };
  return (
    <div className="stack card">
      <h3>Decision</h3>
      {err && <Alert kind="red">{err}</Alert>}
      <div className="role-picks">
        {OUTCOMES.map(([v, l, hint]) => <label key={v} className={outcome === v ? "on" : ""}><input type="radio" name="outcome" checked={outcome === v} onChange={() => setOutcome(v)} /> <span><b>{l}</b> <small className="muted">{hint}</small></span></label>)}
      </div>
      {live.length > 0 && (
        <div className="field">
          <span>Remove these claims</span>
          <div className="pick-list">
            {live.map((c) => <label key={c.id}><input type="checkbox" checked={remove.includes(c.id)} onChange={(e) => setRemove(e.target.checked ? [...remove, c.id] : remove.filter((x) => x !== c.id))} /> {c.holder} · {c.percentage}% <small className="muted">{c.kind_label}</small></label>)}
          </div>
          <small className="muted">Unticked claims go back to normal review.</small>
        </div>
      )}
      <label className="field"><span>Reasons (both sides read this)</span><textarea className="input" value={text} onChange={(e) => setText(e.target.value)} /></label>
      <button className="btn" disabled={busy || !outcome || !text.trim()} onClick={save}>{busy ? "Saving…" : "Record decision"}</button>
    </div>
  );
}

function Extend({ d, onDone }: { d: DisputeDetail; onDone: (x: DisputeDetail) => void }) {
  const [open, setOpen] = useState(false); const [date, setDate] = useState(""); const [reason, setReason] = useState(""); const [err, setErr] = useState("");
  if (!open) return <button className="btn ghost" onClick={() => setOpen(true)}>Move deadline</button>;
  return (
    <div className="stack card">
      {err && <Alert kind="red">{err}</Alert>}
      <label className="field"><span>New deadline</span><input type="date" className="input" value={date} onChange={(e) => setDate(e.target.value)} /></label>
      <label className="field"><span>Why</span><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <div className="row">
        <button className="btn small" disabled={!date || !reason.trim()} onClick={() => post<DisputeDetail>(`/staff/disputes/${d.id}/extend/`, { deadline: date, reason }).then((x) => { onDone(x); setOpen(false); }).catch((x) => setErr(x.message))}>Save</button>
        <button className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </div>
  );
}

function Panel({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const { data: d, error, loading, reload, setData } = useApi<DisputeDetail>(`/staff/disputes/${id}/`);
  const [err, setErr] = useState("");
  const set = (x: DisputeDetail) => { setData(x); onChanged(); };
  const open = d && (d.status === "OPEN" || d.status === "UNDER_REVIEW");
  return (
    <SlideOver title={d?.reference ?? "Case"} eyebrow="Dispute" onClose={onClose}>
      {loading ? <Loading /> : error || !d ? <LoadError message={error} retry={reload} /> : (
        <div className="stack">
          {err && <Alert kind="red">{err}</Alert>}
          <div className="row">
            {d.can_open_work && <Link className="btn small ghost" href={`/staff/works/${d.work.id}`}>Open song</Link>}
            {d.can_decide && d.status === "OPEN" && <button className="btn small" onClick={() => post<DisputeDetail>(`/staff/disputes/${id}/review/`).then(set).catch((x) => setErr(x.message))}>Start review</button>}
          </div>
          <CaseFile d={d} postTo={`/staff/disputes/${id}/`} onChange={set} addLabel="Officer note (both sides see it)" readOnly={!d.can_decide} />
          {open && !d.can_decide && <p className="small muted">A repertoire or publisher officer decides this case.</p>}
          {open && d.can_decide && <><Extend d={d} onDone={set} /><Decide d={d} onDone={set} /></>}
        </div>
      )}
    </SlideOver>
  );
}

export default function Disputes() {
  return <Suspense fallback={<Loading />}><Body /></Suspense>;
}

function Body() {
  const params = useSearchParams();
  const [status, setStatus] = useState("OPEN"); const [q, setQ] = useState(""); const [page, setPage] = useState(1); const [open, setOpen] = useState<number | null>(Number(params.get("case")) || null);
  const { data, error, loading, reload } = useApi<Page<Dispute>>(`/staff/disputes/?status=${status}&page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const sum = useApi<{ open: number; late: number; no_evidence: number; decided: number }>("/staff/disputes/summary/");
  const s = sum.data;
  const pick = (v: string) => { setStatus(v); setPage(1); };
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Disputes</h1></div>
          <div className="fig num">{s?.open ?? "—"}</div>
          <div className="s">open cases</div>
        </div>
        {s && (
          <div className="stats three">
            <div><span>Late</span><b className={`num ${s.late ? "bad" : ""}`}>{s.late}</b></div>
            <div><span>No proof yet</span><b className="num">{s.no_evidence}</b></div>
            <div><span>Decided this year</span><b className="num">{s.decided}</b></div>
          </div>
        )}
        <Tabs value={status} onChange={pick} items={[["OPEN", "Open"], ["OVERDUE", "Late"], ["NO_EVIDENCE", "No proof yet"], ["RESOLVED", "Decided"], ["WITHDRAWN", "Withdrawn"], ["ALL", "All"]]} />
        <div className="search"><input className="input" type="search" placeholder="Case, song title or reference" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
      </section>
      <section className="panel">
        {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <Empty title="No cases here">No case fits this filter or search.</Empty>
        ) : (
          <>
            {data.results.map((d) => (
              <button key={d.id} className="entry" onClick={() => setOpen(d.id)}>
                <span className="thumb coin" aria-hidden><IconScale /></span>
                <span><b>{d.work.title}</b><small>{d.reference} · {d.work.reference}</small><small>{[d.ground_label, d.evidence ? `${d.evidence} ${d.evidence === 1 ? "piece" : "pieces"} of proof` : "No proof yet"].filter(Boolean).join(" · ")}</small><small className="role-line"><Due d={d} />{d.outcome_label}</small></span>
                <Badge status={d.overdue ? "REJECTED" : caseBadge(d.status)} label={d.overdue ? "Late" : d.status_label} />
              </button>
            ))}
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
      {open !== null && <Panel id={open} onClose={() => setOpen(null)} onChanged={() => { reload(); sum.reload(); }} />}
    </div>
  );
}
