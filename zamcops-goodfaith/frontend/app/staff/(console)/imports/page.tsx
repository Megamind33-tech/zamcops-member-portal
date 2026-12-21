"use client";
import { useRef, useState } from "react";
import { Alert, Badge, LoadError } from "@/components/ui";
import { Pager } from "@/components/StaffUi";
import { download, post, upload } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Result = { members_created: number; members_linked: number; works_held: number; works_registered: number; errors: { row: number; title: string; problem: string }[] };
type Row = { id: number; name: string; category_label: string; email: string; phone: string; works: number; paid: boolean; paid_at: string | null; payment_reference: string | null; signed_in_once: boolean };

export default function Imports() {
  const file = useRef<HTMLInputElement>(null);
  const [res, setRes] = useState<Result | null>(null);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const [paid, setPaid] = useState("1"); const [q, setQ] = useState(""); const [page, setPage] = useState(1);
  const [note, setNote] = useState(""); const [acting, setActing] = useState<number | null>(null);
  const list = useApi<Page<Row>>(`/staff/imports/awaiting/?page=${page}&paid=${paid}${q ? `&q=${encodeURIComponent(q)}` : ""}`);

  async function send(e: React.FormEvent) {
    e.preventDefault(); const f = file.current?.files?.[0]; if (!f) return;
    setBusy(true); setErr(""); setRes(null);
    try { const fd = new FormData(); fd.append("file", f); setRes(await upload<Result>("/staff/imports/", fd)); await list.reload(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Upload failed."); } finally { setBusy(false); }
  }
  async function activate(r: Row) {
    setActing(r.id); setErr(""); setNote("");
    try { const o = await post<{ member_number: string; works_registered: number }>(`/staff/imports/${r.id}/activate/`); setNote(`${r.name} is active as ${o.member_number}. ${o.works_registered} work(s) registered.`); await list.reload(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not activate."); } finally { setActing(null); }
  }
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Import existing members &amp; works</b></div>
          <div className="fig num">{list.data ? list.data.total : "—"}</div>
          <div className="s">{paid === "1" ? "imported members who have paid and are ready to activate." : "imported members who have not paid yet."} Upload metadata only, no audio. Members stay inactive until they pay the K55 activation fee (non-refundable); you then activate them.</div>
        </div>
        <div className="pf-head"><h2>1. Upload a file</h2></div>
        <p className="st-empty">CSV with one row per work. Writers are written as <code>Name:COMPOSER:50|Name:AUTHOR:50</code> and must total 100.</p>
        <div className="pf-tools">
          <button type="button" className="btn ghost" onClick={() => download("/staff/imports/template.csv", "import-template.csv").catch((x) => setErr(x.message))}>Download template</button>
        </div>
        <form onSubmit={send} style={{ marginTop: 12 }} className="row">
          <input ref={file} type="file" accept=".csv,text/csv" aria-label="CSV file" />
          <button className="btn" disabled={busy}>{busy ? "Importing…" : "Import"}</button>
        </form>
        {err && <div style={{ marginTop: 12 }}><Alert kind="red">{err}</Alert></div>}
        {res && (
          <div style={{ marginTop: 12 }}>
            <Alert kind={res.errors.length ? "red" : "green"}>
              {res.members_created} new member(s), {res.members_linked} existing, {res.works_held} work(s) held until activation, {res.works_registered} registered now{res.errors.length ? `, ${res.errors.length} row(s) rejected` : ""}.
            </Alert>
            {res.errors.length > 0 && (
              <>
                <table className="table" style={{ marginTop: 10 }}>
                  <thead><tr><th>Row</th><th>Title</th><th>Problem</th></tr></thead>
                  <tbody>{res.errors.slice(0, 50).map((x, i) => <tr key={i}><td data-label="Row" className="num">{x.row}</td><td data-label="Title">{x.title}</td><td data-label="Problem">{x.problem}</td></tr>)}</tbody>
                </table>
                <button className="btn ghost" onClick={() => download("/staff/imports/errors.csv", "import-problems.csv").catch((x) => setErr(x.message))}>Download problem rows</button>
              </>
            )}
          </div>
        )}
      </section>
      <section className="phone">
        <div className="pf-head"><h2>2. Activate members who have paid</h2></div>
        <div className="row" style={{ gap: 10, margin: "8px 0 14px", flexWrap: "wrap" }}>
          <select className="input" style={{ maxWidth: 220 }} aria-label="Filter" value={paid} onChange={(e) => { setPaid(e.target.value); setPage(1); }}>
            <option value="1">Paid K55 — ready</option><option value="0">Not yet paid</option>
          </select>
          <input className="input" style={{ maxWidth: 280 }} type="search" placeholder="Name, email or phone" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        </div>
        {note && <Alert kind="green">{note}</Alert>}
        {list.loading ? <p className="st-empty">One moment…</p> : list.error || !list.data ? <LoadError message={list.error} retry={list.reload} /> : list.data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">Nobody here</h2><p className="st-empty">No imported members match.</p></div>
        ) : (
          <>
            <table className="table">
              <thead><tr><th>Member</th><th>Category</th><th>Works</th><th>K55</th><th></th></tr></thead>
              <tbody>{list.data.results.map((r) => (
                <tr key={r.id}>
                  <td data-label="Member"><b>{r.name}</b><div className="small muted">{r.email} · {r.phone}</div></td>
                  <td data-label="Category">{r.category_label}</td><td data-label="Works" className="num">{r.works}</td>
                  <td data-label="K55">{r.paid ? <><Badge status="VERIFIED" label="Paid" /><div className="small muted">{date(r.paid_at)} · {r.payment_reference}</div></> : <span className="muted">{r.signed_in_once ? "Claimed, unpaid" : "Not claimed"}</span>}</td>
                  <td><button className="btn" disabled={!r.paid || acting === r.id} onClick={() => activate(r)}>{acting === r.id ? "Activating…" : "Activate"}</button></td>
                </tr>))}</tbody>
            </table>
            <Pager page={list.data.page} pages={list.data.pages} onPage={setPage} />
          </>
        )}
      </section>
    </div>
  );
}
