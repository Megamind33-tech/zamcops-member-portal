"use client";
import { useState } from "react";
import { KV, Pager, SlideOver } from "@/components/StaffUi";
import { Alert, Badge, LoadError } from "@/components/ui";
import { openFile, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { DOCS, type Claim } from "@/lib/estateClaims";
import type { Page } from "@/lib/staff";

type Row = Claim & { kyc: { stage_name: string; group_name: string; kind: string; birth_date: string | null; address: string; submitted_at: string | null } | null; claimant: { id: number; name: string; number: string | null } | null; estate_id: number | null; id_number?: string };
type List = Page<Row> & { counts: Record<string, number>; can_decide: boolean };

const TABS: [string, string][] = [["PENDING", "Waiting"], ["APPROVED", "Approved"], ["REJECTED", "Not approved"]];
const day = (d: string | null) => (d ? new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");

function Detail({ c: first, canDecide, onDone }: { c: Row; canDecide: boolean; onDone: () => void }) {
  const [c, setC] = useState(first); const [code, setCode] = useState("");
  const [share, setShare] = useState("100"); const [note, setNote] = useState("");
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const setOwner = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { setC(await post<Row>(`/staff/estate-claims/${c.id}/owner/`, { code })); setCode(""); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not save."); } finally { setBusy(false); }
  };
  const act = async (action: "approve" | "reject") => {
    if (action === "approve" && !window.confirm(`Approve ${c.name} as heir of ${c.owner?.name} with ${share}%? The late artist's sign-in is closed and their waiting payouts stop.`)) return;
    setBusy(true); setErr("");
    try { await post(`/staff/estate-claims/${c.id}/${action}/`, { share, note }); onDone(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not save."); } finally { setBusy(false); }
  };
  return (
    <div className="stack">
      {err && <Alert kind="red">{err}</Alert>}
      <div className="stack" style={{ gap: 10 }}>
        <KV k="Late artist">{c.owner ? <><b>{c.owner.name}</b> <span className="mono small">{c.owner.main_id}</span></> : "Not named yet"}</KV>
        <KV k="Successor">{c.name}</KV>
        <KV k="Relationship">{c.relationship || "—"}</KV>
        <KV k="Portal account">{c.claimant ? `${c.claimant.name} · ${c.claimant.number ?? "no number yet"}` : "Not yet: ask them to open an account and claim with the WIPO ID"}</KV>
        <KV k="Phone">{c.phone || "—"}</KV>
        <KV k="Email">{c.email || "—"}</KV>
        {c.id_number !== undefined && <KV k="NRC">{c.id_number || "—"}</KV>}
        <KV k="Date of death">{day(c.date_of_death)}</KV>
        <KV k="Source">{c.from_kyc ? "KYC form" : "Portal"}</KV>
        <KV k="Note">{c.note || "—"}</KV>
        {c.kyc && <KV k="On the KYC form">{[c.kyc.kind, c.kyc.stage_name && `stage name ${c.kyc.stage_name}`, c.kyc.group_name && `group ${c.kyc.group_name}`, c.kyc.address].filter(Boolean).join(" · ")}</KV>}
      </div>
      <div className="stack" style={{ gap: 6 }}>
        {DOCS.map(([k, l]) => (
          <div key={k} className="row spread"><span className="small">{l}</span>
            {c.documents[k] ? <button className="btn small ghost" onClick={() => openFile(`/staff/estate-claims/${c.id}/file/${k}/`)}>Open</button> : <span className="small muted">Not sent</span>}</div>))}
      </div>
      {c.status === "PENDING" && canDecide && (
        <form onSubmit={setOwner} className="stack" style={{ gap: 6 }}>
          <label className="field"><span>{c.owner ? "Change the late artist" : "Late artist's WIPO ID or IPI number"}</span>
            <input className="input" value={code} onChange={(e) => setCode(e.target.value)} placeholder="e.g. 133-11267-N" /></label>
          <button className="btn small ghost" disabled={busy || !code.trim()}>Save late artist</button>
        </form>
      )}
      {c.status === "PENDING" && canDecide && (
        <>
          {c.missing.length > 0 && <Alert kind="red">Still needed before approving: {c.missing.join(", ")}.</Alert>}
          <label className="field"><span>Heir&apos;s share of the estate (%)</span><input className="input" type="number" min="0.01" max="100" step="0.01" value={share} onChange={(e) => setShare(e.target.value)} /></label>
          <label className="field"><span>Note (required to turn down)</span><textarea className="input" value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <div className="row"><button className="btn" disabled={busy || c.missing.length > 0} onClick={() => act("approve")}>Approve as heir</button>
            <button className="btn ghost" disabled={busy} onClick={() => act("reject")}>Turn down</button></div>
        </>
      )}
      {c.status !== "PENDING" && <p className="small muted">{c.status_label}{c.share ? ` · ${c.share}%` : ""}{c.decision_note ? ` · ${c.decision_note}` : ""}</p>}
    </div>
  );
}

export default function EstateClaims() {
  const [tab, setTab] = useState("PENDING"); const [page, setPage] = useState(1); const [open, setOpen] = useState<Row | null>(null);
  const [q, setQ] = useState("");
  const { data, error, loading, reload } = useApi<List>(`/staff/estate-claims/?status=${tab}&page=${page}&q=${encodeURIComponent(q.trim())}`);
  return (
    <div className="phones">
      <section className="phone">
        <div className="st-card"><div className="row"><b>Successor claims</b></div>
          <div className="fig num">{data ? data.counts.PENDING ?? 0 : "—"}</div>
          <div className="s">waiting for a decision</div></div>
        <p className="muted small">Family of late artists, from the KYC form or their own portal account. Approving records the estate, adds them as heir and lets their own account manage the late artist&apos;s record.</p>
        <div className="stack" style={{ gap: 6 }}>{TABS.map(([k, l]) => (
          <button key={k} className={`btn small ${tab === k ? "" : "ghost"}`} onClick={() => { setTab(k); setPage(1); }}>{l} ({data?.counts[k] ?? 0})</button>))}</div>
      </section>
      <section className="phone">
        <input className="input" type="search" placeholder="Search successor, late artist or phone" aria-label="Search claims" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} style={{ marginBottom: 12 }} />
        {loading && !data ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No claims here</h2></div>
        ) : (
          <>
            {data.results.map((c) => (
              <button key={c.id} className="pf-item" onClick={() => setOpen(c)}>
                <span className="pf-thumb coin" aria-hidden>{c.name.charAt(0)}</span>
                <span><b>{c.name}</b><small>{c.owner ? `${c.relationship || "Successor"} of ${c.owner.name} · ${c.owner.main_id}` : "Late artist not named yet"}</small>
                  <small className="role-line">{c.claimant ? "Has a portal account" : "No portal account yet"}{c.missing.length ? ` · missing ${c.missing.length}` : ""}</small></span>
                <Badge status={c.status === "APPROVED" ? "VERIFIED" : c.status === "REJECTED" ? "REJECTED" : "PENDING"} label={c.status_label} />
              </button>
            ))}
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
      {open && <SlideOver key={open.id} title={open.name} eyebrow="Successor claim" onClose={() => setOpen(null)}>
        <Detail c={open} canDecide={!!data?.can_decide} onDone={() => { setOpen(null); reload(); }} /></SlideOver>}
    </div>
  );
}
