"use client";
import Link from "next/link";
import { useState } from "react";
import { Badge, LoadError } from "@/components/ui";
import { Pager } from "@/components/StaffUi";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Row = { id: number; name: string; publisher: string; publisher_number: string | null; status: string; status_label: string; songs: number; submitted: number; approved: number; rejected: number; submitted_at: string | null };

export default function Catalogues() {
  const [q, setQ] = useState(""); const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<Page<Row>>(`/staff/catalogues/?page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Publisher catalogues</b></div>
          <div className="fig num">{data ? data.total : "—"}</div>
          <div className="s">Works that publisher members have uploaded in bulk. Open a catalogue to review the songs one by one, or download its lists.</div>
        </div>
        <div className="pf-search"><input className="input" type="search" placeholder="Catalogue, publisher or member number" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
      </section>
      <section className="phone">
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No catalogues</h2><p className="st-empty">Nothing matches.</p></div>
        ) : (
          <>
            <table className="table">
              <thead><tr><th>Catalogue</th><th>Publisher</th><th>Songs</th><th>Waiting</th><th>Registered</th><th>Status</th></tr></thead>
              <tbody>{data.results.map((r) => (
                <tr key={r.id}>
                  <td data-label="Catalogue"><Link className="rowlink" href={`/staff/catalogues/${r.id}`}>{r.name}</Link>{r.submitted_at && <div className="small muted">Submitted {date(r.submitted_at)}</div>}</td>
                  <td data-label="Publisher">{r.publisher}<div className="small muted num">{r.publisher_number}</div></td>
                  <td data-label="Songs" className="num">{r.songs}</td><td data-label="Waiting" className="num">{r.submitted}</td><td data-label="Registered" className="num">{r.approved}</td>
                  <td data-label="Status"><Badge status={r.status} label={r.status_label} /></td>
                </tr>))}</tbody>
            </table>
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
    </div>
  );
}
