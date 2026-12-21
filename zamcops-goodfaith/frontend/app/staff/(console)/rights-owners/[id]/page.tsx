"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { KV } from "@/components/StaffUi";
import { LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { useStaff } from "@/lib/staff";
import { HolderStatement, day, money } from "@/components/WipoBrowse";
import { CorrectionForm, CorrectionsTable, DeskPager, DeskTabs, NAME_TYPE, ROLE, SortTh, type Correction, type Field } from "@/components/WipoMembers";

type Owner = {
  id: number; party_id: number; main_id: string; name: string; type: string; type_code: string; status: string; society: string;
  affiliation_start: string | null; affiliation_end: string | null; birth_date: string | null; death_date: string | null; birth_place: string; sex: string; ipi_base: string;
  names: { id: number; name_id: number; full_name: string; name: string; first_name: string; name_type: string; main_id: string; ipi: string; match: string; match_label: string }[];
  international: string[]; addresses: { type: string; text: string }[]; contacts: { type: string; value: string; name: string }[]; identifiers: { type: string; value: string }[];
  affiliations: { society: string; start: string; end: string; signature: string; share: string; territory: string }[];
  works: number; member: { id: number; name: string; number: string | null } | null; synced_at: string;
  history: { id: number; code: string; name: string; status: string; closed_date: string | null; lines: number; works: number; total: string }[]; history_total: string;
  statement_name_id: number | null; corrections: Correction[]; fields: Field[];
};
type WorkRow = { id: number; work_id: number; main_id: string; title: string; other_titles: string[]; iswc: string; status: string; registration_date: string | null;
  holders: { holder: string; name_number: string; role: string; is_publisher: boolean; member_id: number | null }[]; open_corrections: number };

const contactKind = (t: string) => { const u = t.toUpperCase(); return u.includes("MAIL") ? "Email" : u.includes("WEB") ? "Website" : u.includes("FAX") ? "Fax" : u.includes("CELL") ? "Mobile" : "Phone"; };

function Works({ owner }: { owner: Owner }) {
  const router = useRouter();
  const [q, setQ] = useState(""); const [role, setRole] = useState(""); const [iswc, setIswc] = useState(""); const [sort, setSort] = useState("title");
  const [page, setPage] = useState(1); const [size, setSize] = useState(50);
  const { data, error, loading, reload } = useApi<{ total: number; page: number; pages: number; size: number; results: WorkRow[] }>(
    `/staff/wipo/works/?party=${owner.id}&page=${page}&size=${size}&sort=${sort}&role=${role}&iswc=${iswc}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const reset = <T,>(f: (v: T) => void) => (v: T) => { f(v); setPage(1); };
  return (
    <div className="stack">
      <div className="desk-tools">
        <input className="input grow" type="search" placeholder="Title, WIPO ID (133-…-W), ISWC, identifier or co-writer" aria-label="Search this owner's works" value={q} onChange={(e) => reset(setQ)(e.target.value)} />
        <select className="input" aria-label="Role" value={role} onChange={(e) => reset(setRole)(e.target.value)}><option value="">Any role</option>{["C", "A", "CA", "E", "AR", "AD", "SE"].map((r) => <option key={r} value={r}>{r} · {ROLE[r]}</option>)}</select>
        <select className="input" aria-label="ISWC" value={iswc} onChange={(e) => reset(setIswc)(e.target.value)}><option value="">Any ISWC</option><option value="yes">Has ISWC</option><option value="no">No ISWC</option></select>
      </div>
      {error && !data ? <LoadError message={error} retry={reload} /> : !data ? <p className="st-empty">One moment…</p> : (
        <>
          <DeskPager page={data.page} pages={data.pages} total={data.total} size={data.size} onPage={setPage} onSize={reset(setSize)} />
          <div className="desk-scroll" style={{ opacity: loading ? 0.6 : 1 }}>
            <table className="table">
              <thead><tr><SortTh label="Main ID" field="main_id" sort={sort} onSort={reset(setSort)} /><SortTh label="Title" field="title" sort={sort} onSort={reset(setSort)} /><th>ISWC</th><th>Rights owners</th><SortTh label="Registered" field="registered" sort={sort} onSort={reset(setSort)} /><th>Status</th></tr></thead>
              <tbody>
                {data.results.length === 0 && <tr><td colSpan={6} className="muted">No work matches.</td></tr>}
                {data.results.map((w) => (
                  <tr key={w.id} className="click" onClick={() => router.push(`/staff/musical-works/${w.id}`)}>
                    <td className="mono"><Link className="rowlink" href={`/staff/musical-works/${w.id}`} onClick={(e) => e.stopPropagation()}>{w.main_id || w.work_id}</Link></td>
                    <td><b>{w.title || "(untitled)"}</b> <span className="chip">OT</span>{w.other_titles.slice(0, 2).map((t) => <span key={t} className="sub">{t} <span className="chip">AT</span></span>)}</td>
                    <td className="mono">{w.iswc || <span className="muted">—</span>}</td>
                    <td>{w.holders.map((h, i) => <span key={i} className="sub" style={{ marginTop: 0, color: h.member_id === owner.id ? "var(--ink)" : undefined, fontWeight: h.member_id === owner.id ? 600 : undefined }}>{h.holder} <span className="chip">{h.role || "—"}</span></span>)}</td>
                    <td className="nowrap">{day(w.registration_date)}</td>
                    <td><span className="stack-col">{w.status && <span className={`dot ${w.status === "VALID" || w.status === "SYNC" ? "ok" : w.status === "CONFLICT" ? "bad" : ""}`}>{w.status.charAt(0) + w.status.slice(1).toLowerCase()}</span>}{w.open_corrections > 0 && <span className="dot warn">{w.open_corrections} to fix</span>}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

export default function RightsOwner() {
  const { id } = useParams<{ id: string }>();
  const { me } = useStaff();
  const can = !!me?.areas.wipo_names;
  const [tab, setTab] = useState(() => (typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("tab")) || "main"); const [stmt, setStmt] = useState<number | undefined | null>(null);
  const { data: o, error, loading, reload } = useApi<Owner>(`/staff/wipo/members/${id}/`);
  if (loading && !o) return <p className="st-empty">One moment…</p>;
  if (error || !o) return <LoadError message={error ?? "Could not load this record."} retry={reload} />;
  const open = o.corrections.filter((c) => c.status === "OPEN").length;
  const person = o.type_code !== "L";
  return (
    <div className="desk">
      <div className="desk-head">
        <div>
          <div className="small muted"><Link href="/staff/rights-owners">← Rights owners</Link></div>
          <h1>{o.name} <span className="muted mono" style={{ fontSize: "0.6em" }}>({o.main_id || o.party_id})</span></h1>
          <div className="sub row" style={{ gap: 6, flexWrap: "wrap" }}>
            <span className="chip">{person ? "Natural person" : "Legal entity"}</span>{o.status && <span className="chip ok">{o.status}</span>}
            {o.death_date && <span className="chip">Deceased {day(o.death_date)}</span>}{open > 0 && <span className="chip warn">{open} correction(s) open</span>}
            {o.member ? <span className="chip ok">Portal: {o.member.name}{o.member.number ? ` · ${o.member.number}` : ""}</span> : <span className="chip">Not linked to a portal member</span>}
          </div>
        </div>
        {o.member && <Link className="btn small ghost" href={`/staff/applications/${o.member.id}`}>Open portal member</Link>}
      </div>
      <DeskTabs value={tab} onChange={setTab} items={[["main", "Main"], ["affiliations", `Affiliations (${o.affiliations.length})`], ["works", `Works (${o.works.toLocaleString()})`],
        ["history", `Distribution history (${o.history.length})`], ["corrections", `Corrections${open ? ` (${open})` : ""}`]]} />

      {tab === "main" && (
        <>
          <section className="desk-panel">
            <h2>General information</h2>
            <div className="desk-grid">
              <KV k="Main ID"><span className="mono">{o.main_id}</span></KV>
              <KV k="Type">{person ? "Natural person" : "Legal entity"}</KV>
              {person && <KV k="Gender">{o.sex === "M" ? "Male" : o.sex === "F" ? "Female" : o.sex}</KV>}
              <KV k={person ? "Date of birth" : "Founded"}>{o.birth_date ? day(o.birth_date) : ""}</KV>
              {person && <KV k="Date of death">{o.death_date ? day(o.death_date) : ""}</KV>}
              <KV k="Place of birth">{o.birth_place}</KV>
              <KV k="Society">{o.society}</KV>
              <KV k="Member since">{day(o.affiliation_start)}</KV>
              <KV k="IPI base number"><span className="mono">{o.ipi_base}</span></KV>
              <KV k="WIPO Connect status">{o.status}</KV>
            </div>
          </section>
          <section className="desk-panel">
            <h2>Names</h2>
            <div className="desk-scroll">
              <table className="table"><thead><tr><th>IPI name</th><th>IPI first name</th><th>Type</th><th>Name number</th><th>IPI name number</th><th>Portal</th></tr></thead>
                <tbody>{o.names.map((n) => (
                  <tr key={n.id}><td><b>{n.name}</b></td><td>{n.first_name}</td><td><span className="chip">{n.name_type || "—"}</span> <span className="muted small">{NAME_TYPE[n.name_type] ?? ""}</span></td>
                    <td className="mono">{n.main_id}</td><td className="mono">{n.ipi || <span className="muted">—</span>}</td><td>{n.match === "CONFIRMED" ? <span className="chip ok">Linked</span> : <span className="muted small">{n.match_label}</span>}</td></tr>))}</tbody>
              </table>
            </div>
          </section>
          <section className="desk-panel">
            <h2>Contact</h2>
            {o.addresses.length === 0 && o.contacts.length === 0 ? <p className="muted small">WIPO Connect has no address or contact for this rights owner.</p> : (
              <div className="desk-scroll"><table className="table"><thead><tr><th>Kind</th><th>Type in WIPO Connect</th><th>Value</th></tr></thead>
                <tbody>
                  {o.addresses.map((a, i) => <tr key={`a${i}`}><td>Address</td><td>{a.type || "—"}</td><td>{a.text}</td></tr>)}
                  {o.contacts.map((c, i) => <tr key={`c${i}`}><td>{contactKind(c.type)}</td><td>{c.type || "—"}</td><td>{c.value}{c.name ? <span className="sub">{c.name}</span> : null}</td></tr>)}
                </tbody></table></div>
            )}
          </section>
          <section className="desk-panel">
            <h2>Identifiers</h2>
            {o.identifiers.length === 0 ? <p className="muted small">None.</p> : <div className="desk-grid">{o.identifiers.map((x, i) => <KV key={i} k={x.type}><span className="mono">{x.value}</span></KV>)}</div>}
          </section>
          {can && <CorrectionForm kind="PARTY" id={o.id} fields={o.fields} onSaved={() => { reload(); setTab("corrections"); }} />}
          <p className="small muted">Copied from WIPO Connect {day(o.synced_at)}. Anything wrong: record a correction; WIPO Connect itself is not changed from here.</p>
        </>
      )}

      {tab === "affiliations" && (
        <section className="desk-panel">
          <h2>Affiliations</h2>
          {o.affiliations.length === 0 ? <p className="muted small">None.</p> : (
            <div className="desk-scroll"><table className="table"><thead><tr><th>Society</th><th>Signature</th><th>Start</th><th>End</th><th>Share</th><th>Territory</th></tr></thead>
              <tbody>{o.affiliations.map((a, i) => <tr key={i}><td><b>{a.society}</b></td><td>{a.signature ? day(a.signature) : "—"}</td><td>{a.start ? day(a.start) : "—"}</td><td>{a.end ? day(a.end) : <span className="chip ok">Open</span>}</td><td className="num">{a.share ? `${a.share}%` : "—"}</td><td className="mono">{a.territory}</td></tr>)}</tbody>
            </table></div>
          )}
        </section>
      )}

      {tab === "works" && <Works owner={o} />}

      {tab === "history" && (
        <section className="desk-panel">
          <h2>Closed distributions</h2>
          {o.history.length === 0 ? <p className="muted small">No closed distribution paid this rights owner.</p> : (
            <div className="desk-scroll"><table className="table">
              <thead><tr><th>Main ID</th><th>Name</th><th>Status</th><th>Closed</th><th>Works</th><th>Lines</th><th>Net amount</th><th /></tr></thead>
              <tbody>{o.history.map((h) => (
                <tr key={h.id} className="click" onClick={() => setStmt(h.id)}><td className="mono">{h.code}</td><td><b>{h.name}</b></td><td>{h.status}</td><td>{day(h.closed_date)}</td><td className="num">{h.works}</td><td className="num">{h.lines}</td><td className="num"><b>{money(h.total)}</b></td><td><button className="btn small ghost">Statement</button></td></tr>))}</tbody>
              <tfoot><tr><td colSpan={6}>Total earned</td><td className="num">{money(o.history_total)}</td><td /></tr></tfoot>
            </table></div>
          )}
          {o.history.length > 0 && <p className="small"><button className="btn small ghost" onClick={() => setStmt(undefined)}>Full statement, all distributions</button></p>}
        </section>
      )}

      {tab === "corrections" && (
        <>
          <CorrectionsTable rows={o.corrections} canAct={can} onChanged={reload} />
          {can && <CorrectionForm kind="PARTY" id={o.id} fields={o.fields} onSaved={reload} />}
          <p className="small muted">Corrections to a work are recorded on that work, from the Works tab.</p>
        </>
      )}
      {stmt !== null && o.statement_name_id && <HolderStatement nameId={o.statement_name_id} distribution={stmt} onClose={() => setStmt(null)} />}
    </div>
  );
}
