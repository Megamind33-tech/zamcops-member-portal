"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { ReasonButton, Tabs } from "@/components/StaffUi";
import { Alert, Badge, LoadError, Loading, Empty } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { day } from "@/components/WipoBrowse";

export type Field = { code: string; label: string };
export type Correction = {
  written?: boolean; recalculating?: boolean; writable?: boolean; asked?: boolean; song?: { id: number; title: string; reference: string } | null;
  id: number; kind: "PARTY" | "WORK" | "SONG"; field: string; field_label: string; current_value: string; proposed_value: string; reason: string;
  status: string; status_label: string; raised_by: string; raised_at: string; closed_by: string; closed_at: string | null; close_note: string;
  party: { id: number; name: string; main_id: string } | null; work: { id: number; title: string; main_id: string; iswc: string } | null;
};

export const ROLE: Record<string, string> = {
  C: "Composer", A: "Author", CA: "Composer & author", E: "Publisher", SE: "Sub-publisher", AM: "Administrator", AR: "Arranger", AD: "Adapter",
  SR: "Sub-arranger", SA: "Sub-author", TR: "Translator", PA: "Income participant", ES: "Substitute publisher",
};
export const NAME_TYPE: Record<string, string> = { PA: "Patronym", PG: "Pseudonym", PP: "Pseudonym", HR: "Holding name", MO: "Modified", OR: "Other", DF: "Different spelling", ST: "Standardised" };
const CTONE: Record<string, string> = { OPEN: "PENDING", DONE: "VERIFIED", REJECTED: "REJECTED" };

/** Filters that survive opening a record and coming back. */
export function useStored<T>(key: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => {
    try { const s = typeof window === "undefined" ? null : sessionStorage.getItem(key); return s !== null ? (JSON.parse(s) as T) : initial; } catch { return initial; }
  });
  const set = (x: T) => { setV(x); try { sessionStorage.setItem(key, JSON.stringify(x)); } catch { /* storage unavailable */ } };
  return [v, set];
}

export function SortTh({ label, field, sort, onSort }: { label: string; field: string; sort: string; onSort: (s: string) => void }) {
  const on = sort === field || sort === `-${field}`;
  const dir = on ? (sort.startsWith("-") ? "descending" : "ascending") : undefined;
  return <th aria-sort={dir ?? "none"}><button onClick={() => onSort(sort === field ? `-${field}` : field)}>{label}</button></th>;
}

export function DeskPager({ page, pages, total, size, onPage, onSize }: { page: number; pages: number; total: number; size: number; onPage: (p: number) => void; onSize?: (s: number) => void }) {
  const from = total ? (page - 1) * size + 1 : 0, to = Math.min(page * size, total);
  const near = Array.from(new Set([1, page - 2, page - 1, page, page + 1, page + 2, pages])).filter((p) => p >= 1 && p <= pages).sort((a, b) => a - b);
  return (
    <div className="desk-meta">
      <span>Showing {from.toLocaleString()}–{to.toLocaleString()} of {total.toLocaleString()}
        {onSize && <select className="input" aria-label="Rows per page" value={size} onChange={(e) => onSize(Number(e.target.value))}>
          {[25, 50, 100].map((n) => <option key={n} value={n}>{n} per page</option>)}
        </select>}</span>
      <span className="desk-pager">
        <button className="btn small ghost" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        {near.map((p, i) => <span key={p} className="row gap-1">{i > 0 && p - near[i - 1] > 1 && <span>…</span>}<button className={`btn small ${p === page ? "" : "ghost"}`} aria-current={p === page ? "page" : undefined} onClick={() => onPage(p)}>{p}</button></span>)}
        <button className="btn small ghost" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
      </span>
    </div>
  );
}

export function DeskTabs({ value, onChange, items }: { value: string; onChange: (v: string) => void; items: [string, ReactNode][] }) {
  return <div className="desk-tabs" role="tablist">{items.map(([k, l]) => <button key={k} role="tab" aria-selected={value === k} onClick={() => onChange(k)}>{l}</button>)}</div>;
}

