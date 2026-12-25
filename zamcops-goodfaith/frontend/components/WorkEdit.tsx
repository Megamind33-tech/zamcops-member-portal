"use client";
import Link from "next/link";
import { useState } from "react";
import { CorrectionsTable, type Correction } from "@/components/WipoMembers";
import { Alert, Badge, LoadError, Loading } from "@/components/ui";
import { post } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";

export type Person = { party?: number; name_id?: number; number?: string; name: string; role: string; shares: Record<string, string> };
export type Sharing = { rights: string[]; rows: Person[]; total: string; roles: { code: string; label: string }[] };
export type Request = { id: number; field_label: string; proposed_value: string; status: string; raised_at: string; close_note: string };
type Start = { title: string; other_titles: string[]; iswc?: string; language?: string; sharing: Sharing };
type Changes = Record<string, string | Person[]>;

const right = (r: string) => (r === "Share" ? "Share %" : `${r} %`);
const sum = (rows: Person[], r: string) => Math.round(rows.reduce((t, p) => t + (Number(p.shares[r]) || 0), 0) * 100) / 100;

/** Everyone on a work, their role and share, to read. */
export function Holders({ s }: { s: Sharing }) {
  if (!s.rows.length) return <p className="muted small">No writers or shares are recorded.</p>;
  return (
    <div className="desk-scroll"><table className="table">
      <thead><tr><th>Name</th><th>Role</th>{s.rights.map((r) => <th key={r} className="num">{right(r)}</th>)}</tr></thead>
      <tbody>{s.rows.map((p, i) => <tr key={i}><td data-label="Name" className="main-cell"><b>{p.name}</b></td><td data-label="Role">{s.roles.find((x) => x.code === p.role)?.label ?? (p.role || "—")}</td>{s.rights.map((r) => <td key={r} data-label={right(r)} className="num">{p.shares[r] || "—"}</td>)}</tr>)}</tbody>
    </table></div>
  );
}

function People({ s, rows, setRows, song }: { s: Sharing; rows: Person[]; setRows: (r: Person[]) => void; song: boolean }) {
  const fixed = (p: Person) => !!(p.party || p.name_id);
  const put = (i: number, p: Partial<Person>) => setRows(rows.map((x, k) => (k === i ? { ...x, ...p } : x)));
  return (
    <fieldset className="field">
      <legend>Writers, publishers and shares</legend>
      <div className="stack">
        {rows.map((p, i) => (
          <div key={i} className="card stack tight">
            <div className="row spread"><b>{p.name || `Person ${i + 1}`}</b><button type="button" className="btn small ghost" aria-label={`Remove ${p.name || `person ${i + 1}`}`} onClick={() => setRows(rows.filter((_, k) => k !== i))}>Remove</button></div>
            <div className="g3">
              {!fixed(p) && <label className="field"><span>Full name</span><input className="input" value={p.name} onChange={(e) => put(i, { name: e.target.value })} /></label>}
              {!fixed(p) && <label className="field"><span>{song ? "ZAMCOPS member number, if they have one" : "Name number, IPI number or member number"}</span><input className="input" value={p.number ?? ""} onChange={(e) => put(i, { number: e.target.value })} /></label>}
              <label className="field"><span>Role</span><select className="input" value={p.role} onChange={(e) => put(i, { role: e.target.value })}>
                {!s.roles.some((x) => x.code === p.role) && <option value={p.role}>{p.role || "Choose"}</option>}{s.roles.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}</select></label>
              {s.rights.map((r) => <label key={r} className="field"><span>{right(r)}</span><input className="input" inputMode="decimal" value={p.shares[r] ?? ""} onChange={(e) => put(i, { shares: { ...p.shares, [r]: e.target.value.replace(/[^\d.]/g, "") } })} /></label>)}
            </div>
          </div>))}
      </div>
      <div className="row spread">
        <button type="button" className="btn small ghost" onClick={() => setRows([...rows, { name: "", role: "", shares: {} }])}>Add a person</button>
        <span className="small" role="status">{s.rights.map((r) => { const t = sum(rows, r), ok = Math.abs(t - Number(s.total)) <= (song ? 0 : 0.05); return <span key={r} className={ok ? "" : "bad"}>{r === "Share" ? "Total" : `${r} total`} {t}%{ok ? "" : `, must be ${Number(s.total)}%`} </span>; })}</span>
      </div>
    </fieldset>
  );
}

