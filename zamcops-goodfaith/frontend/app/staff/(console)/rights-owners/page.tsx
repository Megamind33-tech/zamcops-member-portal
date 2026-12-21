"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { day } from "@/components/WipoBrowse";
import { DeskPager, NAME_TYPE, SortTh, useStored } from "@/components/WipoMembers";

type Row = {
  id: number; party_id: number; main_id: string; name: string; type: string; type_code: string; names: { full_name: string; name_type: string; main_id: string; ipi: string }[];
  ipi: string; international: string[]; birth_date: string | null; death_date: string | null; society: string; affiliation_start: string | null; status: string;
  works: number; open_corrections: number; member: { id: number; name: string; number: string | null } | null;
};
type Resp = { total: number; page: number; pages: number; size: number; results: Row[]; statuses: string[];
  counts: { members: number; persons: number; companies: number; deceased: number; open_corrections: number } };

/** ZAMCOPS rights owners as WIPO Connect holds them: one row per party, every name and number visible, sortable and filterable. */
export default function RightsOwners() {
  const router = useRouter();
  const [q, setQ] = useStored("ro-q", ""); const [type, setType] = useStored("ro-type", ""); const [status, setStatus] = useStored("ro-status", "");
  const [flag, setFlag] = useStored("ro-flag", ""); const [sort, setSort] = useStored("ro-sort", "name");
  const [size, setSize] = useStored("ro-size", 50); const [page, setPage] = useStored("ro-page", 1);
  const flags = flag === "deceased" ? "&deceased=yes" : flag === "corrections" ? "&corrections=open" : flag === "linked" ? "&linked=yes" : flag === "unlinked" ? "&linked=no" : "";
  const { data, error, loading, reload } = useApi<Resp>(`/staff/wipo/members/?page=${page}&size=${size}&sort=${sort}&type=${type}&status=${encodeURIComponent(status)}${flags}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const reset = <T,>(f: (v: T) => void) => (v: T) => { f(v); setPage(1); };
  const c = data?.counts;
  return (
    <div className="desk">
      <div className="desk-head">
        <div><h1>Rights owners</h1>
          <div className="sub">ZAMCOPS members in WIPO Connect{c ? ` · ${c.members.toLocaleString()} in all · ${c.persons.toLocaleString()} people · ${c.companies.toLocaleString()} companies · ${c.deceased.toLocaleString()} deceased` : ""}</div></div>
        <div className="row" style={{ gap: 8 }}><Link className="btn small ghost" href="/staff/musical-works">Musical works</Link><Link className="btn small ghost" href="/staff/wipo-corrections">Corrections{c?.open_corrections ? ` (${c.open_corrections})` : ""}</Link></div>
      </div>
      <div className="desk-panel desk-tools">
        <input className="input grow" type="search" placeholder="Name, IPI name number, IPI base, WIPOCOS, main ID (133-…-R), name number (133-…-N), phone" aria-label="Search rights owners" value={q} onChange={(e) => reset(setQ)(e.target.value)} />
        <select className="input" aria-label="Type" value={type} onChange={(e) => reset(setType)(e.target.value)}><option value="">All types</option><option value="N">Natural persons</option><option value="L">Legal entities</option></select>
        <select className="input" aria-label="WIPO Connect status" value={status} onChange={(e) => reset(setStatus)(e.target.value)}><option value="">Any status</option>{data?.statuses.map((s) => <option key={s} value={s}>{s}</option>)}</select>
        <select className="input" aria-label="Show" value={flag} onChange={(e) => reset(setFlag)(e.target.value)}>
          <option value="">Everyone</option><option value="deceased">Deceased</option><option value="corrections">With open corrections</option><option value="linked">Linked to a portal member</option><option value="unlinked">Not linked to the portal</option>
        </select>
        {(q || type || status || flag) && <button className="btn small ghost" onClick={() => { setQ(""); setType(""); setStatus(""); setFlag(""); setPage(1); }}>Clear</button>}
      </div>
      {error && !data ? <LoadError message={error} retry={reload} /> : !data ? <p className="st-empty">One moment…</p> : (
        <>
          <DeskPager page={data.page} pages={data.pages} total={data.total} size={data.size} onPage={setPage} onSize={reset(setSize)} />
          <div className="desk-scroll" style={{ opacity: loading ? 0.6 : 1 }}>
            <table className="table">
              <thead><tr>
                <SortTh label="Main ID" field="main_id" sort={sort} onSort={reset(setSort)} />
                <th>International identifier</th>
                <SortTh label="Names" field="name" sort={sort} onSort={reset(setSort)} />
                <th>Name number</th><th>Type</th>
                <SortTh label="Birth / founded" field="birth" sort={sort} onSort={reset(setSort)} />
                <SortTh label="Member since" field="since" sort={sort} onSort={reset(setSort)} />
                <th>Works</th><th>Status</th>
              </tr></thead>
              <tbody>
                {data.results.length === 0 && <tr><td colSpan={9} className="muted">Nobody matches. {q && "Try part of the name, or the number without spaces."}</td></tr>}
                {data.results.map((r) => (
                  <tr key={r.id} className="click" onClick={() => router.push(`/staff/rights-owners/${r.id}`)}>
                    <td className="mono"><Link className="rowlink" href={`/staff/rights-owners/${r.id}`} onClick={(e) => e.stopPropagation()}>{r.main_id || r.party_id}</Link></td>
                    <td className="mono">{r.international.length ? r.international.map((x) => <span key={x} className="sub" style={{ marginTop: 0 }}>{x}</span>) : <span className="muted">—</span>}</td>
                    <td>{r.names.length ? r.names.map((n, i) => <span key={i} className={i ? "sub" : undefined} style={i ? undefined : { fontWeight: 600 }}>{n.full_name || "(no name)"} <span className="chip">{n.name_type || "—"}</span></span>) : <b>{r.name}</b>}
                      {r.member && <span className="sub">Portal: {r.member.name}</span>}</td>
                    <td className="mono">{r.names.map((n, i) => <span key={i} className="sub" style={{ marginTop: 0 }}>{n.ipi ? `${n.ipi} ` : ""}({n.main_id || "—"})</span>)}</td>
                    <td>{r.type_code}</td>
                    <td>{r.birth_date ? day(r.birth_date) : <span className="muted">—</span>}{r.death_date && <span className="sub">† {day(r.death_date)}</span>}</td>
                    <td>{day(r.affiliation_start)}<span className="sub">{r.society}</span></td>
                    <td className="num">{r.works}</td>
                    <td><span className="row" style={{ gap: 4, flexWrap: "wrap" }}>
                      {r.status && <span className={`chip ${r.status === "VALID" || r.status === "SYNC" ? "ok" : r.status === "CONFLICT" ? "bad" : ""}`}>{r.status}</span>}
                      {r.death_date && <span className="chip">Deceased</span>}
                      {r.open_corrections > 0 && <span className="chip warn">{r.open_corrections} to fix</span>}
                      {r.member && <span className="chip ok">In portal</span>}
                    </span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <DeskPager page={data.page} pages={data.pages} total={data.total} size={data.size} onPage={setPage} onSize={reset(setSize)} />
          <p className="small muted">Name types: {Object.entries(NAME_TYPE).slice(0, 3).map(([k, v]) => `${k} ${v}`).join(" · ")}. Copied nightly from WIPO Connect; nothing here changes WIPO Connect.</p>
        </>
      )}
    </div>
  );
}
