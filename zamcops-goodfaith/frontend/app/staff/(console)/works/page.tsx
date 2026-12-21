"use client";
import Link from "next/link";
import { useState } from "react";
import { Badge, LoadError } from "@/components/ui";
import { Pager, Tabs } from "@/components/StaffUi";
import { download } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Row = { id: number; reference: string; title: string; status: string; status_label: string; submitted_by: string; submitted_at: string | null; duplicate: boolean; disputed: boolean; ownership: string; catalogue: string | null };

export default function Works() {
  const [status, setStatus] = useState("SUBMITTED");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<Page<Row>>(`/staff/works/?status=${status}&page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const label = ({ SUBMITTED: "waiting for review, oldest first", APPROVED: "approved works", REJECTED: "sent back", ALL: "works" } as Record<string, string>)[status];
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Works</b></div>
          <div className="fig num">{data ? data.total : "—"}</div>
          <div className="s">{label}. Check ownership, disputes and the studio receipt, then approve or send back.</div>
          <button className="st-card-btn" onClick={() => download(`/staff/works/export.csv?status=${status}`, "zamcops-works.csv")}>Download this list (CSV)</button>
        </div>
        <div className="pf-search"><input className="input" type="search" placeholder="Title, reference or writer" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[["SUBMITTED", "Waiting"], ["APPROVED", "Approved"], ["REJECTED", "Rejected"], ["ALL", "All"]]} />
      </section>
      <section className="phone">
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">Nothing here</h2><p className="st-empty">No works match.</p></div>
        ) : (
          <>
            <table className="table">
              <thead><tr><th>Work</th><th>Submitted by</th><th>Status</th><th>Ownership</th><th>Flags</th></tr></thead>
              <tbody>{data.results.map((r) => (
                <tr key={r.id}>
                  <td data-label="Work"><Link className="rowlink" href={`/staff/works/${r.id}`}>{r.title}</Link><div className="small muted num">{r.reference}</div></td>
                  <td data-label="By">{r.submitted_by}<div className="small muted">{r.submitted_at ? date(r.submitted_at) : ""}{r.catalogue ? ` · ${r.catalogue}` : ""}</div></td>
                  <td data-label="Status"><Badge status={r.status} label={r.status_label} /></td>
                  <td data-label="Ownership"><Badge status={r.ownership === "complete" ? "VERIFIED" : r.ownership === "incomplete" ? "PENDING" : "REJECTED"} label={r.ownership} /></td>
                  <td data-label="Flags"><span className="row" style={{ gap: 6, justifyContent: "flex-end" }}>{r.disputed && <Badge status="REJECTED" label="Disputed" />}{r.duplicate && <Badge status="PENDING" label="Possible duplicate" />}</span></td>
                </tr>))}</tbody>
            </table>
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
    </div>
  );
}
