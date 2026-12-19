"use client";
import Link from "next/link";
import { useState } from "react";
import { Badge, Empty, Loading, LoadError, PageHead } from "@/components/ui";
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
  return (
    <>
      <PageHead title="Works" lead="Submitted works, oldest first. Check ownership, disputes and the studio receipt, then approve or send back." />
      <div className="row" style={{ marginBottom: 14 }}>
        <input className="input" style={{ maxWidth: 300 }} type="search" placeholder="Title, reference or writer" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[["SUBMITTED", "Waiting"], ["APPROVED", "Approved"], ["REJECTED", "Rejected"], ["ALL", "All"]]} />
      </div>
      <div style={{ marginBottom: 14 }}><button className="btn small ghost" onClick={() => download(`/staff/works/export.csv?status=${status}`, "zamcops-works.csv")}>Download this list (CSV)</button></div>
      {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? <Empty title="Nothing here">No works match.</Empty> : (
        <>
          <table className="table card" style={{ padding: 8 }}>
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
    </>
  );
}
