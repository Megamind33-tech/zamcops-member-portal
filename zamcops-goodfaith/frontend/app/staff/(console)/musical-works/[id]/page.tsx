"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { EditRow, RecordHeader, Section, type Editable } from "@/components/Record";
import { WorkForm, type Sharing } from "@/components/WorkEdit";
import { post } from "@/lib/api";
import { LoadError, Loading } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { useStaff } from "@/lib/staff";
import { day, money } from "@/components/WipoBrowse";
import { CorrectionForm, CorrectionsTable, DeskTabs, ROLE, type Correction, type Field } from "@/components/WipoMembers";

type Work = { id: number; work_id: number; main_id: string; title: string; other_titles: string[]; iswc: string; identifiers: { type: string; value: string }[];
  dates: { type: string; date: string }[]; status: string; registration_date: string | null; synced_at: string; right_types: string[]; sharing: Sharing; shares_direct: boolean;
  ownership: { holder: string; name_number: string; role: string; is_publisher: boolean; member_id: number | null; shares: Record<string, string> }[];
  totals: Record<string, string>; history: { code: string; name: string; closed_date: string | null; lines: number; total: string }[];
  corrections: Correction[]; fields: Field[]; write_enabled: boolean; editable: Editable[] };

export default function MusicalWork() {
  const { id } = useParams<{ id: string }>();
  const { me } = useStaff();
  const can = !!me?.areas.wipo_names;
  const [tab, setTab] = useState("main"); const [note, setNote] = useState(""); const [shares, setShares] = useState(false);
  const { data: w, error, loading, reload } = useApi<Work>(`/staff/wipo/works/${id}/`);
  if (loading && !w) return <Loading />;
  if (error || !w) return <LoadError message={error ?? "Could not load this work."} retry={reload} />;
  const open = w.corrections.filter((c) => c.status === "OPEN").length;
  const saved = (msg: string) => { setNote(msg); reload(); };
  const ed = (code: string) => w.editable.find((f) => f.code === code);
  const members = w.ownership.filter((o) => o.member_id).length;
  return (
    <div className="desk">
      <RecordHeader
        initials="♪" tone="blue"
        eyebrow={<><Link href="/staff/musical-works">Musical works</Link><span aria-hidden="true">/</span><span className="mono">{w.main_id || w.work_id}</span></>}
        title={w.title || "(untitled)"}
        chips={<>
          {w.status && <span className={`dot ${w.status === "VALID" ? "ok" : w.status === "CONFLICT" ? "bad" : ""}`}>{w.status.charAt(0) + w.status.slice(1).toLowerCase()}</span>}
          {w.iswc ? <span className="dot ok">ISWC {w.iswc}</span> : <span className="dot warn">No ISWC</span>}
          {open > 0 && <span className="dot warn">{open} correction{open === 1 ? "" : "s"} open</span>}
        </>}
        facts={[
          { label: "WIPO ID", value: String(w.work_id), mono: true },
          { label: "Registered", value: w.registration_date ? day(w.registration_date) : "" },
          { label: "Rights owners", value: `${w.ownership.length} · ${members} ZAMCOPS` },
          { label: "Paid (closed)", value: money(String(w.history.reduce((t, h) => t + Number(h.total), 0))) },
        ]}
      />
      {note && <p className="toast-ok" role="status">{note}</p>}
      <DeskTabs value={tab} onChange={setTab} items={[["main", "Main"], ["ownership", `Ownership (${w.ownership.length})`], ["history", `Distribution history (${w.history.length})`], ["corrections", `Corrections${open ? ` (${open})` : ""}`]]} />
      {tab === "main" && (
        <div className="rec-cols">
          <div>
            <Section title="Work" hint={can ? (w.write_enabled ? "Press Edit on a line to change it in WIPO Connect." : "Press Edit to record a correction. Writing into WIPO Connect is switched off on this server.") : undefined}>
              {ed("title") && <EditRow f={ed("title")!} kind="WORK" id={w.id} canEdit={can} onSaved={saved} />}
              {ed("iswc") && <EditRow f={ed("iswc")!} kind="WORK" id={w.id} canEdit={can} onSaved={saved} mono />}
              {ed("other_titles") && <EditRow f={ed("other_titles")!} kind="WORK" id={w.id} canEdit={can} onSaved={saved} />}
            </Section>
            <Section title="Titles" flush>
              <div className="desk-scroll"><table className="table"><thead><tr><th>Title</th><th>Type</th></tr></thead>
                <tbody><tr><td data-label="Title"><b>{w.title}</b></td><td data-label="Type"><span className="chip">OT</span> Original title</td></tr>{w.other_titles.map((t) => <tr key={t}><td data-label="Title">{t}</td><td data-label="Type"><span className="chip">AT</span> Alternative title</td></tr>)}</tbody></table></div>
            </Section>
          </div>
          <div>
            <Section title="Identifiers">
              {w.identifiers.length === 0 ? <p className="muted small">None.</p> : <dl className="kv-list">{w.identifiers.map((x, i) => <div key={i}><dt>{x.type}</dt><dd className="mono">{x.value}</dd></div>)}</dl>}
            </Section>
            <Section title="Dates">
              {w.dates.length === 0 ? <p className="muted small">None.</p> : <dl className="kv-list">{w.dates.map((x, i) => <div key={i}><dt>{x.type}</dt><dd>{day(x.date)}</dd></div>)}</dl>}
            </Section>
            <p className="small muted">Last copied from WIPO Connect {day(w.synced_at)}.</p>
          </div>
        </div>
      )}
      {tab === "ownership" && (
        <section className="desk-panel"><h2>Ownership view</h2>
          {w.ownership.length === 0 ? <p className="muted small">WIPO Connect holds no ownership for this work.</p> : (
            <div className="desk-scroll"><table className="table">
              <thead><tr><th>#</th><th>Name</th><th>Name number</th><th>Role</th>{w.right_types.map((rt) => <th key={rt} className="num">{rt} %</th>)}</tr></thead>
              <tbody>{w.ownership.map((o, i) => (
                <tr key={i}><td data-label="#">{i + 1}</td>
                  <td data-label="Name">{o.member_id ? <Link className="rowlink" href={`/staff/rights-owners/${o.member_id}`}><b>{o.holder}</b></Link> : o.holder}{o.is_publisher && <span className="chip">Publisher</span>}</td>
                  <td data-label="Name number" className="mono">{o.name_number || "—"}</td><td data-label="Role"><span className="chip">{o.role || "—"}</span> <span className="muted small">{ROLE[o.role] ?? ""}</span></td>
                  {w.right_types.map((rt) => <td data-label={`${rt} %`} key={rt} className="num">{o.shares[rt] ?? "—"}</td>)}</tr>))}</tbody>
              <tfoot><tr><td colSpan={4}>Total</td>{w.right_types.map((rt) => <td data-label={`${rt} %`} key={rt} className={`num ${Number(w.totals[rt]) === 100 ? "" : "warn"}`}>{w.totals[rt]}</td>)}</tr></tfoot>
            </table></div>
          )}
          {can && (shares ? <WorkForm only="shares" start={{ title: w.title, other_titles: w.other_titles, sharing: w.sharing }} label={w.shares_direct ? "Save to WIPO Connect" : "Record the new shares"} reasonHint="e.g. publisher agreement of 3 March" onCancel={() => setShares(false)}
            onSave={async (c, reason) => { const r = await post<{ written: boolean }>("/staff/wipo/edit/", { kind: "WORK", id: w.id, field: "shares", value: c.shares, reason }); setShares(false); saved(r.written ? "Writers and shares saved in WIPO Connect. It now recalculates who is paid." : "New writers and shares recorded. Make them in WIPO Connect, then mark them made under Corrections."); }} />
            : <div><button className="btn small" onClick={() => setShares(true)}>Change writers and shares</button></div>)}
          <p className="small muted">Linked names are ZAMCOPS members; open one to see their record.</p>
        </section>
      )}
      {tab === "history" && (
        <section className="desk-panel"><h2>Distribution history</h2>
          {w.history.length === 0 ? <p className="muted small">No distribution paid this work.</p> : (
            <div className="desk-scroll"><table className="table"><thead><tr><th>Main ID</th><th>Name</th><th>Closed</th><th>Lines</th><th className="num">Amount</th></tr></thead>
              <tbody>{w.history.map((h) => <tr key={h.code}><td data-label="Main ID" className="mono">{h.code}</td><td data-label="Name">{h.name}</td><td data-label="Closed">{day(h.closed_date)}</td><td data-label="Lines" className="num">{h.lines}</td><td data-label="Amount" className="num">{money(h.total)}</td></tr>)}</tbody></table></div>
          )}
        </section>
      )}
      {tab === "corrections" && (
        <>
          <CorrectionsTable rows={w.corrections} canAct={can} onChanged={reload} />
          {can && <CorrectionForm kind="WORK" id={w.id} fields={w.fields} onSaved={reload} />}
        </>
      )}
    </div>
  );
}
