"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { day } from "@/components/WipoBrowse";
import { DeskPager, ROLE, SortTh, useStored } from "@/components/WipoMembers";

type Row = { id: number; work_id: number; main_id: string; title: string; other_titles: string[]; iswc: string; status: string; registration_date: string | null;
  holders: { holder: string; name_number: string; role: string; is_publisher: boolean; member_id: number | null }[]; open_corrections: number };
type Resp = { total: number; page: number; pages: number; size: number; results: Row[]; statuses?: string[] };

/** Works that ZAMCOPS members hold in WIPO Connect, searchable by title, number or any rights owner. */
export default function MusicalWorks() {
  const router = useRouter();
  const [q, setQ] = useStored("mw-q", ""); const [status, setStatus] = useStored("mw-status", ""); const [iswc, setIswc] = useStored("mw-iswc", "");
  const [fix, setFix] = useStored("mw-fix", ""); const [sort, setSort] = useStored("mw-sort", "title");
  const [size, setSize] = useStored("mw-size", 50); const [page, setPage] = useStored("mw-page", 1);
  const { data, error, loading, reload } = useApi<Resp>(`/staff/wipo/works/?page=${page}&size=${size}&sort=${sort}&status=${encodeURIComponent(status)}&iswc=${iswc}${fix ? "&corrections=open" : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const reset = <T,>(f: (v: T) => void) => (v: T) => { f(v); setPage(1); };
  return (
    <div className="desk">
      <div className="desk-head">
        <div><h1>Musical works</h1><div className="sub">Works held by ZAMCOPS members in WIPO Connect{data ? ` · ${data.total.toLocaleString()} found` : ""}</div></div>
        <div className="row" style={{ gap: 8 }}><Link className="btn small ghost" href="/staff/rights-owners">Rights owners</Link><Link className="btn small ghost" href="/staff/wipo-corrections">Corrections</Link></div>
      </div>
      <div className="desk-panel desk-tools">
        <input className="input grow" type="search" placeholder="Title, WIPO ID (133-…-W), ISWC, identifier, rights owner name or name number" aria-label="Search works" value={q} onChange={(e) => reset(setQ)(e.target.value)} />
        <select className="input" aria-label="Status" value={status} onChange={(e) => reset(setStatus)(e.target.value)}><option value="">Any status</option>{(data?.statuses ?? []).map((s) => <option key={s} value={s}>{s}</option>)}</select>
        <select className="input" aria-label="ISWC" value={iswc} onChange={(e) => reset(setIswc)(e.target.value)}><option value="">Any ISWC</option><option value="yes">Has ISWC</option><option value="no">No ISWC</option></select>
        <select className="input" aria-label="Corrections" value={fix} onChange={(e) => reset(setFix)(e.target.value)}><option value="">All works</option><option value="open">With open corrections</option></select>
        <select className="input" aria-label="Sort by" value={sort} onChange={(e) => reset(setSort)(e.target.value)}><option value="title">Title A–Z</option><option value="-title">Title Z–A</option><option value="main_id">Main ID</option><option value="-main_id">Main ID, newest</option><option value="registered">Registered first</option><option value="-registered">Registered last</option></select>
        {(q || status || iswc || fix) && <button className="btn small ghost" onClick={() => { setQ(""); setStatus(""); setIswc(""); setFix(""); setPage(1); }}>Clear</button>}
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
                    <td data-label="Rights owners">{w.holders.map((h, i) => <span key={i} className="sub" style={{ marginTop: 0, fontWeight: h.member_id ? 600 : undefined }}>{h.holder} <span className="chip" title={ROLE[h.role] ?? ""}>{h.role || "—"}</span>{h.name_number ? <span className="muted mono small"> {h.name_number}</span> : null}</span>)}</td>
                    <td data-label="Registered" className="nowrap">{day(w.registration_date)}</td>
                    <td data-label="Status"><span className="stack-col">{w.status && <span className="dot">{w.status.charAt(0) + w.status.slice(1).toLowerCase()}</span>}{w.open_corrections > 0 && <span className="dot warn">{w.open_corrections} to fix</span>}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <DeskPager page={data.page} pages={data.pages} total={data.total} size={data.size} onPage={setPage} onSize={reset(setSize)} />
          <p className="small muted">Bold rights owners are ZAMCOPS members. Copied nightly from WIPO Connect; nothing here changes WIPO Connect.</p>
        </>
      )}
    </div>
  );
}
