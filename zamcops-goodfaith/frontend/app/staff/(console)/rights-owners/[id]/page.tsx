"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { EditRow, RecordHeader, Section, initialsOf, type Editable } from "@/components/Record";
import { LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { useStaff } from "@/lib/staff";
import { GroupChips, GroupsSection, type Group } from "@/components/Groups";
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
  statement_name_id: number | null; corrections: Correction[]; groups: Group[];
  successors: { id: number; name: string; title: string; kind: string; email: string; phone: string; submitted_at: string | null; address: string; postal_address: string; id_number?: string; mobile_money?: string; bank?: string }[]; fields: Field[]; write_enabled: boolean; editable: Editable[];
};
type WorkRow = { id: number; work_id: number; main_id: string; title: string; other_titles: string[]; iswc: string; status: string; registration_date: string | null;
  holders: { holder: string; name_number: string; role: string; is_publisher: boolean; member_id: number | null }[]; open_corrections: number };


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
        <select className="input" aria-label="Sort by" value={sort} onChange={(e) => reset(setSort)(e.target.value)}><option value="title">Title A–Z</option><option value="-title">Title Z–A</option><option value="main_id">Main ID</option><option value="-main_id">Main ID, newest</option><option value="registered">Registered first</option><option value="-registered">Registered last</option></select>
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
                    <td data-label="Main ID" className="mono"><Link className="rowlink" href={`/staff/musical-works/${w.id}`} onClick={(e) => e.stopPropagation()}>{w.main_id || w.work_id}</Link></td>
                    <td data-label="Title"><b>{w.title || "(untitled)"}</b> <span className="chip">OT</span>{w.other_titles.slice(0, 2).map((t) => <span key={t} className="sub">{t} <span className="chip">AT</span></span>)}</td>
                    <td data-label="ISWC" className="mono">{w.iswc || <span className="muted">—</span>}</td>
                    <td data-label="Rights owners">{w.holders.map((h, i) => <span key={i} className="sub" style={{ marginTop: 0, color: h.member_id === owner.id ? "var(--ink)" : undefined, fontWeight: h.member_id === owner.id ? 600 : undefined }}>{h.holder} <span className="chip">{h.role || "—"}</span></span>)}</td>
                    <td data-label="Registered" className="nowrap">{day(w.registration_date)}</td>
                    <td data-label="Status"><span className="stack-col">{w.status && <span className={`dot ${w.status === "VALID" || w.status === "SYNC" ? "ok" : w.status === "CONFLICT" ? "bad" : ""}`}>{w.status.charAt(0) + w.status.slice(1).toLowerCase()}</span>}{w.open_corrections > 0 && <span className="dot warn">{w.open_corrections} to fix</span>}</span></td>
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
  const [note, setNote] = useState("");
  const [tab, setTab] = useState(() => (typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("tab")) || "main"); const [stmt, setStmt] = useState<number | undefined | null>(null);
  const { data: o, error, loading, reload } = useApi<Owner>(`/staff/wipo/members/${id}/`);
  if (loading && !o) return <p className="st-empty">One moment…</p>;
  if (error || !o) return <LoadError message={error ?? "Could not load this record."} retry={reload} />;
  const open = o.corrections.filter((c) => c.status === "OPEN").length;
  const person = o.type_code !== "L";
  const saved = (msg: string) => { setNote(msg); reload(); };
  const ed = (code: string) => o.editable.find((f) => f.code === code);
  const row = (code: string, extra?: { mono?: boolean; display?: ReactNode }) => {
    const f = ed(code);
    return f ? <EditRow key={code} f={f} kind="PARTY" id={o.id} canEdit={can} onSaved={saved} {...extra} /> : null;
  };
  const main = o.names[0];
  return (
    <div className="desk">
      <RecordHeader
        initials={initialsOf(o.name)} tone={person ? "copper" : "blue"}
        eyebrow={<><Link href="/staff/rights-owners">Rights owners</Link><span aria-hidden="true">/</span><span className="mono">{o.main_id || o.party_id}</span></>}
        title={o.name}
        chips={<>
          <span className="dot">{person ? "Natural person" : "Legal entity"}</span>
          {o.status && <span className={`dot ${o.status === "VALID" ? "ok" : o.status === "CONFLICT" ? "bad" : ""}`}>{o.status.charAt(0) + o.status.slice(1).toLowerCase()}</span>}
          {o.death_date && <span className="dot">Deceased {day(o.death_date)}</span>}
          <GroupChips groups={o.groups} />
          {open > 0 && <span className="dot warn">{open} correction{open === 1 ? "" : "s"} open</span>}
          {o.member ? <span className="dot ok">In portal · {o.member.name}</span> : <span className="dot">Not linked to a portal account</span>}
        </>}
        facts={[
          { label: "IPI name number", value: main?.ipi, mono: true },
          { label: "Name number", value: main?.main_id, mono: true },
          { label: "Member since", value: o.affiliation_start ? day(o.affiliation_start) : "" },
          { label: "Works", value: o.works.toLocaleString() },
          { label: "Earned (closed)", value: money(o.history_total) },
        ]}
        actions={o.member ? <Link className="btn small ghost" href={`/staff/applications/${o.member.id}`}>Open portal account</Link> : undefined}
      />
      {note && <p className="toast-ok" role="status">{note}</p>}
      <DeskTabs value={tab} onChange={setTab} items={[["main", "Main"], ["affiliations", `Affiliations (${o.affiliations.length})`], ["works", `Works (${o.works.toLocaleString()})`],
        ["history", `Distribution history (${o.history.length})`], ["corrections", `Corrections${open ? ` (${open})` : ""}`]]} />

      {tab === "main" && (
        <div className="rec-cols">
          <div>
            <Section title="Identity" hint={can ? (o.write_enabled ? "Press Edit on a line to change it in WIPO Connect." : "Press Edit to record a correction. Writing into WIPO Connect is switched off on this server.") : undefined}>
              {row("name")}
              {row("first_name")}
              {person && row("sex", { display: o.sex === "M" ? "Male" : o.sex === "F" ? "Female" : o.sex || undefined })}
              {row("birth_date", { display: o.birth_date ? day(o.birth_date) : undefined })}
              {person && row("death_date", { display: o.death_date ? day(o.death_date) : undefined })}
              {row("birth_place")}
              {row("ipi", { mono: true })}
            </Section>
            <Section title="Names" hint="Every name WIPO Connect holds for this rights owner" flush>
              <div className="desk-scroll"><table className="table"><thead><tr><th>Name</th><th>Type</th><th>Name number</th><th>IPI name number</th><th>Portal</th></tr></thead>
                <tbody>{o.names.map((n) => (
                  <tr key={n.id}><td data-label="Name"><b>{[n.first_name, n.name].filter(Boolean).join(" ")}</b></td><td data-label="Type"><span className="chip">{n.name_type || "—"}</span> <span className="muted small">{NAME_TYPE[n.name_type] ?? ""}</span></td>
                    <td data-label="Name number" className="mono">{n.main_id}</td><td data-label="IPI name number" className="mono">{n.ipi || <span className="muted">—</span>}</td><td data-label="Portal">{n.match === "CONFIRMED" ? <span className="dot ok">Linked</span> : <span className="muted small">{n.match_label}</span>}</td></tr>))}</tbody>
              </table></div>
            </Section>
          </div>
          <div>
            <Section title="Contact">
              {row("phone", { mono: true })}
              {row("email")}
              {row("address")}
            </Section>
            <GroupsSection groups={o.groups} base={`/staff/wipo/members/${o.id}/groups/`} canEdit={can} onChanged={() => reload()} />
            {o.successors.length > 0 && (
              <Section title="Successors (from KYC)" hint="People who answered the KYC form as this owner's successor. The owner's own details above are not changed.">
                {o.successors.map((x) => (
                  <dl key={x.id} className="kv-list" style={{ marginBottom: 10 }}>
                    <div><dt>Name</dt><dd><b>{x.name}</b>{x.title && <span className="muted small"> · {x.title}</span>}</dd></div>
                    <div><dt>Phone</dt><dd className="mono">{x.phone || "—"}</dd></div>
                    <div><dt>Email</dt><dd>{x.email || "—"}</dd></div>
                    <div><dt>Address</dt><dd>{[x.address, x.postal_address].filter(Boolean).join(" · ") || "—"}</dd></div>
                    {x.bank !== undefined && <>
                      <div><dt>ID (NRC / passport)</dt><dd className="mono">{x.id_number || "—"}</dd></div>
                      <div><dt>Mobile money</dt><dd className="mono">{x.mobile_money || "—"}</dd></div>
                      <div><dt>Bank</dt><dd>{x.bank || "—"}</dd></div>
                    </>}
                    <div><dt>Answered</dt><dd>{day(x.submitted_at)}</dd></div>
                  </dl>))}
              </Section>
            )}
            <Section title="Membership">
              <dl className="kv-list">
                <div><dt>Society</dt><dd>{o.society || "—"}</dd></div>
                <div><dt>Member since</dt><dd>{day(o.affiliation_start)}</dd></div>
                <div><dt>IPI base number</dt><dd className="mono">{o.ipi_base || "—"}</dd></div>
                <div><dt>WIPO Connect status</dt><dd>{o.status || "—"}</dd></div>
                {o.identifiers.filter((x) => x.type !== "IPBN").map((x, i) => <div key={i}><dt>{x.type}</dt><dd className="mono">{x.value}</dd></div>)}
              </dl>
            </Section>
            {can && <Section title="Something else is wrong?" hint="Shares, affiliations or anything not listed above"><div style={{ padding: "10px 0" }}><CorrectionForm kind="PARTY" id={o.id} fields={o.fields} onSaved={() => { reload(); setTab("corrections"); }} /></div></Section>}
            <p className="small muted">Last copied from WIPO Connect {day(o.synced_at)}.</p>
          </div>
        </div>
      )}

      {tab === "affiliations" && (
        <section className="desk-panel">
          <h2>Affiliations</h2>
          {o.affiliations.length === 0 ? <p className="muted small">None.</p> : (
            <div className="desk-scroll"><table className="table"><thead><tr><th>Society</th><th>Signature</th><th>Start</th><th>End</th><th>Share</th><th>Territory</th></tr></thead>
              <tbody>{o.affiliations.map((a, i) => <tr key={i}><td data-label="Society"><b>{a.society}</b></td><td data-label="Signature">{a.signature ? day(a.signature) : "—"}</td><td data-label="Start">{a.start ? day(a.start) : "—"}</td><td data-label="End">{a.end ? day(a.end) : <span className="chip ok">Open</span>}</td><td data-label="Share" className="num">{a.share ? `${a.share}%` : "—"}</td><td data-label="Territory" className="mono">{a.territory}</td></tr>)}</tbody>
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
                <tr key={h.id} className="click" onClick={() => setStmt(h.id)}><td data-label="Main ID" className="mono">{h.code}</td><td data-label="Name"><b>{h.name}</b></td><td data-label="Status">{h.status}</td><td data-label="Closed">{day(h.closed_date)}</td><td data-label="Works" className="num">{h.works}</td><td data-label="Lines" className="num">{h.lines}</td><td data-label="Net amount" className="num"><b>{money(h.total)}</b></td><td><button className="btn small ghost">Statement</button></td></tr>))}</tbody>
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