/** One form for the details of a work. Only what is different is sent. */
export function WorkForm({ start, song = false, only, ask = false, label, reasonHint, onSave, onCancel }: {
  start: Start; song?: boolean; only?: "shares"; ask?: boolean; label: string; reasonHint: string; onSave: (c: Changes, reason: string) => Promise<void>; onCancel: () => void;
}) {
  const [title, setTitle] = useState(start.title); const [others, setOthers] = useState(start.other_titles.join("\n"));
  const [iswc, setIswc] = useState(start.iswc ?? ""); const [language, setLanguage] = useState(start.language ?? "");
  const [rows, setRows] = useState<Person[]>(start.sharing.rows); const [other, setOther] = useState(""); const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const c: Changes = {};
  if (title.trim() !== start.title) c.title = title.trim();
  if (others.trim() !== start.other_titles.join("\n")) c.other_titles = others.trim();
  if (start.iswc !== undefined && iswc.trim() !== start.iswc) c.iswc = iswc.trim();
  if (start.language !== undefined && language.trim() !== start.language) c.language = language.trim();
  if (JSON.stringify(rows) !== JSON.stringify(start.sharing.rows)) c.shares = rows;
  if (other.trim()) c.other = other.trim();
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { await onSave(c, reason); } catch (x) { setErr(x instanceof Error ? x.message : "Could not save. Try again."); } finally { setBusy(false); }
  };
  return (
    <form className="stack" onSubmit={send}>
      {!only && <>
        <label className="field"><span>Title</span><input className="input" maxLength={250} value={title} onChange={(e) => setTitle(e.target.value)} required /></label>
        <label className="field"><span>Other titles, one on each line</span><textarea className="input" rows={2} value={others} onChange={(e) => setOthers(e.target.value)} /></label>
        <div className="g2">
          {start.iswc !== undefined && <label className="field"><span>ISWC</span><input className="input mono" value={iswc} onChange={(e) => setIswc(e.target.value)} placeholder="T-034.524.680-1" /></label>}
          {start.language !== undefined && <label className="field"><span>Language</span><input className="input" maxLength={60} value={language} onChange={(e) => setLanguage(e.target.value)} /></label>}
        </div>
      </>}
      <People s={start.sharing} rows={rows} setRows={setRows} song={song} />
      {ask && <label className="field"><span>Anything else that is wrong</span><textarea className="input" rows={2} maxLength={1000} value={other} onChange={(e) => setOther(e.target.value)} /></label>}
      <label className="field"><span>Why, or how you know (optional)</span><input className="input" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={reasonHint} /></label>
      {err && <Alert kind="red">{err}</Alert>}
      <div className="row"><button className="btn" disabled={busy || !Object.keys(c).length}>{busy ? "Sending…" : label}</button><button type="button" className="btn ghost" disabled={busy} onClick={onCancel}>Cancel</button></div>
    </form>
  );
}

/** The owner asks ZAMCOPS to correct a work, and sees what became of earlier requests. */
export function AskForChanges({ url, start, song, canAsk, requests, onDone }: { url: string; start: Start; song?: boolean; canAsk: boolean; requests: Request[]; onDone: () => void }) {
  const [open, setOpen] = useState(false); const [sent, setSent] = useState(false);
  return (
    <section className="panel" aria-label="Correct this work">
      <div className="panel-head"><h2>Is something wrong?</h2></div>
      {sent && <Alert kind="green">Sent. ZAMCOPS will check it and tell you here and by email. Nothing changes until then.</Alert>}
      {!canAsk ? <p className="muted">Once your account is active you can ask ZAMCOPS to correct this work.</p>
        : open ? <WorkForm start={start} song={song} ask label="Send to ZAMCOPS" reasonHint="e.g. it is on my clearance letter" onCancel={() => setOpen(false)} onSave={async (changes, reason) => { await post(url, { changes, reason }); setOpen(false); setSent(true); onDone(); }} />
        : <><p className="muted">Correct the details and send them to ZAMCOPS. An officer checks them before anything changes.</p><div><button type="button" className="btn" onClick={() => { setSent(false); setOpen(true); }}>Ask for a change</button></div></>}
      {requests.map((r) => (
        <div key={r.id} className="rec-row"><span><b>{r.field_label}: {r.proposed_value}</b><small className="muted">Asked on {date(r.raised_at)}{r.status === "REJECTED" && r.close_note ? `. ${r.close_note}` : ""}</small></span>
          <Badge status={r.status === "OPEN" ? "PENDING" : r.status === "DONE" ? "VERIFIED" : "REJECTED"} label={r.status === "OPEN" ? "ZAMCOPS is checking" : r.status === "DONE" ? "Changed" : "Not changed"} /></div>))}
    </section>
  );
}

