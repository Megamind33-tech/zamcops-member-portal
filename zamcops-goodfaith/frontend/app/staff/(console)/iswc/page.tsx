"use client";
import { useState } from "react";
import { Alert, Badge, LoadError } from "@/components/ui";
import { Pager, ReasonButton, Tabs } from "@/components/StaffUi";
import { post } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Row = { id: number; reference: string; title: string; state: string; state_label: string; iswc: string; requested_at: string; submitted_by: string; duplicate: boolean; payload: Record<string, unknown> | null };

function Assign({ r, done }: { r: Row; done: () => void }) {
  const [n, setN] = useState(""); const [a, setA] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  return (
    <div style={{ flexBasis: "100%" }}>
      {err && <Alert kind="red">{err}</Alert>}
      <div className="row">
        <input className="input" style={{ maxWidth: 220 }} placeholder="T-123.456.789-0" aria-label="Official ISWC" value={n} onChange={(e) => setN(e.target.value)} />
        <input className="input" style={{ maxWidth: 200 }} placeholder="Agency reference" aria-label="Agency reference" value={a} onChange={(e) => setA(e.target.value)} />
        <button className="btn small" disabled={busy || !n.trim()} onClick={async () => { setBusy(true); setErr(""); try { await post(`/staff/iswc/${r.id}/assign/`, { number: n, agency_reference: a }); done(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } finally { setBusy(false); } }}>Record assigned number</button>
        <ReasonButton label="Reject" prompt="Reason" onSubmit={async (reason) => { await post(`/staff/iswc/${r.id}/reject/`, { reason }); done(); }} />
      </div>
    </div>
  );
}

export default function Iswc() {
  const [state, setState] = useState("PENDING");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<Page<Row>>(`/staff/iswc/?state=${state}&page=${page}`);
  const label = ({ PENDING: "requests waiting", ASSIGNED: "numbers assigned", REJECTED: "requests rejected", ALL: "requests" } as Record<string, string>)[state];
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>ISWC requests</b></div>
          <div className="fig num">{data ? data.total : "—"}</div>
          <div className="s">{label}. Numbers are only ever recorded as issued by the agency. This console never generates one; the check digit is verified when you enter it.</div>
        </div>
        <Tabs value={state} onChange={(v) => { setState(v); setPage(1); }} items={[["PENDING", "Waiting"], ["ASSIGNED", "Assigned"], ["REJECTED", "Rejected"], ["ALL", "All"]]} />
      </section>
      <section className="phone">
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">Nothing here</h2><p className="st-empty">No requests.</p></div>
        ) : (
          <>
            {data.results.map((r) => (
              <div key={r.id} className="row spread" style={{ padding: "14px 0", borderTop: "1px solid var(--line)" }}>
                <div><b>{r.title}</b> <span className="muted num">{r.reference}</span><div className="small muted">{r.submitted_by} · requested {date(r.requested_at)}</div></div>
                <div className="row" style={{ gap: 6 }}>{r.duplicate && <Badge status="PENDING" label="Possible duplicate" />}<Badge status={r.state} label={r.state_label} />{r.iswc && <span className="num">{r.iswc}</span>}</div>
                {r.state === "PENDING" && <>
                  {r.payload && <details style={{ flexBasis: "100%" }}><summary>Data to submit to the agency</summary><pre className="small" style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(r.payload, null, 2)}</pre></details>}
                  <Assign r={r} done={reload} />
                </>}
              </div>))}
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
    </div>
  );
}
