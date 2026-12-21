"use client";
import { useState } from "react";
import { KV, Pager, ReasonButton, SlideOver, Tabs } from "@/components/StaffUi";
import { Alert, Badge, LoadError } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useStaff } from "@/lib/staff";
import { HolderStatement, day, money } from "@/components/WipoBrowse";

type Field = { code: string; label: string };
export type Correction = {
  id: number; kind: "PARTY" | "WORK"; field: string; field_label: string; current_value: string; proposed_value: string; reason: string;
  status: string; status_label: string; raised_by: string; raised_at: string; closed_by: string; closed_at: string | null; close_note: string;
  party: { id: number; name: string; main_id: string } | null; work: { id: number; title: string; main_id: string; iswc: string } | null;
};
type Row = { id: number; party_id: number; main_id: string; name: string; type: string; ipi: string; society: string; affiliation_start: string | null;
  status: string; deceased: boolean; works: number; open_corrections: number; member: { id: number; name: string; number: string | null } | null };
type Member = Row & {
  names: { id: number; name_id: number; full_name: string; ipi: string; match: string; match_label: string }[];
  sex: string; birth_date: string | null; death_date: string | null; birth_place: string; affiliation_end: string | null; ipi_base: string;
  addresses: { type: string; text: string }[]; contacts: { type: string; value: string; name: string }[]; identifiers: { type: string; value: string }[];
  synced_at: string; works_list: { id: number; work_id: number; main_id: string; title: string; iswc: string; status: string; roles: string[]; shares: { right_type: string; share: string }[] }[];
  statement: { lines: number; total: string; name_id: number | null }; corrections: Correction[]; fields: Field[];
};
type Work = { id: number; work_id: number; main_id: string; title: string; other_titles: string[]; iswc: string; status: string; registration_date: string | null; synced_at: string;
  shares: { holder: string; name_id: number; role: string; is_publisher: boolean; right_type: string; share: string | null; member_id: number | null }[];
  corrections: Correction[]; fields: Field[] };

const ROLE: Record<string, string> = { C: "Composer", A: "Author", CA: "Composer & author", E: "Publisher", SE: "Sub-publisher", AR: "Arranger", AD: "Adapter", TR: "Translator" };
const CTONE: Record<string, string> = { OPEN: "PENDING", DONE: "VERIFIED", REJECTED: "REJECTED" };
const contactKind = (t: string) => { const u = t.toUpperCase(); return u.includes("MAIL") ? "Email" : u.includes("WEB") ? "Website" : u.includes("FAX") ? "Fax" : "Phone"; };

/** Record what is wrong in WIPO Connect. The portal keeps the correction; someone makes it in WIPO Connect and marks it done. */
function CorrectionForm({ kind, id, fields, onSaved }: { kind: "PARTY" | "WORK"; id: number; fields: Field[]; onSaved: () => void }) {
  const [open, setOpen] = useState(false);
  const [field, setField] = useState(fields[0]?.code ?? "");
  const [value, setValue] = useState(""); const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  if (!open) return <button className="btn small ghost" onClick={() => setOpen(true)}>Record a correction</button>;
  const save = async () => {
    setBusy(true); setErr("");
    try { await post("/staff/wipo/corrections/", { kind, id, field, proposed_value: value, reason }); setOpen(false); setValue(""); setReason(""); onSaved(); }
    catch (e) { setErr(e instanceof Error ? e.message : "Could not save."); } finally { setBusy(false); }
  };
  return (
    <div className="card boxed stack" style={{ padding: 14, gap: 10 }}>
      {err && <Alert kind="red">{err}</Alert>}
      <label className="field"><span>What is wrong</span>
        <select className="input" value={field} onChange={(e) => setField(e.target.value)}>{fields.map((f) => <option key={f.code} value={f.code}>{f.label}</option>)}</select></label>
      <label className="field"><span>Correct value</span><textarea className="input" value={value} onChange={(e) => setValue(e.target.value)} /></label>
      <label className="field"><span>Reason or source {field === "other" ? "(required)" : "(optional)"}</span><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. member brought NRC, publisher agreement" /></label>
      <div className="row"><button className="btn small" disabled={busy || !value.trim()} onClick={save}>{busy ? "Saving…" : "Save correction"}</button><button className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button></div>
      <p className="small muted">WIPO Connect is not changed. The correction waits under WIPO Connect → Corrections until it is made there.</p>
    </div>
  );
}