/** Record what is wrong in WIPO Connect. The portal keeps the correction; someone makes it in WIPO Connect and marks it done. */
export function CorrectionForm({ kind, id, fields, onSaved }: { kind: "PARTY" | "WORK"; id: number; fields: Field[]; onSaved: () => void }) {
  const [open, setOpen] = useState(false);
  const [field, setField] = useState(fields[0]?.code ?? "");
  const [value, setValue] = useState(""); const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  if (!open) return <div><button className="btn small" onClick={() => setOpen(true)}>Record a correction</button></div>;
  const save = async () => {
    setBusy(true); setErr("");
    try { await post("/staff/wipo/corrections/", { kind, id, field, proposed_value: value, reason }); setOpen(false); setValue(""); setReason(""); onSaved(); }
    catch (e) { setErr(e instanceof Error ? e.message : "Could not save."); } finally { setBusy(false); }
  };
  return (
    <div className="desk-panel stack gap-2.5">
      {err && <Alert kind="red">{err}</Alert>}
      <div className="desk-tools">
        <label className="field basis-65"><span>What is wrong</span>
          <select className="input" value={field} onChange={(e) => setField(e.target.value)}>{fields.map((f) => <option key={f.code} value={f.code}>{f.label}</option>)}</select></label>
        <label className="field grow"><span>Correct value</span><input className="input" value={value} onChange={(e) => setValue(e.target.value)} /></label>
      </div>
      <label className="field"><span>Reason or source {field === "other" ? "(required)" : "(optional)"}</span><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. member brought NRC, publisher agreement dated…" /></label>
      <div className="row"><button className="btn small" disabled={busy || !value.trim()} onClick={save}>{busy ? "Saving…" : "Save correction"}</button><button className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button></div>
      <p className="small muted">WIPO Connect is not changed. The correction waits under Corrections until it is made in WIPO Connect and marked done.</p>
    </div>
  );
}

