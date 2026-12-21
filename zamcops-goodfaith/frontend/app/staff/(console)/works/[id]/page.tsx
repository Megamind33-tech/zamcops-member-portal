"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { PrivateImage } from "@/components/Cover";
import { KV, ReasonButton } from "@/components/StaffUi";
import { download, openFile, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";

type Claim = { id: number; holder: string; holder_id: number; holder_ipi: string; kind_label: string; rights_category: string; territory: string; percentage: string; verification: string; conflict: boolean; current: boolean; dispute_note: string };
type D = {
  id: number; reference: string; title: string; status: string; status_label: string; work_type: string; language: string; lyrics: string; youtube_url?: string; alt_titles: string[]; rejection_reason: string; duplicate_flag: string;
  submitted_by_name: string; submitted_by_number: string | null; on_behalf_of: string | null; studio_receipt: boolean; needs_receipt: boolean; override_note: string;
  contributions: { id: number; party_id: number; name: string; is_member: boolean; ipi: string; role_label: string; share: string; confirmation: string; confirmation_label: string; dispute_note: string }[];
  claims: Claim[]; ownership: { status: string; issues: string[] };
  documents: { id: number; label: string; description: string; uploaded_at: string }[]; recordings: { id: number; format: string }[];
  has_artwork: boolean; has_artwork_back: boolean; album: { id: number; title: string } | null; album_receipt: boolean;
  superseded: { holder: string; kind: string; percentage: string }[];
  isrc_recordings: { id: number; isrc_display: string; title: string; performer: string; release_year: number | null; label: string }[];
  disputes: { id: number; reference: string; status: string; status_label: string; deadline: string }[]; iswc: { state: string; state_label: string; iswc: string } | null;
};

/** Officers can set or correct the IPI name number of anyone on a work. */
function Ipi({ partyId, value, onSaved, onError }: { partyId: number; value: string; onSaved: () => void; onError: (m: string) => void }) {
  const [open, setOpen] = useState(false); const [v, setV] = useState(value);
  if (!open) return <button type="button" className="btn small ghost" onClick={() => setOpen(true)}>{value ? "Edit IPI" : "Add IPI"}</button>;
  return (
    <span className="row" style={{ gap: 6 }}>
      <input className="input num" style={{ width: 150 }} aria-label="IPI name number" placeholder="00012345624" value={v} onChange={(e) => setV(e.target.value)} />
      <button type="button" className="btn small" onClick={() => post(`/staff/parties/${partyId}/ipi/`, { ipi_number: v }).then(() => { setOpen(false); onSaved(); }).catch((x) => onError(x.message))}>Save</button>
      <button type="button" className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button>
    </span>
  );
}

export default function WorkReview() {
  const { id } = useParams<{ id: string }>();
  const { data: d, error, loading, reload } = useApi<D>(`/staff/works/${id}/`);
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const [note, setNote] = useState("");
  if (loading) return <Loading />;
  if (error || !d) return <LoadError message={error} retry={reload} />;
  const run = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); setMsg({ kind: "green", text: ok }); await reload(); } catch (e) { setMsg({ kind: "red", text: e instanceof Error ? e.message : "Failed" }); } };
  const waiting = d.status === "SUBMITTED";
  const own = d.ownership;
  const blocked = own.status === "conflict" || own.status === "disputed";
  return (
    <div className="phones">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Work · {d.reference}</b><Badge status={d.status} label={d.status_label} /></div>
          <div className="fig mn">{d.title}</div>
          <div className="s">{`${d.album ? `Track on “${d.album.title}” · ` : ""}${d.work_type} · ${d.language || "language not given"} · submitted by ${d.submitted_by_name}${d.submitted_by_number ? ` (${d.submitted_by_number})` : ""}${d.on_behalf_of ? ` on behalf of ${d.on_behalf_of}` : ""}`}</div>
          <div className="pf-tools" style={{ marginTop: 12 }}>
            {d.status === "APPROVED" && <button className="st-card-btn" style={{ marginTop: 0 }} onClick={() => run(() => download(`/staff/works/${id}/clearance.pdf`, `ZAMCOPS-clearance-${d.reference}.pdf`), "Clearance letter downloaded.")}>Clearance letter</button>}
            <Link className="btn small" href="/staff/works">← All works</Link>
          </div>
        </div>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {d.duplicate_flag && <Alert kind="red"><b>Possible duplicate.</b> {d.duplicate_flag}</Alert>}
      {d.rejection_reason && <Alert><b>Previously rejected:</b> {d.rejection_reason}</Alert>}
      {d.needs_receipt && !d.studio_receipt && <Alert kind="red">No studio receipt is attached.</Alert>}
      </section>

      <section className="phone">
        <div className="pf-head"><h2>Writers and shares</h2></div>
        {d.contributions.length === 0 && <p className="st-empty">No writers recorded yet.</p>}
        {d.contributions.map((c) => (
          <div key={c.id} className="row spread" style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
            <div><b>{c.name}</b> <span className="muted">· {c.role_label}</span><div className="small muted">{c.is_member ? "ZAMCOPS member" : "Not a member"}{c.ipi ? ` · IPI ${c.ipi}` : ""}{c.dispute_note ? ` · “${c.dispute_note}”` : ""}</div></div>
            <div className="row" style={{ gap: 8 }}><span className="num">{c.share}%</span><Badge status={c.confirmation} label={c.confirmation_label} /><Ipi partyId={c.party_id} value={c.ipi} onSaved={() => { setMsg({ kind: "green", text: "IPI saved." }); void reload(); }} onError={(t) => setMsg({ kind: "red", text: t })} /></div>
          </div>))}
      </section>

      <section className="phone">
        <div className="pf-head"><h2>Ownership check</h2></div>
        <p><Badge status={own.status === "complete" ? "VERIFIED" : own.status === "incomplete" ? "PENDING" : "REJECTED"} label={own.status} /></p>
        {own.issues.length > 0 && <ul>{own.issues.map((i, k) => <li key={k}>{i}</li>)}</ul>}
        {d.claims.map((c) => (
          <div key={c.id} className="row spread" style={{ padding: "10px 0", borderTop: "1px solid var(--line)", opacity: c.current ? 1 : 0.5 }}>
            <div><b>{c.holder}</b> <span className="muted">· {c.kind_label} · {c.rights_category} · {c.territory}{c.holder_ipi ? ` · IPI ${c.holder_ipi}` : ""}</span>{c.dispute_note && <div className="small">“{c.dispute_note}”</div>}</div>
            <div className="row" style={{ gap: 6 }}>
              <span className="num">{c.percentage}%</span><Badge status={c.verification} />
              {waiting && c.current && <>
                <button className="btn small ghost" onClick={() => run(() => post(`/staff/claims/${c.id}/verify/`), "Claim verified.")}>Verify</button>
                {c.verification !== "DISPUTED" && <ReasonButton label="Dispute" kind="ghost" prompt="What is disputed? This opens a case with a 30-day deadline." onSubmit={(note) => run(() => post(`/staff/claims/${c.id}/dispute/`, { note }), "Case opened.")} />}
              </>}
            </div>
          </div>))}
      </section>

      <section className="phone">
        {d.needs_receipt && (!d.has_artwork || !d.has_artwork_back) && <Alert kind="red">Front and back cover are not both provided.</Alert>}
        <div className="pf-head"><h2>Covers</h2></div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, maxWidth: 460 }}>
          {(["front", "back"] as const).map((side) => {
            const path = `/staff/files/artwork/${d.id}/${side === "back" ? "?side=back" : ""}`;
            return <div key={side}><div className="eyebrow">{side} cover</div><PrivateImage path={`/api/zam${path}`} alt={`${side} cover`} onOpen={() => run(() => openFile(path), "Opened in a new tab (logged).")} /></div>;
          })}
        </div>
      </section>
      <section className="phone">
        <div className="pf-head"><h2>Files</h2></div>
        {d.documents.length + d.recordings.length === 0 && !d.album_receipt && <p className="muted">No files.</p>}
        {d.album && d.album_receipt && <div className="row spread" style={{ padding: "6px 0" }}><span><b>Studio receipt</b> <span className="muted">once for the album “{d.album.title}”</span></span><button className="btn small ghost" onClick={() => run(() => openFile(`/staff/files/album-receipt/${d.album!.id}/`), "Opened in a new tab (logged).")}>View</button></div>}
        {d.documents.map((x) => <div key={`d${x.id}`} className="row spread" style={{ padding: "6px 0" }}><span><b>{x.label}</b> <span className="muted">{x.description}</span></span><button className="btn small ghost" onClick={() => run(() => openFile(`/staff/files/work-document/${x.id}/`), "Opened in a new tab (logged).")}>View</button></div>)}
        {d.recordings.map((x) => <div key={`r${x.id}`} className="row spread" style={{ padding: "6px 0" }}><span><b>Recording</b> <span className="muted">{x.format}</span></span><button className="btn small ghost" onClick={() => run(() => openFile(`/staff/files/recording/${x.id}/`), "Opened in a new tab (logged).")}>Open</button></div>)}
        {d.youtube_url && <p><a className="yt-link" href={d.youtube_url} target="_blank" rel="noopener noreferrer">▶ Play on YouTube</a></p>}
        {d.lyrics && <details style={{ marginTop: 8 }}><summary>Lyrics</summary><pre style={{ whiteSpace: "pre-wrap" }}>{d.lyrics}</pre></details>}
      </section>

      {d.disputes.length > 0 && (
        <section className="phone">
          <div className="pf-head"><h2>Dispute cases</h2></div>
          {d.disputes.map((x) => (
            <Link key={x.id} href={`/staff/disputes?case=${x.id}`} className="rec-row">
              <span><b className="num">{x.reference}</b><small className="muted">Decision due {new Date(x.deadline).toLocaleDateString()}</small></span>
              <Badge status={x.status === "RESOLVED" ? "VERIFIED" : x.status === "WITHDRAWN" ? "CANCELLED" : "DISPUTED"} label={x.status_label} />
            </Link>
          ))}
        </section>
      )}
      {d.isrc_recordings.length > 0 && (
        <section className="phone">
          <div className="pf-head"><h2>Recordings (ISRC)</h2></div>
          {d.isrc_recordings.map((r) => <div key={r.id} className="rec-row"><span><b className="num">{r.isrc_display}</b><small className="muted">{r.performer}{r.release_year ? ` · ${r.release_year}` : ""}{r.label ? ` · ${r.label}` : ""}</small></span></div>)}
        </section>
      )}
      {d.iswc && <section className="phone"><div className="pf-head"><h2>ISWC</h2></div><KV k={d.iswc.state_label}><span className="num">{d.iswc.iswc}</span></KV></section>}
      {d.superseded.length > 0 && <p className="small muted">{d.superseded.length} earlier claim(s) superseded. {d.override_note && `Approval note: ${d.override_note}`}</p>}

      {waiting && (
        <section className="phone">
          <div className="pf-head"><h2>Decision</h2></div>
          {blocked && <Alert kind="red">Approval is blocked while ownership is {own.status}. Resolve it, or reject the work.</Alert>}
          {own.status === "incomplete" && <><Alert>Ownership is incomplete. You may still approve, but you must record why.</Alert><label className="small" htmlFor="note" style={{ fontWeight: 600 }}>Approval note</label><textarea id="note" className="input" value={note} onChange={(e) => setNote(e.target.value)} /></>}
          <div className="row" style={{ marginTop: 10 }}>
            <button className="btn" disabled={blocked || (own.status === "incomplete" && !note.trim())} onClick={() => run(() => post(`/staff/works/${id}/approve/`, { note }), "Approved. The work is now registered.")}>Approve work</button>
            <ReasonButton label="Send back" prompt="Reason (the member will see this)" onSubmit={(reason) => run(() => post(`/staff/works/${id}/reject/`, { reason }), "Work sent back with your reason.")} />
          </div>
        </section>
      )}
    </div>
  );
}
