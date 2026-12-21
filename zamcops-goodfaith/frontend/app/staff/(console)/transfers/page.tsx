"use client";
import { useState } from "react";
import { KV, Pager, ReasonButton, Tabs } from "@/components/StaffUi";
import { Alert, Badge, LoadError } from "@/components/ui";
import { openFile, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";
import type { Transfer } from "@/lib/types";

const badge = (s: string) => (s === "APPROVED" ? "VERIFIED" : s.startsWith("AWAITING") ? "PENDING" : "REJECTED");

function Card({ t, reload }: { t: Transfer; reload: () => void }) {
  const [msg, setMsg] = useState<{ kind: "red" | "green"; text: string } | null>(null);
  const act = async (a: string, note = "") => {
    try { const r = await post<Transfer>(`/staff/transfers/${t.id}/${a}/`, { note }); setMsg({ kind: "green", text: a === "approve" ? `Done: ${r.claims_moved} claims moved.` : "Rejected." }); reload(); }
    catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not save." }); }
  };
  return (
    <section className="card" style={{ marginBottom: 12 }}>
      <div className="row spread"><b className="num">{t.reference}</b><Badge status={badge(t.status)} label={t.status_label} /></div>
      <div className="kv-grid" style={{ margin: "10px 0" }}>
        <KV k="From">{t.from.name} · {t.from.number}</KV>
        <KV k="To">{t.to.name} · {t.to.number}</KV>
        <KV k="Effective">{new Date(t.effective_date).toLocaleDateString()}</KV>
        <KV k="Songs">{t.works.length}</KV>
      </div>
      <p className="small">{t.works.map((w) => `${w.title} (${w.reference})`).join(" · ")}</p>
      {t.note && <p className="small muted">“{t.note}”</p>}
      {t.decision_note && <p className="small muted">Decision: {t.decision_note}</p>}
      {!!t.open_disputes && <Alert kind="red">{t.open_disputes} song(s) have an open dispute. Decide those first.</Alert>}
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <div className="row">
        {t.agreement && <button className="btn small ghost" onClick={() => openFile(t.agreement!).catch((x) => setMsg({ kind: "red", text: x.message }))}>📎 Agreement</button>}
        {t.status === "AWAITING_STAFF" && <button className="btn small" disabled={!!t.open_disputes} onClick={() => window.confirm(`Move ${t.works.length} song(s) to ${t.to.name}? The old claims are kept as history.`) && act("approve")}>Approve transfer</button>}
        {(t.status === "AWAITING_STAFF" || t.status === "AWAITING_RECEIVER") && <ReasonButton label="Reject" prompt="Reason (both publishers read it)" onSubmit={(n) => act("reject", n)} />}
      </div>
    </section>
  );
}

export default function Transfers() {
  const [status, setStatus] = useState("AWAITING_STAFF"); const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<Page<Transfer>>(`/staff/transfers/?status=${status}&page=${page}`);
  return (
    <div className="phones">
      <section className="phone">
        <div className="st-card">
          <div className="row"><h1>Transfers</h1></div>
          <div className="fig num">{status === "AWAITING_STAFF" && data ? data.total : "—"}</div>
          <div className="s">songs moving between publishers, waiting for you</div>
        </div>
        <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); }} items={[["AWAITING_STAFF", "To approve"], ["AWAITING_RECEIVER", "With publisher"], ["APPROVED", "Done"], ["ALL", "All"]]} />
        <p className="muted small">Check the signed agreement before approving.</p>
      </section>
      <section className="phone">
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">Nothing here</h2></div>
        ) : <>{data.results.map((t) => <Card key={t.id} t={t} reload={reload} />)}<Pager page={data.page} pages={data.pages} onPage={setPage} /></>}
      </section>
    </div>
  );
}