export function CorrectionsTable({ rows, canAct, onChanged, showTarget }: { rows: Correction[]; canAct: boolean; onChanged: () => void; showTarget?: boolean }) {
  const [err, setErr] = useState("");
  const at = (c: Correction, a: string) => (c.song ? `/staff/works/${c.song.id}/changes/${c.id}/${a}/` : `/staff/wipo/corrections/${c.id}/${a}/`);
  const apply = async (c: Correction) => { setErr(""); try { await post(at(c, "apply")); onChanged(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } };
  const act = async (c: Correction, a: "done" | "reject", note: string) => { setErr(""); try { await post(at(c, a), { note }); onChanged(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); throw e; } };
  if (!rows.length) return <Empty title="No corrections">Corrections recorded on a rights owner or a work appear here.</Empty>;
  return (
    <>
      {err && <Alert kind="red">{err}</Alert>}
      <div className="desk-scroll">
        <table className="table">
          <thead><tr>{showTarget && <th>Record</th>}<th>Field</th><th>Now</th><th>Should be</th><th>Reason</th><th>Recorded</th><th>Status</th>{canAct && <th />}</tr></thead>
          <tbody>{rows.map((c) => (
            <tr key={c.id}>
              {showTarget && <td data-label="Record" className="main-cell">{c.party ? <Link className="rowlink" href={`/staff/rights-owners/${c.party.id}`}>{c.party.name}</Link> : c.work ? <Link className="rowlink" href={`/staff/musical-works/${c.work.id}`}>{c.work.title}</Link> : c.song ? <Link className="rowlink" href={`/staff/works/${c.song.id}`}>{c.song.title}</Link> : "—"}
                <span className="sub mono">{c.party ? `Rights owner ${c.party.main_id}` : c.work ? `Work ${c.work.main_id}` : c.song ? `Song ${c.song.reference}` : ""}</span></td>}
              <td data-label="Field">{c.field_label}</td>
              <td data-label="Now">{c.current_value || <span className="muted">empty</span>}</td>
              <td data-label="Should be"><b>{c.proposed_value}</b></td>
              <td data-label="Reason" className="full">{c.reason || <span className="muted">—</span>}</td>
              <td data-label="Recorded">{day(c.raised_at)}<span className="sub">{c.asked ? `Asked by ${c.raised_by}` : c.raised_by}</span></td>
              <td data-label="Status"><Badge status={c.recalculating ? "PENDING" : CTONE[c.status] ?? "DRAFT"} label={c.song ? c.status_label : c.recalculating ? "Written, WIPO Connect is recalculating" : c.written ? "Written by portal" : c.status === "OPEN" ? "To make" : c.status_label} />{c.closed_at && <span className="sub">{c.closed_by} · {day(c.closed_at)}{c.close_note ? ` · ${c.close_note}` : ""}</span>}</td>
              {canAct && c.status !== "OPEN" && <td />}{canAct && c.status === "OPEN" && <td className="acts"><div className="acts-row">
                {c.writable && <button className="btn small" onClick={() => window.confirm(c.song ? `Change it to “${c.proposed_value}” now?` : `Write “${c.proposed_value}” into WIPO Connect now?`) && apply(c)}>{c.song ? "Make this change" : "Write it now"}</button>}
                {(!c.song || c.field === "other") && <ReasonButton label="Mark made" kind="" required={false} prompt="Note (optional)" onSubmit={(t) => act(c, "done", t)} />}
                <ReasonButton label="Reject" prompt={c.asked ? "Why not? The member will see this." : "Why is this correction not being made?"} onSubmit={(t) => act(c, "reject", t)} /></div></td>}
            </tr>))}</tbody>
        </table>
      </div>
    </>
  );
}

/** Short list of waiting corrections for the WIPO Connect page; the full table is its own page. */
export function CorrectionsQueue() {
  const { data, error, loading, reload } = useApi<{ total: number; results: Correction[] }>(`/staff/wipo/corrections/?status=OPEN`);
  return (
    <div className="stack">
      {loading && !data ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
        <Empty title="Nothing waiting">Record a correction from a rights owner or a work.</Empty>
      ) : (
        <>
          <p className="muted small">{data.total} correction(s) to make in WIPO Connect</p>
          {data.results.slice(0, 12).map((c) => (
            <Link key={c.id} className="rec-row" href={c.party ? `/staff/rights-owners/${c.party.id}` : c.song ? `/staff/works/${c.song.id}` : `/staff/musical-works/${c.work?.id}`}>
              <span><b>{c.field_label}: {c.proposed_value}</b><small className="muted">{c.party ? c.party.name : (c.work ?? c.song)?.title} · was “{c.current_value || "empty"}”</small></span>
              <Badge status={CTONE[c.status] ?? "DRAFT"} label="Open" />
            </Link>
          ))}
        </>
      )}
      <Link className="btn small ghost" href="/staff/wipo-corrections">Open all corrections</Link>
    </div>
  );
}

/** Full page of corrections with actions. */
export function CorrectionsDesk({ canAct }: { canAct: boolean }) {
  const asked = useSearchParams().get("status"); const [stored, setStored] = useStored("wipo-corr-status", "OPEN"); const [picked, setPicked] = useState(asked);
  const status = picked ?? stored; const setStatus = (v: string) => { setPicked(null); setStored(v); }; const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<{ total: number; page: number; pages: number; results: Correction[] }>(`/staff/wipo/corrections/?status=${status}&page=${page}`);
  return (
    <div className="desk">
      <div className="desk-head"><div><h1>Corrections</h1><div className="sub">What members asked for and what officers found wrong. Where there is no button to write it, make the change in WIPO Connect, then mark it made.</div></div></div>
      <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[["ASKED", "Asked by members"], ["OPEN", "All waiting"], ["LATE", "Not recalculated"], ["DONE", "Made"], ["REJECTED", "Not made"], ["ALL", "All"]]} />
      {loading && !data ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : (
        <>
          <CorrectionsTable rows={data.results} canAct={canAct} onChanged={reload} showTarget />
          {data.pages > 1 && <DeskPager page={data.page} pages={data.pages} total={data.total} size={30} onPage={setPage} />}
        </>
      )}
    </div>
  );
}