/** The same for a song the member registered here, once approved. */
export function AskAboutSong({ id }: { id: number }) {
  const { data: d, reload } = useApi<Start & { can_ask: boolean; requests: Request[] }>(`/works/${id}/changes/`);
  return d ? <AskForChanges url={`/works/${id}/changes/`} start={{ title: d.title, other_titles: d.other_titles, language: d.language, sharing: d.sharing }} song canAsk={d.can_ask} requests={d.requests} onDone={reload} /> : null;
}

/** An officer changes an approved song, answers what the member asked for, and sees every earlier change. */
export function SongChanges({ id, onChanged }: { id: number; onChanged: () => void }) {
  const url = `/staff/works/${id}/changes/`;
  const { data: d, error, reload } = useApi<Start & { can_edit: boolean; corrections: Correction[] }>(url);
  const [open, setOpen] = useState(false); const [note, setNote] = useState("");
  if (error) return <section className="panel"><LoadError message={error} retry={reload} /></section>;
  if (!d) return <section className="panel"><Loading /></section>;
  if (!d.can_edit) return null;
  const done = () => { reload(); onChanged(); };
  return (
    <section className="panel" aria-label="Change this song">
      <div className="panel-head"><h2>Change this song</h2>{!open && <button className="btn small" onClick={() => { setNote(""); setOpen(true); }}>Edit</button>}</div>
      {note && <Alert kind="green">{note}</Alert>}
      {open ? <WorkForm start={{ title: d.title, other_titles: d.other_titles, language: d.language, sharing: d.sharing }} song label="Save changes" reasonHint="e.g. member letter of 3 March" onCancel={() => setOpen(false)}
        onSave={async (changes, reason) => { for (const [field, value] of Object.entries(changes).sort(([a]) => (a === "shares" ? -1 : 1))) await post(url, { field, value, reason }); setOpen(false); setNote("Saved. If shares changed, the members on the song have been told."); done(); }} />
        : <p className="muted small">The song is approved. A change here counts at once, and what it said before is kept.</p>}
      {d.corrections.length > 0 && <CorrectionsTable rows={d.corrections} canAct onChanged={done} />}
    </section>
  );
}

type Row = { id: number; title: string; number: string; iswc: string; status: string; status_label: string; waiting: boolean };

/** Every work of one member, on their record. */
export function MemberWorks({ id }: { id: string }) {
  const [from, setFrom] = useState(""); const [q, setQ] = useState(""); const [page, setPage] = useState(1);
  const { data: d, error, reload } = useApi<{ from: "wipo" | "portal"; counts: { wipo: number; portal: number }; total: number; page: number; pages: number; can_open: boolean; results: Row[] }>(`/staff/members/${id}/works/?from=${from}&page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  if (error) return <section className="panel"><LoadError message={error} retry={reload} /></section>;
  if (!d) return <section className="panel"><Loading /></section>;
  const n = d.counts.wipo + d.counts.portal;
  return (
    <section className="panel" aria-label="Works">
      <div className="panel-head"><h2>Works ({n.toLocaleString()})</h2></div>
      {n === 0 ? <p className="muted">No works yet. They appear here when WIPO Connect holds some for this member, or when they register a song.</p> : <>
        <input className="search" type="search" placeholder="Search title or number" aria-label="Search this member's works" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <div className="filters" role="group" aria-label="Where the works are">{([["wipo", "In WIPO Connect"], ["portal", "Registered in the portal"]] as const).map(([v, l]) => <button key={v} type="button" aria-pressed={d.from === v} onClick={() => { setFrom(v); setPage(1); }}>{l} ({d.counts[v].toLocaleString()})</button>)}</div>
        {d.results.length === 0 && <p className="muted">No work matches.</p>}
        {d.results.map((w) => {
          const inside = <><span><b>{w.title || "(untitled)"}</b><small className="muted num">{w.number}{w.iswc ? `, ISWC ${w.iswc}` : ", no ISWC yet"}</small></span><Badge status={w.waiting ? "PENDING" : w.status === "VALID" ? "VERIFIED" : w.status} label={w.waiting ? "Change waiting" : w.status_label || "—"} /></>;
          return d.can_open ? <Link key={w.id} className="rec-row" href={d.from === "wipo" ? `/staff/musical-works/${w.id}` : `/staff/works/${w.id}`}>{inside}</Link> : <div key={w.id} className="rec-row">{inside}</div>;
        })}
        {d.pages > 1 && <div className="row spread"><span className="small muted">Page {d.page} of {d.pages}</span><span className="row tight"><button className="btn small ghost" disabled={d.page <= 1} onClick={() => setPage(d.page - 1)}>Previous</button><button className="btn small ghost" disabled={d.page >= d.pages} onClick={() => setPage(d.page + 1)}>Next</button></span></div>}
      </>}
    </section>
  );
}
