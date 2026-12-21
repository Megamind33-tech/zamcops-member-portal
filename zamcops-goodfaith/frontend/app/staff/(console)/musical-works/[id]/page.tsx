"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { KV } from "@/components/StaffUi";
import { LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { useStaff } from "@/lib/staff";
import { day, money } from "@/components/WipoBrowse";
import { CorrectionForm, CorrectionsTable, DeskTabs, ROLE, type Correction, type Field } from "@/components/WipoMembers";

type Work = { id: number; work_id: number; main_id: string; title: string; other_titles: string[]; iswc: string; identifiers: { type: string; value: string }[];
  dates: { type: string; date: string }[]; status: string; registration_date: string | null; synced_at: string; right_types: string[];
  ownership: { holder: string; name_number: string; role: string; is_publisher: boolean; member_id: number | null; shares: Record<string, string> }[];
  totals: Record<string, string>; history: { code: string; name: string; closed_date: string | null; lines: number; total: string }[];
  corrections: Correction[]; fields: Field[] };

export default function MusicalWork() {
  const { id } = useParams<{ id: string }>();
  const { me } = useStaff();
  const can = !!me?.areas.wipo_names;
  const [tab, setTab] = useState("main");
  const { data: w, error, loading, reload } = useApi<Work>(`/staff/wipo/works/${id}/`);
  if (loading && !w) return <p className="st-empty">One moment…</p>;
  if (error || !w) return <LoadError message={error ?? "Could not load this work."} retry={reload} />;
  const open = w.corrections.filter((c) => c.status === "OPEN").length;
  return (
    <div className="desk">
      <div className="desk-head">
        <div>
          <div className="small muted"><Link href="/staff/musical-works">← Musical works</Link></div>
          <h1>{w.title || "(untitled)"} <span className="muted mono" style={{ fontSize: "0.6em" }}>({w.main_id || w.work_id})</span></h1>
          <div className="sub row" style={{ gap: 6, flexWrap: "wrap" }}>{w.status && <span className="chip">{w.status}</span>}{w.iswc && <span className="chip ok">{w.iswc}</span>}{open > 0 && <span className="chip warn">{open} correction(s) open</span>}</div>
        </div>
      </div>
      <DeskTabs value={tab} onChange={setTab} items={[["main", "Main"], ["ownership", `Ownership (${w.ownership.length})`], ["history", `Distribution history (${w.history.length})`], ["corrections", `Corrections${open ? ` (${open})` : ""}`]]} />
      {tab === "main" && (
        <>
          <section className="desk-panel"><h2>General information</h2>
            <div className="desk-grid">
              <KV k="Main ID"><span className="mono">{w.main_id}</span></KV><KV k="WIPO ID"><span className="mono">{String(w.work_id)}</span></KV>
              <KV k="ISWC"><span className="mono">{w.iswc}</span></KV><KV k="Status">{w.status}</KV><KV k="Registered">{w.registration_date ? day(w.registration_date) : ""}</KV>
            </div>
          </section>
          <section className="desk-panel"><h2>Titles</h2>
            <div className="desk-scroll"><table className="table"><thead><tr><th>Title</th><th>Type</th></tr></thead>
              <tbody><tr><td><b>{w.title}</b></td><td><span className="chip">OT</span> Original title</td></tr>{w.other_titles.map((t) => <tr key={t}><td>{t}</td><td><span className="chip">AT</span> Alternative title</td></tr>)}</tbody></table></div>
          </section>
          <section className="desk-panel"><h2>Identifiers</h2>
            {w.identifiers.length === 0 ? <p className="muted small">None.</p> : <div className="desk-grid">{w.identifiers.map((x, i) => <KV key={i} k={x.type}><span className="mono">{x.value}</span></KV>)}</div>}
          </section>
          <section className="desk-panel"><h2>Dates</h2>
            {w.dates.length === 0 ? <p className="muted small">None.</p> : <div className="desk-grid">{w.dates.map((x, i) => <KV key={i} k={x.type}>{day(x.date)}</KV>)}</div>}
          </section>
          <p className="small muted">Copied from WIPO Connect {day(w.synced_at)}. Anything wrong: record a correction; WIPO Connect itself is not changed from here.</p>
        </>
      )}
      {tab === "ownership" && (
        <section className="desk-panel"><h2>Ownership view</h2>
          {w.ownership.length === 0 ? <p className="muted small">WIPO Connect holds no ownership for this work.</p> : (
            <div className="desk-scroll"><table className="table">
              <thead><tr><th>#</th><th>Name</th><th>Name number</th><th>Role</th>{w.right_types.map((rt) => <th key={rt} className="num">{rt} %</th>)}</tr></thead>
              <tbody>{w.ownership.map((o, i) => (
                <tr key={i}><td>{i + 1}</td>
                  <td>{o.member_id ? <Link className="rowlink" href={`/staff/rights-owners/${o.member_id}`}><b>{o.holder}</b></Link> : o.holder}{o.is_publisher && <span className="chip">Publisher</span>}</td>
                  <td className="mono">{o.name_number || "—"}</td><td><span className="chip">{o.role || "—"}</span> <span className="muted small">{ROLE[o.role] ?? ""}</span></td>
                  {w.right_types.map((rt) => <td key={rt} className="num">{o.shares[rt] ?? "—"}</td>)}</tr>))}</tbody>
              <tfoot><tr><td colSpan={4}>Total</td>{w.right_types.map((rt) => <td key={rt} className={`num ${Number(w.totals[rt]) === 100 ? "" : "warn"}`}>{w.totals[rt]}</td>)}</tr></tfoot>
            </table></div>
          )}
          <p className="small muted">Linked names are ZAMCOPS members; open one to see their record.</p>
        </section>
      )}
      {tab === "history" && (
        <section className="desk-panel"><h2>Distribution history</h2>
          {w.history.length === 0 ? <p className="muted small">No distribution paid this work.</p> : (
            <div className="desk-scroll"><table className="table"><thead><tr><th>Main ID</th><th>Name</th><th>Closed</th><th>Lines</th><th className="num">Amount</th></tr></thead>
              <tbody>{w.history.map((h) => <tr key={h.code}><td className="mono">{h.code}</td><td>{h.name}</td><td>{day(h.closed_date)}</td><td className="num">{h.lines}</td><td className="num">{money(h.total)}</td></tr>)}</tbody></table></div>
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
