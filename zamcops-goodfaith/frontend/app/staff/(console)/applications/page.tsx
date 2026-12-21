"use client";
import Link from "next/link";
import { useState } from "react";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { Pager, SlideOver, Tabs } from "@/components/StaffUi";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Row = { id: number; name: string; category_label: string; status: string; status_label: string; email: string; phone: string; registered_on: string | null; duplicate: boolean; member_number: string | null; docs_unchecked: number };

type Peek = { id: number; name: string; category_label: string; status: string; status_label: string; member_number: string | null; email: string; phone: string; nationality: string; physical_address: string; missing: string[]; has_photo: boolean; has_signature: boolean; documents: { id: number; type_label: string; review: string }[]; possible_duplicates: { id: number; name: string }[]; payments: { reference: string; amount: string; status: string; status_label: string }[] };

function Panel({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: d, error, loading, reload } = useApi<Peek>(`/staff/applications/${id}/`);
  return (
    <SlideOver title={d?.name ?? "Application"} eyebrow={d?.category_label ?? "Application"} onClose={onClose}
      footer={<Link className="btn" href={`/staff/applications/${id}`}>Open full review</Link>}>
      {loading ? <Loading /> : error || !d ? <LoadError message={error} retry={reload} /> : (
        <>
          <div className="row"><Badge status={d.status} label={d.status_label} />{d.member_number && <span className="mono">{d.member_number}</span>}</div>
          {d.possible_duplicates.length > 0 && <Alert kind="red"><b>Possible duplicate:</b> {d.possible_duplicates.map((x) => x.name).join(", ")}. Check before approving.</Alert>}
          <dl>
            <dt>Phone</dt><dd className="num">{d.phone || "—"}</dd>
            <dt>Email</dt><dd>{d.email || "—"}</dd>
            <dt>Nationality</dt><dd>{d.nationality || "—"}</dd>
            <dt>Address</dt><dd>{d.physical_address || "—"}</dd>
            <dt>Photo</dt><dd>{d.has_photo ? "Uploaded" : "Missing"}</dd>
            <dt>Signature</dt><dd>{d.has_signature ? "Signed" : "Missing"}</dd>
          </dl>
          <div><div className="eyebrow">Documents</div>{d.documents.length === 0 ? <p className="muted small">No documents uploaded.</p> : d.documents.map((x) => <div key={x.id} className="row spread" style={{ padding: "8px 0", borderBottom: "1px solid var(--line)" }}><span>{x.type_label}</span><Badge status={x.review} /></div>)}</div>
          <div><div className="eyebrow">Payments</div>{d.payments.length === 0 ? <p className="muted small">No payments yet.</p> : d.payments.map((x) => <div key={x.reference} className="row spread" style={{ padding: "8px 0", borderBottom: "1px solid var(--line)" }}><span className="mono">{x.reference}</span><span className="num">K{x.amount}</span><Badge status={x.status} label={x.status_label} /></div>)}</div>
          {d.missing.length > 0 && <p className="small muted">Still missing from the member: {d.missing.join(", ")}.</p>}
        </>
      )}
    </SlideOver>
  );
}

export default function Applications() {
  const [status, setStatus] = useState("SUBMITTED");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const { data, error, loading, reload } = useApi<Page<Row>>(`/staff/applications/?status=${status}&page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const label = ({ SUBMITTED: "waiting for review", ACTIVE: "active members", REJECTED: "sent back", PENDING_PAYMENT: "not yet paid", ALL: "applications" } as Record<string, string>)[status];
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Applications</b></div>
          <div className="fig num">{data ? data.total : "—"}</div>
          <div className="s">{label}. Check identity, documents and duplicates, then approve or send back.</div>
        </div>
        <div className="pf-search"><input className="input" type="search" placeholder="Name, member number, email, phone" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[["SUBMITTED", "Waiting"], ["ACTIVE", "Active"], ["REJECTED", "Rejected"], ["PENDING_PAYMENT", "Unpaid"], ["ALL", "All"]]} />
      </section>
      <section className="phone">
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">Nothing waiting for review</h2><p className="st-empty">{q ? `No applications match “${q}”. Try a name, phone number or member number.` : "New applications appear here once the member has paid the registration fee."}</p></div>
        ) : (
          <>
            <table className="table">
              <thead><tr><th>Name</th><th>Category</th><th>Status</th><th>Contact</th><th>Flags</th></tr></thead>
              <tbody>{data.results.map((r) => (
                <tr key={r.id} className="click" aria-selected={open === r.id} onClick={() => setOpen(r.id)}>
                  <td data-label="Name"><Link className="rowlink" href={`/staff/applications/${r.id}`} onClick={(e) => { e.preventDefault(); setOpen(r.id); }}>{r.name}</Link>{r.member_number && <div className="small muted mono">{r.member_number}</div>}</td>
                  <td data-label="Category">{r.category_label}</td>
                  <td data-label="Status"><Badge status={r.status} label={r.status_label} /></td>
                  <td data-label="Contact" className="small">{r.phone}<br />{r.email}</td>
                  <td data-label="Flags"><span className="row" style={{ gap: 6, justifyContent: "flex-end" }}>{r.duplicate && <Badge status="REJECTED" label="Possible duplicate" />}{r.docs_unchecked > 0 && <Badge status="PENDING" label={`${r.docs_unchecked} doc${r.docs_unchecked > 1 ? "s" : ""} to check`} />}</span></td>
                </tr>))}</tbody>
            </table>
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
      {open !== null && <Panel id={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
