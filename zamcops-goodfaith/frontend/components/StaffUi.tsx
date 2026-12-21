"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Alert } from "./ui";

/** Ask for a written reason before a consequential action. The reason goes to the member and the audit log. */
export function ReasonButton({ label, kind = "danger", prompt, required = true, onSubmit }: { label: string; kind?: string; prompt: string; required?: boolean; onSubmit: (text: string) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  if (!open) return <button className={`btn small ${kind}`} onClick={() => setOpen(true)}>{label}</button>;
  return (
    <div className="card" style={{ flexBasis: "100%", padding: 14 }}>
      {err && <Alert kind="red">{err}</Alert>}
      <label className="small" style={{ fontWeight: 600 }} htmlFor={`r-${label}`}>{prompt}</label>
      <textarea id={`r-${label}`} className="input" autoFocus value={text} onChange={(e) => setText(e.target.value)} />
      <div className="row" style={{ marginTop: 8 }}>
        <button className={`btn small ${kind === "danger" ? "" : kind}`} disabled={busy || (required && !text.trim())} onClick={async () => { setBusy(true); setErr(""); try { await onSubmit(text); setOpen(false); setText(""); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } finally { setBusy(false); } }}>{busy ? "Saving…" : `Confirm: ${label}`}</button>
        <button className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </div>
  );
}

export function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (p: number) => void }) {
  if (pages <= 1) return null;
  return <div className="row spread" style={{ marginTop: 14 }}><button className="btn small ghost" disabled={page <= 1} onClick={() => onPage(page - 1)}>← Previous</button><span className="small muted">Page {page} of {pages}</span><button className="btn small ghost" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next →</button></div>;
}

export function Tabs({ value, onChange, items }: { value: string; onChange: (v: string) => void; items: [string, string][] }) {
  return <div className="row chips" role="group" aria-label="Filter">{items.map(([v, l]) => <button key={v} className={`btn small ${value === v ? "" : "ghost"}`} aria-pressed={value === v} onClick={() => onChange(v)}>{l}</button>)}</div>;
}

export const KV = ({ k, children }: { k: string; children: ReactNode }) => <div><div className="eyebrow">{k}</div><div style={{ wordBreak: "break-word" }}>{children || "—"}</div></div>;

/** Detail that slides in from the right, so a reviewer keeps their place in the list. Esc or a click outside closes it. */
export function SlideOver({ title, eyebrow, onClose, children, footer }: { title: string; eyebrow?: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("keydown", key); prev?.focus?.(); };
  }, [onClose]);
  return (
    <>
      <div className="so-back" onClick={onClose} />
      <aside className="so" role="dialog" aria-modal="true" aria-label={title} ref={ref} tabIndex={-1}>
        <header>
          <div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h2>{title}</h2></div>
          <button className="btn small ghost" onClick={onClose} aria-label="Close panel">Close</button>
        </header>
        <div className="so-body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </aside>
    </>
  );
}
