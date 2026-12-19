"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Badge, Empty, LinkBtn, Loading, LoadError, PageHead } from "@/components/ui";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Work } from "@/lib/types";

const FILTERS = [["", "All"], ["DRAFT", "Drafts"], ["SUBMITTED", "In review"], ["APPROVED", "Approved"], ["REJECTED", "Needs changes"]];

function List() {
  const [status, setStatus] = useState(useSearchParams().get("status") ?? "");
  const [q, setQ] = useState("");
  const qs = new URLSearchParams({ ...(status && { status }), ...(q && { q }) }).toString();
  const { data, error, loading, reload } = useApi<Work[]>(`/works/${qs ? `?${qs}` : ""}`);
  return (
    <>
      <PageHead title="My Works" lead="Every work you have registered, and where it stands." actions={<LinkBtn href="/works/new" kind="copper">Register a work</LinkBtn>} />
      <div className="row" style={{ marginBottom: 14 }}>
        <input className="input" style={{ maxWidth: 320 }} type="search" placeholder="Search title, reference or writer" aria-label="Search works" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="row" role="group" aria-label="Filter by status">
          {FILTERS.map(([v, l]) => <button key={v} className={`btn small ${status === v ? "" : "ghost"}`} aria-pressed={status === v} onClick={() => setStatus(v)}>{l}</button>)}
        </div>
      </div>
      {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? (
        <Empty title={status || q ? "No works match" : "No works registered yet"} action={!status && !q ? <LinkBtn href="/works/new" kind="copper">Register your first work</LinkBtn> : undefined}>
          {status || q ? "Try a different filter or search." : "Registered works appear here once you save them."}
        </Empty>
      ) : (
        <table className="table card" style={{ padding: 8 }}>
          <thead><tr><th>Title</th><th>Reference</th><th>Status</th><th>ISWC</th><th>Added</th></tr></thead>
          <tbody>
            {data.map((w) => (
              <tr key={w.id}>
                <td data-label="Title"><Link className="rowlink" href={`/works/${w.id}`}>{w.title}</Link></td>
                <td data-label="Reference" className="num">{w.reference}</td>
                <td data-label="Status"><Badge status={w.status} label={w.status_label} /></td>
                <td data-label="ISWC" className="num">{w.iswc?.iswc || (w.iswc ? w.iswc.state_label : "—")}</td>
                <td data-label="Added">{date(w.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

export default function WorksPage() {
  return <NeedsActive><Suspense fallback={<Loading />}><List /></Suspense></NeedsActive>;
}
