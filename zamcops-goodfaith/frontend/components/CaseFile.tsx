"use client";
import { useState } from "react";
import { Alert, Badge } from "./ui";
import { addProofs, ProofPicker, type ProofItem } from "./Proof";
import { KV } from "./StaffUi";
import { openFile, upload } from "@/lib/api";
import type { DisputeDetail } from "@/lib/types";

export const caseBadge = (s: string) => (s === "RESOLVED" ? "VERIFIED" : s === "WITHDRAWN" ? "CANCELLED" : "DISPUTED");
export const day = (d: string) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

/** Deadline line for an open case: how many days are left, or how late it is. */
export function Due({ d }: { d: { status: string; deadline: string; days_left: number; overdue: boolean } }) {
  if (d.status !== "OPEN" && d.status !== "UNDER_REVIEW") return null;
  return <span className={d.overdue ? "bad" : ""}>{d.overdue ? `${-d.days_left} days late` : d.days_left === 0 ? "Due today" : `${d.days_left} days left`} · {day(d.deadline)}</span>;
}

/** The case file both sides read: the claims in question, the timeline of statements and evidence, and the decision. */
export function CaseFile({ d, postTo, onChange, addLabel = "Add to the case", readOnly }: { d: DisputeDetail; postTo: string; onChange: (d: DisputeDetail) => void; addLabel?: string; readOnly?: boolean }) {
  const [text, setText] = useState("");
  const [proofs, setProofs] = useState<ProofItem[]>([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const open = d.status === "OPEN" || d.status === "UNDER_REVIEW";
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    const fd = new FormData(); fd.set("text", text); addProofs(fd, proofs);
    try { onChange(await upload<DisputeDetail>(postTo, fd)); setText(""); setProofs([]); } catch (x) { setErr(x instanceof Error ? x.message : "Could not send."); } finally { setBusy(false); }
  };
  const files = d.entries.filter((e) => e.file).map((e) => ({ path: e.file!, title: e.proof_label || e.file_name || "File" }));
  return (
    <div className="stack">
      <div className="kv-grid">
        <KV k="Song">{d.work.title} · {d.work.reference}</KV>
        <KV k="Status"><Badge status={caseBadge(d.status)} label={d.status_label} /></KV>
        <KV k="Decision due">{open ? <Due d={d} /> : day(d.deadline)}</KV>
        {d.ground_label && <KV k="Problem">{d.ground_label}</KV>}
        <KV k="Evidence">{d.evidence ? `${d.evidence} ${d.evidence === 1 ? "piece" : "pieces"}` : "None yet"}</KV>
        {d.contribution && <KV k="Credit">{d.contribution.name} · {d.contribution.role}</KV>}
      </div>

      {d.decision && (
        <div className={`decision ${d.status === "WITHDRAWN" ? "" : "on"}`}>
          <div className="kv-k">{d.status === "WITHDRAWN" ? "Withdrawn" : d.outcome_label}</div>
          <p>{d.decision}</p>
          {d.decided_at && <small className="muted">{day(d.decided_at)}</small>}
        </div>
      )}

      {d.claims.length > 0 && (
        <>
          <h3>Claims in question</h3>
          {d.claims.map((c) => (
            <div key={c.id} className="rec-row">
              <span><b>{c.holder}</b><small className="muted">{c.kind_label} · {c.rights_category.toLowerCase()}{c.holder_ipi ? ` · IPI ${c.holder_ipi}` : ""}</small></span>
              <span className="row tight"><b className="num">{c.percentage}%</b><Badge status={c.verification} label={c.verification.toLowerCase()} /></span>
            </div>
          ))}
        </>
      )}

      <h3>Case file</h3>
      <ol className="timeline">
        {d.entries.map((e) => (
          <li key={e.id} className={`t-${e.kind.toLowerCase()}`}>
            <div className="row spread"><b>{e.author}</b><small className="muted">{e.proof_label || e.kind_label} · {new Date(e.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}</small></div>
            {e.text && <p>{e.text}</p>}
            {e.file && <button type="button" className="btn small ghost" onClick={() => openFile(e.file!, e.proof_label, files).catch((x) => setErr(x.message))}>Open file</button>}
            {e.link && <a className="text-link wrap-anywhere" href={e.link} target="_blank" rel="noopener noreferrer nofollow">{e.link}</a>}
          </li>
        ))}
      </ol>

      {open && !readOnly && (
        <form onSubmit={send} className="stack card">
          {err && <Alert kind="red">{err}</Alert>}
          <label className="field"><span>{addLabel}</span><textarea className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="What happened? Dates, names, where it was recorded." /></label>
          <ProofPicker items={proofs} setItems={setProofs} />
          <p className="small muted">Everyone in this case can see what you add. Do not send ID numbers or bank details.</p>
          <button className="btn" disabled={busy || (!text.trim() && !proofs.length)}>{busy ? "Sending…" : "Send"}</button>
        </form>
      )}
    </div>
  );
}