function CorrectionRow({ c, canAct, onChanged, showTarget }: { c: Correction; canAct: boolean; onChanged: () => void; showTarget?: boolean }) {
  const [err, setErr] = useState("");
  const act = async (a: "done" | "reject", note: string) => { setErr(""); try { await post(`/staff/wipo/corrections/${c.id}/${a}/`, { note }); onChanged(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); throw e; } };
  return (
    <div className="card boxed stack" style={{ padding: 14, gap: 6 }}>
      <div className="row spread"><b>{c.field_label}{showTarget && (c.party || c.work) ? <small className="muted"> · {c.party ? c.party.name : c.work?.title}</small> : null}</b><Badge status={CTONE[c.status] ?? "DRAFT"} label={c.status_label} /></div>
      <div className="small"><span className="muted">Now:</span> {c.current_value || "—"}</div>
      <div className="small"><span className="muted">Should be:</span> <b>{c.proposed_value}</b></div>
      {c.reason && <div className="small muted">{c.reason}</div>}
      <div className="small muted">{c.raised_by} · {day(c.raised_at)}{c.closed_at ? ` · closed by ${c.closed_by} ${day(c.closed_at)}${c.close_note ? `: ${c.close_note}` : ""}` : ""}</div>
      {err && <Alert kind="red">{err}</Alert>}
      {canAct && c.status === "OPEN" && (
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <ReasonButton label="Made in WIPO Connect" kind="" required={false} prompt="Note (optional)" onSubmit={(t) => act("done", t)} />
          <ReasonButton label="Not making it" prompt="Why is this correction not being made?" onSubmit={(t) => act("reject", t)} />
        </div>
      )}
    </div>
  );
}

/** One work as WIPO Connect holds it: titles, ISWC and every share. */
export function WorkView({ id, onClose, onMember }: { id: number; onClose: () => void; onMember?: (id: number) => void }) {
  const { me } = useStaff();
  const can = !!me?.areas.wipo_names;
  const { data: w, error, loading, reload } = useApi<Work>(`/staff/wipo/works/${id}/`);
  return (
    <SlideOver title={w?.title || "Work"} eyebrow={w ? `WIPO Connect work ${w.main_id || w.work_id}` : "Work"} onClose={onClose}>
      {loading && !w ? <p className="st-empty">One moment…</p> : error || !w ? <LoadError message={error} retry={reload} /> : (
        <div className="stack">
          <div className="kv-grid">
            <KV k="ISWC">{w.iswc}</KV>
            <KV k="Status">{w.status}</KV>
            <KV k="Registered">{day(w.registration_date)}</KV>
            <KV k="Other titles">{w.other_titles.join("; ")}</KV>
          </div>
          <h3>Writers and publishers</h3>
          {w.shares.length === 0 ? <p className="muted small">WIPO Connect has no shares on this work.</p> : w.shares.map((s, i) => (
            <div key={i} className="rec-row">
              <span><b>{s.member_id && onMember ? <button className="linklike" onClick={() => onMember(s.member_id!)}>{s.holder || `Name ${s.name_id}`}</button> : (s.holder || `Name ${s.name_id}`)}</b>
                <small className="muted">{ROLE[s.role] ?? s.role}{s.right_type ? ` · ${s.right_type}` : ""}{s.member_id ? " · ZAMCOPS member" : ""}</small></span>
              <b className="num">{s.share !== null ? `${Number(s.share).toLocaleString(undefined, { maximumFractionDigits: 2 })}%` : "—"}</b>
            </div>
          ))}
          <h3>Corrections</h3>
          {w.corrections.length === 0 && <p className="muted small">None recorded.</p>}
          {w.corrections.map((c) => <CorrectionRow key={c.id} c={c} canAct={can} onChanged={reload} />)}
          {can && <CorrectionForm kind="WORK" id={w.id} fields={w.fields} onSaved={reload} />}
          <p className="small muted">Copied from WIPO Connect {day(w.synced_at)}.</p>
        </div>
      )}
    </SlideOver>
  );
}

