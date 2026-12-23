"use client";
import { useState } from "react";
import { Alert, Badge } from "./ui";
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
export function CaseFile({ d, postTo, onChange, addLabel = "Add to the case" }: { d: DisputeDetail; postTo: string; onChange: (d: DisputeDetail) => void; addLabel?: string }) {
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const open = d.status === "OPEN" || d.status === "UNDER_REVIEW";
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    const fd = new FormData(); fd.set("text", text); if (file) fd.set("file", file);
    try { onChange(await upload<DisputeDetail>(postTo, fd)); setText(""); setFile(null); } catch (x) { setErr(x instanceof Error ? x.message : "Could not send."); } finally { setBusy(false); }
  };
  return (
    <div className="stack">
      <div className="kv-grid">
        <KV k="Song">{d.work.title} · {d.work.reference}</KV>
        <KV k="Status"><Badge status={caseBadge(d.status)} label={d.status_label} /></KV>
        <KV k="Decision due">{open ? <Due d={d} /> : day(d.deadline)}</KV>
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
            <div className="row spread"><b>{e.author}</b><small className="muted">{e.kind_label} · {new Date(e.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}</small></div>
            {e.text && <p>{e.text}</p>}
            {e.file && <button type="button" className="btn small ghost" onClick={() => openFile(e.file!, e.file_name || "File").catch((x) => setErr(x.message))}>📎 {e.file_name}</button>}
          </li>
        ))}
      </ol>

      {open && (
        <form onSubmit={send} className="stack card">
          {err && <Alert kind="red">{err}</Alert>}
          <label className="field"><span>{addLabel}</span><textarea className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="What happened? Dates, names, where it was recorded." /></label>
          <label className="field"><span>Evidence (PDF or photo)</span><input type="file" className="input" accept="application/pdf,image/jpeg,image/png" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
          <button className="btn" disabled={busy || (!text.trim() && !file)}>{busy ? "Sending…" : "Send"}</button>
        </form>
      )}
    </div>
  );
}
