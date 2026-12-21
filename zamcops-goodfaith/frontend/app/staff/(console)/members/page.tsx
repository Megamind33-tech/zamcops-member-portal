"use client";
import Link from "next/link";
import { useState } from "react";
import { Pager, Tabs } from "@/components/StaffUi";
import { Badge, LoadError } from "@/components/ui";
import { download } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";
import { WipoRegister } from "@/components/WipoBrowse";

type Row = { id: number; name: string; stage_name: string; member_number: string | null; category_label: string; status: string; status_label: string;
  ipi_number: string; phone: string; email: string; registered_on: string | null; expires_on: string | null; works: number; wipo_linked: boolean };
type Counts = { ACTIVE: number; SUSPENDED: number; LAPSED: number; DECEASED: number; REGISTERED: number; ALL: number; no_ipi: number };

const day = (d: string | null) => (d ? new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");

export default function Members() {
  const [source, setSource] = useState<"portal" | "wipo" | "names">("portal");
  const [status, setStatus] = useState("ACTIVE");
  const [category, setCategory] = useState("");
  const [ipi, setIpi] = useState("");
  const [wipo, setWipo] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const filters = `status=${status}&category=${category}&ipi=${ipi}&wipo=${wipo}${q ? `&q=${encodeURIComponent(q)}` : ""}`;
  const { data, error, loading, reload } = useApi<Page<Row> & { counts: Counts }>(`/staff/members/?${filters}&page=${page}`);
  const reset = <T,>(f: (v: T) => void) => (v: T) => { f(v); setPage(1); };
  const c = data?.counts;
  return (
    <div className="phones">
      <section className="phone stack">
        <div className="st-card">
          <div className="row"><b>Members</b></div>
          <div className="fig num">{c ? c.ACTIVE : "—"}</div>
          <div className="s">active members{c ? ` · ${c.REGISTERED} registered in all` : ""}{c && c.no_ipi ? ` · ${c.no_ipi} active without an IPI` : ""}</div>
          <button className="st-card-btn" onClick={() => download(`/staff/members/export.csv?${filters}`, "zamcops-members.csv")}>Download this list (CSV)</button>
        </div>
        <Tabs value={source} onChange={(v) => setSource(v as "portal" | "wipo" | "names")} items={[["portal", "Registered in the portal"], ["wipo", "WIPO Connect members"], ["names", "All WIPO Connect names"]]} />
        {source === "portal" && <>
        <div className="pf-search"><input className="input" type="search" placeholder="Name, member number, IPI, phone, NRC" aria-label="Search members" value={q} onChange={(e) => reset(setQ)(e.target.value)} /></div>
        <Tabs value={status} onChange={reset(setStatus)} items={[["ACTIVE", "Active"], ["SUSPENDED", "Suspended"], ["LAPSED", "Lapsed"], ["DECEASED", "Deceased"], ["REGISTERED", "All registered"]]} />
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <select className="input" aria-label="Category" value={category} onChange={(e) => reset(setCategory)(e.target.value)} style={{ flex: 1 }}>
            <option value="">All categories</option><option value="COMPOSER">Composers</option><option value="AUTHOR">Authors</option><option value="PUBLISHER">Publishers</option>
          </select>
          <select className="input" aria-label="IPI" value={ipi} onChange={(e) => reset(setIpi)(e.target.value)} style={{ flex: 1 }}>
            <option value="">Any IPI</option><option value="yes">Has IPI</option><option value="no">No IPI yet</option>
          </select>
          <select className="input" aria-label="WIPO Connect" value={wipo} onChange={(e) => reset(setWipo)(e.target.value)} style={{ flex: 1 }}>
            <option value="">Any WIPO link</option><option value="yes">Linked to WIPO Connect</option><option value="no">Not linked</option>
          </select>
        </div>
        <p className="muted small">New applications waiting for review are under <Link href="/staff/applications">Applications</Link>.</p>
        </>}
        {source === "wipo" && <p className="muted small">ZAMCOPS members as WIPO Connect holds them (society 133, affiliation still open). Open a member to check their details and works, and record corrections. Corrections wait under <Link href="/staff/wipo">WIPO Connect</Link> → Corrections until they are made in WIPO Connect.</p>}
        {source === "names" && <p className="muted small">Every name in WIPO Connect, members of other societies included. Open a name to see their past statements. Link them to a portal member under <Link href="/staff/wipo">WIPO Connect</Link>.</p>}
      </section>
      <section className="phone">
        {source === "wipo" ? <p><Link className="btn" href="/staff/rights-owners">Open the rights owners register</Link></p> : source === "names" ? <WipoRegister /> : <>
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No members</h2><p className="st-empty">{q ? `No member matches “${q}”.` : "No member fits these filters."}</p></div>
        ) : (
          <>
            <table className="table">
              <thead><tr><th>Name</th><th>Category</th><th>IPI</th><th>Works</th><th>Status</th></tr></thead>
              <tbody>{data.results.map((r) => (
                <tr key={r.id}>
                  <td data-label="Name"><Link className="rowlink" href={`/staff/applications/${r.id}`}>{r.name}</Link>
                    <div className="small muted"><span className="mono">{r.member_number ?? "—"}</span>{r.stage_name ? ` · ${r.stage_name}` : ""}{r.registered_on ? ` · since ${day(r.registered_on)}` : ""}</div></td>
                  <td data-label="Category">{r.category_label}</td>
                  <td data-label="IPI" className="mono">{r.ipi_number || <span className="muted">not issued</span>}</td>
                  <td data-label="Works" className="num">{r.works}</td>
                  <td data-label="Status"><span className="row" style={{ gap: 6, justifyContent: "flex-end" }}><Badge status={r.status} label={r.status_label} />{r.wipo_linked && <Badge status="VERIFIED" label="WIPO" />}</span></td>
                </tr>))}</tbody>
            </table>
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
        </>}
      </section>
    </div>
  );
}