/** One ZAMCOPS member as WIPO Connect holds them: details, works and corrections. */
export function MemberView({ id, onClose }: { id: number; onClose: () => void }) {
  const { me } = useStaff();
  const can = !!me?.areas.wipo_names;
  const [tab, setTab] = useState("details"); const [work, setWork] = useState<number | null>(null); const [stmt, setStmt] = useState(false);
  const [wq, setWq] = useState("");
  const [current, setCurrent] = useState(id);
  const { data: m, error, loading, reload } = useApi<Member>(`/staff/wipo/members/${current}/`);
  const works = m ? m.works_list.filter((w) => !wq || w.title.toLowerCase().includes(wq.toLowerCase()) || w.iswc.includes(wq.trim())) : [];
  return (
    <SlideOver title={m?.name || "Member"} eyebrow={m ? `WIPO Connect member ${m.main_id || m.party_id}` : "Member"} onClose={onClose}>
      {loading && !m ? <p className="st-empty">One moment…</p> : error || !m ? <LoadError message={error} retry={reload} /> : (
        <div className="stack">
          <Tabs value={tab} onChange={setTab} items={[["details", "Details"], ["works", `Works (${m.works_list.length})`], ["corrections", `Corrections (${m.corrections.filter((c) => c.status === "OPEN").length})`]]} />
          {tab === "details" && (
            <>
              <div className="kv-grid">
                <KV k="Type">{m.type}</KV>
                <KV k="Society">{m.society}</KV>
                <KV k="Member since">{day(m.affiliation_start)}</KV>
                <KV k="IPI base">{m.ipi_base}</KV>
                {m.type === "Person" && <><KV k="Sex">{m.sex}</KV><KV k="Born">{m.birth_date ? `${day(m.birth_date)}${m.birth_place ? `, ${m.birth_place}` : ""}` : ""}</KV></>}
                {m.death_date && <KV k="Died">{day(m.death_date)}</KV>}
                <KV k="WIPO Connect status">{m.status}</KV>
              </div>
              <h3>Names</h3>
              {m.names.map((n) => <div key={n.id} className="rec-row"><span><b>{n.full_name || "(no name)"}</b><small className="muted">{n.ipi ? `IPI ${n.ipi}` : "No IPI name number"}</small></span><Badge status={n.match === "CONFIRMED" ? "VERIFIED" : "DRAFT"} label={n.match === "CONFIRMED" ? "Linked" : n.match_label} /></div>)}
              <h3>Contact</h3>
              {m.addresses.length === 0 && m.contacts.length === 0 && <p className="muted small">WIPO Connect has no address or contact for this member.</p>}
              {m.addresses.map((a, i) => <div key={`a${i}`} className="rec-row"><span><b>{a.text}</b><small className="muted">{a.type || "Address"}</small></span></div>)}
              {m.contacts.map((c, i) => <div key={`c${i}`} className="rec-row"><span><b>{c.value}</b><small className="muted">{contactKind(c.type)}{c.name ? ` · ${c.name}` : ""}</small></span></div>)}
              {m.identifiers.length > 0 && <><h3>Identifiers</h3><div className="kv-grid">{m.identifiers.map((x, i) => <KV key={i} k={x.type}>{x.value}</KV>)}</div></>}
              <h3>In the portal</h3>
              <div className="kv-grid">
                <KV k="Portal member">{m.member ? `${m.member.name}${m.member.number ? ` · ${m.member.number}` : ""}` : "Not linked yet: link under WIPO Connect → Match members"}</KV>
                <KV k="Past statements">{m.statement.lines ? `${m.statement.lines} line(s) · ${money(m.statement.total)}` : "None"}</KV>
              </div>
              {m.statement.lines > 0 && m.statement.name_id && <button className="btn small ghost" onClick={() => setStmt(true)}>See statement</button>}
              {can && <CorrectionForm kind="PARTY" id={m.id} fields={m.fields} onSaved={() => { reload(); setTab("corrections"); }} />}
              <p className="small muted">Copied from WIPO Connect {day(m.synced_at)}. The nightly copy keeps this up to date.</p>
            </>
          )}
          {tab === "works" && (
            <>
              <input className="input" type="search" placeholder="Search title or ISWC" aria-label="Search works" value={wq} onChange={(e) => setWq(e.target.value)} />
              {works.length === 0 ? <p className="muted small">{m.works_list.length ? "No work matches." : "WIPO Connect has no works with a share for this member."}</p> : works.map((w) => (
                <button key={w.id} className="pf-item" onClick={() => setWork(w.id)}>
                  <span className="pf-thumb" aria-hidden>♪</span>
                  <span><b>{w.title || "(untitled)"}</b><small>{[w.iswc, w.main_id].filter(Boolean).join(" · ")}</small>
                    <small className="role-line">{w.roles.map((r) => ROLE[r] ?? r).join(", ")}{w.shares.length ? ` · ${w.shares.map((s) => `${s.right_type} ${Number(s.share)}%`).join(", ")}` : ""}</small></span>
                  {w.status && w.status !== "VALID" ? <Badge status="PENDING" label={w.status} /> : null}
                </button>
              ))}
            </>
          )}
          {tab === "corrections" && (
            <>
              {m.corrections.length === 0 && <p className="muted small">No corrections recorded for this member&apos;s details. Corrections to a work are on that work.</p>}
              {m.corrections.map((c) => <CorrectionRow key={c.id} c={c} canAct={can} onChanged={reload} />)}
              {can && <CorrectionForm kind="PARTY" id={m.id} fields={m.fields} onSaved={reload} />}
            </>
          )}
        </div>
      )}
      {work !== null && <WorkView id={work} onClose={() => setWork(null)} onMember={(pid) => { setWork(null); setTab("details"); setCurrent(pid); }} />}
      {stmt && m?.statement.name_id && <HolderStatement nameId={m.statement.name_id} onClose={() => setStmt(false)} />}
    </SlideOver>
  );
}

