"use client";
import Link from "next/link";
import { useState } from "react";
import { Badge, Empty, Loading, LoadError, PageHead } from "@/components/ui";
import { Pager, Tabs } from "@/components/StaffUi";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Row = { id: number; name: string; category_label: string; status: string; status_label: string; email: string; phone: string; registered_on: string | null; duplicate: boolean; member_number: string | null; docs_unchecked: number };

export default function Applications() {
  const [status, setStatus] = useState("SUBMITTED");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<Page<Row>>(`/staff/applications/?status=${status}&page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  return (
    <>
      <PageHead title="Applications" lead="Members who have applied and paid. Check identity, documents and duplicates, then approve or send back." />
      <div className="row" style={{ marginBottom: 14 }}>
        <input className="input" style={{ maxWidth: 300 }} type="search" placeholder="Name, member number, email, phone" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[["SUBMITTED", "Waiting"], ["ACTIVE", "Active"], ["REJECTED", "Rejected"], ["PENDING_PAYMENT", "Unpaid"], ["ALL", "All"]]} />
      </div>
      {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? <Empty title="Nothing here">No applications match.</Empty> : (
        <>
          <table className="table card" style={{ padding: 8 }}>
            <thead><tr><th>Name</th><th>Category</th><th>Status</th><th>Contact</th><th>Flags</th></tr></thead>
            <tbody>{data.results.map((r) => (
              <tr key={r.id}>
                <td data-label="Name"><Link className="rowlink" href={`/staff/applications/${r.id}`}>{r.name}</Link>{r.member_number && <div className="small muted num">{r.member_number}</div>}</td>
                <td data-label="Category">{r.category_label}</td>
                <td data-label="Status"><Badge status={r.status} label={r.status_label} /></td>
                <td data-label="Contact" className="small">{r.phone}<br />{r.email}</td>
                <td data-label="Flags"><span className="row" style={{ gap: 6, justifyContent: "flex-end" }}>{r.duplicate && <Badge status="REJECTED" label="Possible duplicate" />}{r.docs_unchecked > 0 && <Badge status="PENDING" label={`${r.docs_unchecked} doc${r.docs_unchecked > 1 ? "s" : ""} to check`} />}</span></td>
              </tr>))}</tbody>
          </table>
          <Pager page={data.page} pages={data.pages} onPage={setPage} />
        </>
      )}
    </>
  );
}
