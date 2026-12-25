"use client";
import Link from "next/link";
import { useState } from "react";
import { Pager, Tabs } from "@/components/StaffUi";
import { Badge, LoadError, Loading, Empty } from "@/components/ui";
import { download } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useStaff, type Page } from "@/lib/staff";
import { WipoRegister } from "@/components/WipoBrowse";

type Row = { id: number; name: string; stage_name: string; member_number: string | null; category_label: string; status: string; status_label: string;
  ipi_number: string; phone: string; email: string; registered_on: string | null; joined_on: string | null; expires_on: string | null; works: number; wipo_works: number; wipo_linked: boolean; waiting: string };
type Counts = { MEMBERS: number; WAITING: number; ACTIVE: number; SUSPENDED: number; LAPSED: number; DECEASED: number; REGISTERED: number; ALL: number; no_ipi: number };

const day = (d: string | null) => (d ? new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—");

export default function Members() {
  const { me } = useStaff();
  const [source, setSource] = useState<"portal" | "wipo" | "names">("portal");
  const [status, setStatus] = useState("MEMBERS");
  const [category, setCategory] = useState("");
  const [ipi, setIpi] = useState("");
  const [wipo, setWipo] = useState("");
  const [details, setDetails] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const filters = `status=${status}&category=${category}&ipi=${ipi}&wipo=${wipo}&details=${details}${q ? `&q=${encodeURIComponent(q)}` : ""}`;
  const { data, error, loading, reload } = useApi<Page<Row> & { counts: Counts }>(`/staff/members/?${filters}&page=${page}`);
  const reset = <T,>(f: (v: T) => void) => (v: T) => { f(v); setPage(1); };
  const c = data?.counts;
  return (
    <div className="page">
      <section className="panel stack">
        <div className="top">
          <div className="row"><h1>Members</h1></div>
          <div className="fig num">{c ? c.MEMBERS : "—"}</div>
          <div className="s">members{c?.WAITING ? ` · ${c.WAITING} claimed and paid, one step left` : ""}{c ? ` · ${c.REGISTERED} registered in all` : ""}{c && c.no_ipi ? ` · ${c.no_ipi} active without an IPI` : ""}</div>
          <button className="btn" onClick={() => download(`/staff/members/export.csv?${filters}`, "zamcops-members.csv")}>Download this list (CSV)</button>
        </div>
        {me?.areas.wipo && <Tabs value={source} onChange={(v) => setSource(v as "portal" | "wipo" | "names")} items={[["portal", "Registered in the portal"], ["wipo", "WIPO Connect members"], ["names", "All WIPO Connect names"]]} />}
        {source === "portal" && <>
        <div className="search"><input className="input" type="search" placeholder="Name, member number, IPI, phone, NRC" aria-label="Search members" value={q} onChange={(e) => reset(setQ)(e.target.value)} /></div>
        <Tabs value={status} onChange={reset(setStatus)} items={[["MEMBERS", "Members"], ["SUSPENDED", "Suspended"], ["LAPSED", "Lapsed"], ["DECEASED", "Deceased"], ["REGISTERED", "All registered"]]} />
        <div className="pick3">
          <select className="input" aria-label="Category" value={category} onChange={(e) => reset(setCategory)(e.target.value)}>
            <option value="">All categories</option><option value="COMPOSER">Composers</option><option value="AUTHOR">Authors</option><option value="PUBLISHER">Publishers</option>
          </select>
          <select className="input" aria-label="IPI" value={ipi} onChange={(e) => reset(setIpi)(e.target.value)}>
            <option value="">Any IPI</option><option value="yes">Has IPI</option><option value="no">No IPI yet</option>
          </select>
          <select className="input" aria-label="WIPO Connect" value={wipo} onChange={(e) => reset(setWipo)(e.target.value)}>
            <option value="">Any WIPO link</option><option value="yes">Linked to WIPO Connect</option><option value="no">Not linked</option>
          </select>
          <select className="input" aria-label="Details" value={details} onChange={(e) => reset(setDetails)(e.target.value)}>
            <option value="">Any details</option><option value="missing">Details or documents missing</option>
          </select>
        </div>
        <p className="muted small">New applications waiting for review are under <Link href="/staff/applications">Applications</Link>. See who has claimed their account, and who is stuck, under <Link href="/staff/claimed-accounts">Claimed accounts</Link>.</p>
        </>}
        {source === "wipo" && <p className="muted small">ZAMCOPS members as WIPO Connect holds them (society 133, affiliation still open). Open a member to check their details and works, and record corrections. Corrections wait under <Link href="/staff/wipo-corrections">Corrections</Link> until they are made in WIPO Connect.</p>}
        {source === "names" && <p className="muted small">Every name in WIPO Connect, members of other societies included. Open a name to see their past statements. Link them to a portal member under <Link href="/staff/wipo">WIPO Connect</Link>.</p>}
      </section>
      <section className="panel">
        {source === "wipo" ? <p><Link className="btn" href="/staff/rights-owners">Open the rights owners register</Link></p> : source === "names" ? <WipoRegister /> : <>
        {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <Empty title="No members">{q ? `No member matches “${q}”.` : "No member fits these filters."}</Empty>
        ) : (
          <>
            <table className="table">
              <thead><tr><th>Name</th><th>Category</th><th>Registered with ZAMCOPS</th><th>IPI</th><th>Works</th><th>Status</th></tr></thead>
              <tbody>{data.results.map((r) => (
                <tr key={r.id}>
                  <td data-label="Name"><Link className="rowlink" href={`/staff/applications/${r.id}`}>{r.name}</Link>
                    <div className="small muted"><span className="mono">{r.member_number ?? "—"}</span>{r.stage_name ? ` · ${r.stage_name}` : ""}</div></td>
                  <td data-label="Category">{r.category_label}</td>
                  <td data-label="Registered with ZAMCOPS">{r.joined_on ? day(r.joined_on) : <span className="muted">not recorded</span>}{r.registered_on && r.registered_on !== r.joined_on && <div className="small muted">portal {day(r.registered_on)}</div>}</td>
                  <td data-label="IPI" className="mono">{r.ipi_number || <span className="muted">not issued</span>}</td>
                  <td data-label="Works" className="num">{r.wipo_linked ? <>{r.wipo_works.toLocaleString()} <span className="small muted">in WIPO Connect</span><div className="small muted">{r.works} in the portal</div></> : r.works}</td>
                  <td data-label="Status"><span className="row tight"><Badge status={r.waiting ? "PENDING" : r.status} label={r.waiting || r.status_label} />{r.wipo_linked && <Badge status="VERIFIED" label="WIPO" />}</span></td>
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
