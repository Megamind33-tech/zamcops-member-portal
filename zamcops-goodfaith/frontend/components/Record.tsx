"use client";
import { useState, type ReactNode } from "react";
import { post } from "@/lib/api";

export type Editable = { code: string; label: string; current: string; direct: boolean };

/** The top of a record: identity on the left, the numbers people look for on the right. */
export function RecordHeader({ initials, tone = "copper", eyebrow, title, chips, facts, actions }: {
  initials: string; tone?: "copper" | "blue"; eyebrow?: ReactNode; title: ReactNode; chips?: ReactNode; facts: { label: string; value: ReactNode; mono?: boolean }[]; actions?: ReactNode;
}) {
  return (
    <section className="rec-hero">
      <div className="rec-hero-id">
        <span className={`rec-av ${tone}`} aria-hidden="true">{initials}</span>
        <div className="rec-hero-txt">
          {eyebrow && <div className="rec-eyebrow">{eyebrow}</div>}
          <h1>{title}</h1>
          {chips && <div className="rec-chips">{chips}</div>}
        </div>
        {actions && <div className="rec-hero-actions">{actions}</div>}
      </div>
      <dl className="rec-facts">
        {facts.map((f) => <div key={f.label}><dt>{f.label}</dt><dd className={f.mono ? "mono" : undefined}>{f.value || <span className="muted">—</span>}</dd></div>)}
      </dl>
    </section>
  );
}

/** A bordered block with a title bar; every part of a record lives in one. */
export function Section({ title, hint, action, children, flush }: { title: string; hint?: ReactNode; action?: ReactNode; children: ReactNode; flush?: boolean }) {
  return (
    <section className={`sec${flush ? " flush" : ""}`}>
      <header className="sec-head"><div><h2>{title}</h2>{hint && <p>{hint}</p>}</div>{action}</header>
      <div className="sec-body">{children}</div>
    </section>
  );
}

const DATE = new Set(["birth_date", "death_date"]);

/** One field that an officer can change in place. Saving writes into WIPO Connect when the server allows it; otherwise it becomes a correction. */
export function EditRow({ f, kind, id, canEdit, onSaved, mono, display }: {
  f: Editable; kind: "PARTY" | "WORK"; id: number; canEdit: boolean; onSaved: (msg: string) => void; mono?: boolean; display?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState(f.current); const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const r = await post<{ written: boolean }>("/staff/wipo/edit/", { kind, id, field: f.code, value, reason });
      setOpen(false); setReason("");
      onSaved(r.written ? `${f.label} saved in WIPO Connect.` : `${f.label}: correction recorded for WIPO Connect.`);
    } catch (x) { setErr(x instanceof Error ? x.message : "Could not save."); } finally { setBusy(false); }
  };
  if (open) return (
    <form className="edit-row editing" onSubmit={save}>
      <label className="edit-k" htmlFor={`e-${f.code}`}>{f.label}</label>
      <div className="edit-form">
        {f.code === "sex" ? (
          <select id={`e-${f.code}`} className="input" value={value} onChange={(e) => setValue(e.target.value)}><option value="">Not given</option><option value="M">Male</option><option value="F">Female</option></select>
        ) : (
          <input id={`e-${f.code}`} className={`input${mono ? " mono" : ""}`} type={DATE.has(f.code) ? "date" : "text"} value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
        )}
        <input className="input" placeholder="Reason or source (optional): NRC seen, member letter…" aria-label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        {err && <p className="edit-err" role="alert">{err}</p>}
        <div className="edit-actions">
          <button className="btn small" disabled={busy || value === f.current}>{busy ? "Saving…" : f.direct ? "Save to WIPO Connect" : "Record correction"}</button>
          <button type="button" className="btn small ghost" onClick={() => { setOpen(false); setValue(f.current); setErr(""); }}>Cancel</button>
          <span className={`edit-dest ${f.direct ? "live" : ""}`}>{f.direct ? "Writes straight into WIPO Connect" : "Goes to the corrections queue"}</span>
        </div>
      </div>
    </form>
  );
  return (
    <div className="edit-row">
      <span className="edit-k">{f.label}</span>
      <span className={`edit-v${mono ? " mono" : ""}`}>{display ?? (f.current || <span className="muted">Not given</span>)}</span>
      {canEdit && <button type="button" className="edit-btn" onClick={() => { setValue(f.current); setOpen(true); }} aria-label={`Edit ${f.label}`}>
        <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
        Edit
      </button>}
    </div>
  );
}

export function initialsOf(s: string) {
  return (s || "?").split(/\s+/).filter((x) => /[A-Za-z]/.test(x)).slice(0, 2).map((x) => x[0]).join("").toUpperCase() || "#";
}
