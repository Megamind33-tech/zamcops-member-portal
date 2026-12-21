"use client";
import { useState } from "react";
import { LoadError } from "@/components/ui";
import { Pager } from "@/components/StaffUi";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Row = { id: number; at: string; actor: string; action: string; object: string; summary: string };

export default function Audit() {
  const [q, setQ] = useState(""); const [action, setAction] = useState(""); const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<Page<Row>>(`/staff/audit/?page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}${action ? `&action=${encodeURIComponent(action)}` : ""}`);
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Audit log</b></div>
          <div className="fig num">{data ? data.total : "—"}</div>
          <div className="s">entries. Every approval, rejection, refund and private file view. Visible to super admins only.</div>
        </div>
        <div className="pf-search"><input className="input" type="search" placeholder="Search who, what or reference" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        <select className="input" style={{ maxWidth: 220 }} aria-label="Action" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }}>
          <option value="">All actions</option><option value="member.">Members</option><option value="work.">Works</option><option value="payment.">Payments</option><option value="iswc.">ISWC</option><option value="claim.">Claims</option><option value="file.">File views</option>
        </select>
      </section>
      <section className="phone">
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No entries</h2><p className="st-empty">Nothing matches.</p></div>
        ) : (
          <>
            <table className="table">
              <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Detail</th></tr></thead>
              <tbody>{data.results.map((r) => (
                <tr key={r.id}><td data-label="When" className="small num">{new Date(r.at).toLocaleString()}</td><td data-label="Who">{r.actor}</td><td data-label="Action"><code>{r.action}</code></td><td data-label="Detail" className="small">{r.summary}<div className="muted">{r.object}</div></td></tr>))}</tbody>
            </table>
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
    </div>
  );
}
