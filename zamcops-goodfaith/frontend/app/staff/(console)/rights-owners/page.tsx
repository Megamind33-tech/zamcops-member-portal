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
        <select className="input" aria-label="Sort by" value={sort} onChange={(e) => reset(setSort)(e.target.value)}>
          <option value="name">Name A–Z</option><option value="-name">Name Z–A</option><option value="main_id">Main ID</option><option value="-main_id">Main ID, newest</option>
          <option value="since">Member longest</option><option value="-since">Member newest</option><option value="birth">Oldest first</option><option value="-birth">Youngest first</option>
        </select>
        {(q || type || status || flag) && <button className="btn small ghost" onClick={() => { setQ(""); setType(""); setStatus(""); setFlag(""); setPage(1); }}>Clear</button>}
      </div>
      {error && !data ? <LoadError message={error} retry={reload} /> : !data ? <p className="st-empty">One moment…</p> : (
        <>
          <DeskPager page={data.page} pages={data.pages} total={data.total} size={data.size} onPage={setPage} onSize={reset(setSize)} />
          <div className="desk-scroll" style={{ opacity: loading ? 0.6 : 1 }}>
            <table className="table">
              <thead><tr>
                <SortTh label="Rights owner" field="name" sort={sort} onSort={reset(setSort)} />
                <th>Identifiers</th>
                <th>Name numbers</th>
                <SortTh label="Born / founded" field="birth" sort={sort} onSort={reset(setSort)} />
                <SortTh label="Member since" field="since" sort={sort} onSort={reset(setSort)} />
                <th className="num">Works</th><th>Status</th>
              </tr></thead>
              <tbody>
                {data.results.length === 0 && <tr><td colSpan={7} className="muted">Nobody matches. {q && "Try part of the name, or the number without spaces."}</td></tr>}
                {data.results.map((r) => {
                  const main = r.names[0]; const company = r.type_code === "L";
                  const label = (main?.full_name || r.name || "?").trim();
                  const initials = label.split(/\s+/).filter((x) => /[A-Za-z]/.test(x)).slice(0, 2).map((x) => x[0]).join("").toUpperCase() || "#";
                  return (
                  <tr key={r.id} className="click" onClick={() => router.push(`/staff/rights-owners/${r.id}`)}>
                    <td data-label="Rights owner"><div className="who">
                      <span className={`av${company ? " co" : ""}`} aria-hidden="true">{initials}</span>
                      <div>
                        <Link className="nm rowlink" href={`/staff/rights-owners/${r.id}`} onClick={(e) => e.stopPropagation()}>{label || "(no name)"}</Link> {main?.name_type && <span className="chip" title={NAME_TYPE[main.name_type] ?? ""}>{main.name_type}</span>}
                        <span className="mid">{r.main_id || r.party_id}</span>
                        {r.names.slice(1, 3).map((n, i) => <span key={i} className="alt">{n.full_name} <span className="chip" title={NAME_TYPE[n.name_type] ?? ""}>{n.name_type || "—"}</span></span>)}
                        {r.names.length > 3 && <span className="alt">+{r.names.length - 3} more names</span>}
                        
                        {r.member && <span className="portal">● In portal · {r.member.name}</span>}
                      </div>
                    </div></td>
                    <td data-label="Identifiers">{r.international.length ? r.international.map((x) => { const [k, ...v] = x.split(":"); return <div key={x} className="idpair"><span className="k">{k}</span><span className="v">{v.join(":").trim() || "—"}</span></div>; }) : <span className="muted">—</span>}</td>
                    <td data-label="Name numbers">{r.names.slice(0, 3).map((n, i) => <div key={i} className="idpair"><span className="k">{n.ipi ? "IPI" : "No IPI"}</span><span className="v">{n.ipi || ""} <span className="muted">{n.main_id}</span></span></div>)}</td>
                    <td data-label="Born / founded" className="nowrap">{r.birth_date ? day(r.birth_date) : <span className="muted">—</span>}{r.death_date && <span className="sub">† {day(r.death_date)}</span>}</td>
                    <td data-label="Member since" className="nowrap">{day(r.affiliation_start)}<span className="sub">{r.society}</span></td>
                    <td data-label="Works" className={`num big${r.works ? "" : " zero"}`}>{r.works}</td>
                    <td data-label="Status"><div className="stack-col">
                      {r.status && <span className={`dot ${r.status === "VALID" || r.status === "SYNC" ? "ok" : r.status === "CONFLICT" ? "bad" : ""}`}>{r.status.charAt(0) + r.status.slice(1).toLowerCase()}</span>}
                      {r.death_date && <span className="dot">Deceased</span>}
                      {r.open_corrections > 0 && <span className="dot warn">{r.open_corrections} to fix</span>}
                    </div></td>
                  </tr>
                );})}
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
