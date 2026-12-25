"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { PrivateImage } from "@/components/Cover";
import { SongChanges } from "@/components/WorkEdit";
import { KV, ReasonButton } from "@/components/StaffUi";
import { download, openFile, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";

type Asked = { name: string; as: "writer" | "performer"; told_at: string; until: string; answered: boolean; waiting: boolean; reminders: number };
type Credits = { asked: Asked[]; wait: string; answered: boolean; performers: { name: string; wrote: boolean | null }[]; beat: string; beat_by: string; borrowed: string };
type Release = { id: number; profile: boolean; other_name: boolean; artist: string; release_url: string; audio_url: string; songs_sent: number; songs_listed: number | null; songs_counted: number | null; songs_missing: number; audio_asked_at: string | null; songs: { id: number; title: string; status: string; status_label: string }[]; also_sent_by: { member: string; reference: string; mine: boolean }[] };
type Claim = { id: number; holder: string; holder_id: number; holder_ipi: string; kind_label: string; rights_category: string; territory: string; percentage: string; verification: string; conflict: boolean; current: boolean; dispute_note: string };
type D = {
  gives_membership: boolean; sent_back: boolean;
  album_letter: boolean; listen_url: string; credits: Credits;
  id: number; reference: string; title: string; status: string; status_label: string; work_type: string; language: string; lyrics: string; youtube_url?: string; alt_titles: string[]; rejection_reason: string; duplicate_flag: string;
  submitted_by_name: string; submitted_by_number: string | null; on_behalf_of: string | null; studio_receipt: boolean; needs_cover: boolean; release: Release | null; override_note: string;
  contributions: { id: number; party_id: number; name: string; is_member: boolean; on_register: boolean; ipi: string; role_label: string; share: string; confirmation: string; confirmation_label: string; dispute_note: string }[];
  claims: Claim[]; ownership: { status: string; issues: string[] };
  documents: { id: number; label: string; description: string; uploaded_at: string }[]; recordings: { id: number; format: string }[];
  has_artwork: boolean; has_artwork_back: boolean; album: { id: number; title: string } | null; album_receipt: boolean;
  superseded: { holder: string; kind: string; percentage: string }[];
  isrc_recordings: { id: number; isrc_display: string; title: string; performer: string; release_year: number | null; label: string }[];
  disputes: { id: number; reference: string; status: string; status_label: string; deadline: string }[]; iswc: { state: string; state_label: string; iswc: string } | null;
};

/** Where to hear the release, whether every song on it was sent, and the other songs that came with it. */
function Listen({ r, song, workId, onDone, onError }: { r: Release; song: string; workId: number; onDone: (m: string) => void; onError: (m: string) => void }) {
  const [n, setN] = useState("");
  const act = (body: Record<string, unknown>, ok: string) => post(`/staff/works/${workId}/album/`, body).then(() => { setN(""); onDone(ok); }).catch((x) => onError(x.message));
  const fewer = !!r.songs_listed && r.songs_listed > r.songs_sent;
  return (
    <section className="panel">
      <div className="panel-head"><h2>Listen</h2></div>
      {r.also_sent_by.length > 0 && <Alert kind="red"><b>This release was sent before.</b> {r.also_sent_by.map((x) => `${x.mine ? "Same member" : x.member}, ${x.reference}`).join("; ")}</Alert>}
      {r.other_name && <Alert><b>Check the name.</b> The profile is called {r.artist}, which is not the member&apos;s legal or stage name. Make sure the songs are theirs.</Alert>}
      <div className="row">
        {song && <a className="btn" href={song} target="_blank" rel="noopener noreferrer">Open this song</a>}
        {r.release_url && <a className={song ? "btn ghost" : "btn"} href={r.release_url} target="_blank" rel="noopener noreferrer">{r.profile ? "Open the artist profile" : "Open the release"}</a>}
        {r.audio_url && <a className="btn ghost" href={r.audio_url} target="_blank" rel="noopener noreferrer">Open the recordings folder</a>}
        <button className="btn ghost" onClick={() => act({ action: "audio" }, "The member has been asked for the recordings.")}>{r.audio_asked_at ? "Ask for the recordings again" : "Ask for the recordings"}</button>
      </div>
      {r.audio_asked_at && <p className="small muted">Asked on {new Date(r.audio_asked_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}.</p>}
      {r.release_url && <p className="small muted wrap-anywhere">{r.release_url}</p>}
      {!r.profile && <div className="field">
        <label htmlFor="cnt">Songs on the release</label>
        <p className={fewer ? "bad" : ""}>{r.songs_sent} sent{r.songs_listed ? `. The online shop lists ${r.songs_listed}.` : "."}{r.songs_missing ? ` The member has been asked for ${r.songs_missing} more.` : ""} Found more? Write the full number.</p>
        <div className="proof-link"><input id="cnt" className="input" inputMode="numeric" placeholder={`e.g. ${r.songs_sent + 2}`} value={n} onChange={(e) => setN(e.target.value.replace(/\D/g, ""))} /><button className="btn ghost" disabled={Number(n) <= r.songs_sent} onClick={() => act({ action: "count", songs: n }, "The member has been asked to add the missing songs, and pays only the difference.")}>Ask for the rest</button></div>
      </div>}
      {r.songs.length > 1 && <details><summary>All songs sent with this one</summary><div className="people">{r.songs.map((s) => <div key={s.id}>{s.id === workId ? <span><b>{s.title}</b><small>This song</small></span> : <Link className="rowlink" href={`/staff/works/${s.id}`}><b>{s.title}</b></Link>}<Badge status={s.status} label={s.status_label} /></div>)}</div></details>}
    </section>
  );
}

const day = (d: string) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

/** What the member said about everyone who helped, and whether the people named have answered. */
function WhoHelped({ c }: { c: Credits }) {
  if (!c.answered && !c.asked.length && !c.performers.length) return null;
  return (
    <section className="panel">
      <div className="panel-head"><h2>Who helped to make it</h2></div>
      {c.performers.length > 0 && <KV k="Also performing">{c.performers.map((p) => `${p.name} (${p.wrote ? "also a writer" : p.wrote === false ? "did not write, says the member" : "not asked"})`).join(", ")}</KV>}
      {c.beat && <KV k="Beat or music">{c.beat}{c.beat_by ? `: ${c.beat_by}` : ""}</KV>}
      {c.answered && <KV k="Part of another song">{c.borrowed || "No, says the member"}</KV>}
      {c.asked.length > 0 && (
        <div className="people">
          {c.asked.map((p) => <div key={p.as + p.name}><span><b>{p.name}</b><small>{p.as === "writer" ? "Asked to confirm their share" : "Asked if they wrote any of it"} on {day(p.told_at)}{p.reminders ? `, reminded ${p.reminders === 1 ? "once" : "twice"}` : ""}</small></span><Badge status={p.answered ? "VERIFIED" : "PENDING"} label={p.answered ? "Answered" : p.waiting ? `Until ${day(p.until)}` : "Did not answer in time"} /></div>)}
        </div>
      )}
    </section>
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
  const files = [
    ...(d.has_artwork ? [{ path: `/staff/files/artwork/${d.id}/`, title: "Front cover" }] : []), ...(d.has_artwork_back ? [{ path: `/staff/files/artwork/${d.id}/?side=back`, title: "Back cover" }] : []),
    ...(d.album && d.album_receipt ? [{ path: `/staff/files/album-receipt/${d.album.id}/`, title: "Studio receipt" }] : []),
    ...d.documents.map((x) => ({ path: `/staff/files/work-document/${x.id}/`, title: x.label })), ...d.recordings.map((x) => ({ path: `/staff/files/recording/${x.id}/`, title: "Recording" })),
  ];
  const view = (path: string, title?: string) => openFile(path, title, files);
  const approve = async () => {
    try {
      const r = await post<{ membership_given: string | null }>(`/staff/works/${id}/approve/`, { note });
      setMsg({ kind: "green", text: r.membership_given ? `Work approved, and ${d.submitted_by_name} is now a member. Their number is ${r.membership_given}.` : "Approved. The work is now registered." });
      await reload(); window.scrollTo({ top: 0 });
    } catch (e) { setMsg({ kind: "red", text: e instanceof Error ? e.message : "Failed" }); window.scrollTo({ top: 0 }); }
  };
  const waiting = d.status === "SUBMITTED";
  const own = d.ownership;
  const needsNote = own.status === "incomplete" || !!d.credits.wait;
  const blocked = own.status === "conflict" || own.status === "disputed";
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <Link className="back" href="/staff/works">All works</Link>
          <div className="row"><b>Work · {d.reference}</b><Badge status={d.status} label={d.status_label} /></div>
          <h1 className="fig mn">{d.title}</h1>
          <div className="s">{`${d.album ? `Track on “${d.album.title}” · ` : ""}${d.work_type} · ${d.language || "language not given"} · submitted by ${d.submitted_by_name}${d.submitted_by_number ? ` (${d.submitted_by_number})` : ""}${d.on_behalf_of ? ` on behalf of ${d.on_behalf_of}` : ""}`}</div>
          <div className="tools above">
            {d.status === "APPROVED" && <button className="btn" onClick={() => run(() => download(`/staff/works/${id}/clearance.pdf`, `ZAMCOPS-clearance-${d.reference}.pdf`), "Clearance letter downloaded.")}>Clearance letter</button>}
            {d.album && d.album_letter && <button className="btn ghost" onClick={() => run(() => download(`/staff/works/${id}/album-clearance.pdf`, `ZAMCOPS-clearance-album-${d.album!.id}.pdf`), "Album letter downloaded.")}>Album letter</button>}
          </div>
        </div>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {d.duplicate_flag && <Alert kind="red"><b>Possible duplicate.</b> {d.duplicate_flag}</Alert>}
      {d.rejection_reason && <Alert><b>Previously rejected:</b> {d.rejection_reason}</Alert>}
      </section>

      {d.release && <Listen r={d.release} song={d.listen_url} workId={d.id} onDone={(text) => { setMsg({ kind: "green", text }); void reload(); window.scrollTo({ top: 0 }); }} onError={(text) => { setMsg({ kind: "red", text }); window.scrollTo({ top: 0 }); }} />}

      <section className="panel">
        <div className="panel-head"><h2>Writers and shares</h2></div>
        {d.contributions.length === 0 && <p className="muted">No writers recorded yet.</p>}
        {d.contributions.map((c) => (
          <div key={c.id} className="row spread lined">
            <div><b>{c.name}</b> <span className="muted">· {c.role_label}</span><div className="small muted">{c.is_member ? "ZAMCOPS member" : c.on_register ? "On the ZAMCOPS register" : "Not a member"}{c.ipi ? ` · IPI ${c.ipi}` : c.is_member ? " · IPI not issued yet" : ""}{c.dispute_note ? ` · “${c.dispute_note}”` : ""}</div></div>
            <div className="row tight"><span className="num">{c.share}%</span><Badge status={c.confirmation} label={c.confirmation_label} /></div>
          </div>))}
      </section>

      {(d.status === "APPROVED" || d.status === "IMPORTED") && <SongChanges id={d.id} onChanged={() => void reload()} />}

      <WhoHelped c={d.credits} />

      <section className="panel">
        <div className="panel-head"><h2>Ownership check</h2></div>
        <p><Badge status={own.status === "complete" ? "VERIFIED" : own.status === "incomplete" ? "PENDING" : "REJECTED"} label={own.status} /></p>
        {own.issues.length > 0 && <ul>{own.issues.map((i, k) => <li key={k}>{i}</li>)}</ul>}
        {d.claims.map((c) => (
          <div key={c.id} className={c.current ? "row spread lined" : "row spread lined past"}>
            <div><b>{c.holder}</b> <span className="muted">· {c.kind_label} · {c.rights_category} · {c.territory}{c.holder_ipi ? ` · IPI ${c.holder_ipi}` : ""}</span>{c.dispute_note && <div className="small">“{c.dispute_note}”</div>}</div>
            <div className="row tight">
              <span className="num">{c.percentage}%</span><Badge status={c.verification} />
              {waiting && c.current && <>
                <button className="btn small ghost" onClick={() => run(() => post(`/staff/claims/${c.id}/verify/`), "Claim verified.")}>Verify</button>
                {c.verification !== "DISPUTED" && <ReasonButton label="Dispute" kind="ghost" prompt="What is disputed? This opens a case with a 30-day deadline." onSubmit={(note) => run(() => post(`/staff/claims/${c.id}/dispute/`, { note }), "Case opened.")} />}
              </>}
            </div>
          </div>))}
      </section>

      <section className="panel">
        {d.needs_cover && !d.has_artwork && <Alert kind="red">No front cover is provided.</Alert>}
        <div className="panel-head"><h2>Covers</h2></div>
        <div className="pair">
          {(["front", "back"] as const).filter((side) => side === "front" || d.has_artwork_back).map((side) => {
            const path = `/staff/files/artwork/${d.id}/${side === "back" ? "?side=back" : ""}`;
            return <div key={side}><div className="kv-k">{side} cover</div><PrivateImage path={`/api/zam${path}`} alt={`${side} cover`} onOpen={() => view(path, `${side} cover`)} /></div>;
          })}
        </div>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Files</h2></div>
        {d.documents.length + d.recordings.length === 0 && !d.album_receipt && <p className="muted">No files.</p>}
        {d.album && d.album_receipt && <div className="row spread lined"><span><b>Studio receipt</b> <span className="muted">once for the album “{d.album.title}”</span></span><button className="btn small ghost" onClick={() => view(`/staff/files/album-receipt/${d.album!.id}/`)}>View</button></div>}
        {d.documents.map((x) => <div key={`d${x.id}`} className="row spread lined"><span><b>{x.label}</b> <span className="muted">{x.description}</span></span><button className="btn small ghost" onClick={() => view(`/staff/files/work-document/${x.id}/`)}>View</button></div>)}
        {d.recordings.map((x) => <div key={`r${x.id}`} className="row spread lined"><span><b>Recording</b> <span className="muted">{x.format}</span></span><button className="btn small ghost" onClick={() => view(`/staff/files/recording/${x.id}/`)}>Open</button></div>)}
        {d.youtube_url && <p><a className="yt-link" href={d.youtube_url} target="_blank" rel="noopener noreferrer">Play on YouTube</a></p>}
        {d.lyrics && <details><summary>Lyrics</summary><pre className="whitespace-pre-wrap">{d.lyrics}</pre></details>}
      </section>

      {d.disputes.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h2>Dispute cases</h2></div>
          {d.disputes.map((x) => (
            <Link key={x.id} href={`/staff/disputes?case=${x.id}`} className="rec-row">
              <span><b className="num">{x.reference}</b><small className="muted">Decision due {new Date(x.deadline).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}</small></span>
              <Badge status={x.status === "RESOLVED" ? "VERIFIED" : x.status === "WITHDRAWN" ? "CANCELLED" : "DISPUTED"} label={x.status_label} />
            </Link>
          ))}
        </section>
      )}
      {d.isrc_recordings.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h2>Recordings (ISRC)</h2></div>
          {d.isrc_recordings.map((r) => <div key={r.id} className="rec-row"><span><b className="num">{r.isrc_display}</b><small className="muted">{r.performer}{r.release_year ? ` · ${r.release_year}` : ""}{r.label ? ` · ${r.label}` : ""}</small></span></div>)}
        </section>
      )}
      {d.iswc && <section className="panel"><div className="panel-head"><h2>ISWC</h2></div><KV k={d.iswc.state_label}><span className="num">{d.iswc.iswc}</span></KV></section>}
      {d.superseded.length > 0 && <p className="small muted">{d.superseded.length} earlier claim(s) superseded. {d.override_note && `Approval note: ${d.override_note}`}</p>}

      {waiting && (
        <section className="panel">
          <div className="panel-head"><h2>Decision</h2></div>
          {d.gives_membership && <Alert><b>{d.submitted_by_name} is an applicant.</b> This would be their first approved work, so approving it also gives them their membership and number.</Alert>}
          {d.sent_back && <Alert kind="red">This person&apos;s application was sent back to them. Open it again under Applications before approving their work.</Alert>}
          {blocked && <Alert kind="red">Approval is blocked while ownership is {own.status}. Resolve it, or reject the work.</Alert>}
          {d.credits.wait && <Alert>{d.credits.wait}</Alert>}
          {own.status === "incomplete" && <Alert>Ownership is incomplete. You may still approve, but you must record why.</Alert>}
          {needsNote && <><label className="small font-semibold" htmlFor="note">Approval note</label><textarea id="note" className="input" value={note} onChange={(e) => setNote(e.target.value)} /></>}
          <div className="row above">
            <button className="btn" disabled={blocked || d.sent_back || (needsNote && !note.trim())} onClick={() => approve()}>{d.gives_membership ? "Approve work and give membership" : "Approve work"}</button>
            <ReasonButton label="Send back" prompt="Reason (the member will see this)" onSubmit={(reason) => run(() => post(`/staff/works/${id}/reject/`, { reason }), "Work sent back with your reason.")} />
          </div>
        </section>
      )}
    </div>
  );
}