/** ZAMCOPS members in WIPO Connect (open affiliation to society 133), searchable; each opens their details and works. */
export function WipoMembersList() {
  const [page, setPage] = useState(1); const [q, setQ] = useState(""); const [filter, setFilter] = useState(""); const [open, setOpen] = useState<number | null>(null);
  const f = filter === "N" || filter === "L" ? `&type=${filter}` : filter === "deceased" ? "&deceased=yes" : filter === "corrections" ? "&corrections=open" : "";
  const { data, error, loading, reload } = useApi<{ total: number; page: number; pages: number; results: Row[]; counts: { members: number; persons: number; companies: number; deceased: number; open_corrections: number } }>(
    `/staff/wipo/members/?page=${page}${f}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const c = data?.counts;
  return (
    <div className="stack">
      <input className="input" type="search" placeholder="Name, IPI or WIPO Connect ID" aria-label="Search WIPO Connect members" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      <Tabs value={filter} onChange={(v) => { setFilter(v); setPage(1); }} items={[["", `All${c ? ` (${c.members.toLocaleString()})` : ""}`], ["N", "People"], ["L", "Companies"], ["deceased", "Deceased"], ["corrections", `Open corrections${c ? ` (${c.open_corrections})` : ""}`]]} />
      {loading && !data ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
        <div className="pf-empty"><h2 className="st-h">{c?.members ? "Nobody matches" : "No members copied yet"}</h2>{!c?.members && <p className="st-empty">Members appear after the next copy from WIPO Connect.</p>}</div>
      ) : (
        <>
          <p className="muted small">{data.total.toLocaleString()} member(s)</p>
          {data.results.map((r) => (
            <button key={r.id} className="pf-item" onClick={() => setOpen(r.id)}>
              <span className="pf-thumb coin" aria-hidden>{(r.name || "?").charAt(0)}</span>
              <span><b>{r.name || "(no name)"}</b><small>{r.type}{r.ipi ? ` · IPI ${r.ipi}` : ""}{r.main_id ? ` · ${r.main_id}` : ""}</small>
                <small className="role-line">{r.works} work(s){r.affiliation_start ? ` · member since ${day(r.affiliation_start)}` : ""}{r.member ? ` · portal: ${r.member.name}` : ""}</small></span>
              <span className="row" style={{ gap: 6 }}>
                {r.deceased && <Badge status="DRAFT" label="Deceased" />}
                {r.open_corrections > 0 && <Badge status="PENDING" label={`${r.open_corrections} to fix`} />}
                {r.member && <Badge status="VERIFIED" label="Linked" />}
              </span>
            </button>
          ))}
          <Pager page={data.page} pages={data.pages} onPage={setPage} />
        </>
      )}
      {open !== null && <MemberView id={open} onClose={() => { setOpen(null); reload(); }} />}
    </div>
  );
}

/** Every correction waiting to be made in WIPO Connect, oldest first. */
export function CorrectionsQueue() {
  const { me } = useStaff();
  const can = !!me?.areas.wipo_names;
  const [status, setStatus] = useState("OPEN"); const [page, setPage] = useState(1);
  const [member, setMember] = useState<number | null>(null); const [work, setWork] = useState<number | null>(null);
  const { data, error, loading, reload } = useApi<{ total: number; page: number; pages: number; results: Correction[] }>(`/staff/wipo/corrections/?status=${status}&page=${page}`);
  return (
    <div className="stack">
      <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[["OPEN", "To make in WIPO Connect"], ["DONE", "Made"], ["REJECTED", "Not made"]]} />
      {loading && !data ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
        <div className="pf-empty"><h2 className="st-h">Nothing here</h2><p className="st-empty">{status === "OPEN" ? "No corrections are waiting. Record one from a member or a work under Members → WIPO Connect members." : "None yet."}</p></div>
      ) : (
        <>
          {data.results.map((c) => (
            <div key={c.id} className="stack" style={{ gap: 4 }}>
              <button className="linklike small" onClick={() => (c.party ? setMember(c.party.id) : c.work && setWork(c.work.id))}>
                {c.party ? `Member: ${c.party.name} (${c.party.main_id || "—"})` : c.work ? `Work: ${c.work.title} (${c.work.main_id || c.work.iswc || "—"})` : ""}</button>
              <CorrectionRow c={c} canAct={can} onChanged={reload} />
            </div>
          ))}
          <Pager page={data.page} pages={data.pages} onPage={setPage} />
        </>
      )}
      {member !== null && <MemberView id={member} onClose={() => { setMember(null); reload(); }} />}
      {work !== null && <WorkView id={work} onClose={() => { setWork(null); reload(); }} />}
    </div>
  );
}
