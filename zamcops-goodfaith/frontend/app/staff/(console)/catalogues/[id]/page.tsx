"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Badge, Loading, LoadError } from "@/components/ui";
import { Pager, Tabs } from "@/components/StaffUi";
import { download } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Row = { id: number; reference: string; title: string; status: string; status_label: string; submitted_at: string | null; duplicate: boolean; disputed: boolean; ownership: string };
type D = Page<Row> & { id: number; name: string; publisher: string; publisher_number: string | null; status: string; status_label: string; counts: Record<string, number> };

export default function CatalogueReview() {
  const { id } = useParams<{ id: string }>();
  const [status, setStatus] = useState("SUBMITTED"); const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<D>(`/staff/catalogues/${id}/?status=${status}&page=${page}`);
  if (loading && !data) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const c = data.counts;
  const dl = (st: string, name: string) => download(`/staff/catalogues/${id}/export.csv?status=${st}`, name);
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Catalogue · {data.publisher}{data.publisher_number ? ` (${data.publisher_number})` : ""}</b><Badge status={data.status} label={data.status_label} /></div>
          <div className="fig mn">{data.name}</div>
          <div className="s">{c.ALL} song{c.ALL === 1 ? "" : "s"} · {c.SUBMITTED} waiting · {c.APPROVED} registered · {c.REJECTED} sent back</div>
          <Link className="st-card-btn" href="/staff/catalogues">← All catalogues</Link>
        </div>
        <div className="pf-tools">
          <button className="btn small ghost" onClick={() => dl("SUBMITTED", `catalogue-${id}-submitted.csv`)}>Download submitted list</button>
          <button className="btn small ghost" onClick={() => dl("APPROVED", `catalogue-${id}-registered.csv`)}>Download registered list</button>
          <button className="btn small ghost" onClick={() => dl("ALL", `catalogue-${id}-all.csv`)}>Download all</button>
        </div>
        <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[["SUBMITTED", `Submitted (${c.SUBMITTED})`], ["APPROVED", `Registered (${c.APPROVED})`], ["REJECTED", `Sent back (${c.REJECTED})`], ["ALL", `All (${c.ALL})`]]} />
      </section>
      <section className="phone">
        {data.results.length === 0 ? <div className="pf-empty"><h2 className="st-h">Nothing here</h2><p className="st-empty">No songs in this list.</p></div> : (
          <>
            <table className="table">
              <thead><tr><th>Song</th><th>Status</th><th>Ownership</th><th>Flags</th></tr></thead>
              <tbody>{data.results.map((r) => (
                <tr key={r.id}>
                  <td data-label="Song"><Link className="rowlink" href={`/staff/works/${r.id}`}>{r.title}</Link><div className="small muted num">{r.reference}{r.submitted_at ? ` · ${date(r.submitted_at)}` : ""}</div></td>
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
