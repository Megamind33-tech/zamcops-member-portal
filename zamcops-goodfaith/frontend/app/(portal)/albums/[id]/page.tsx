"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { PrivateImage } from "@/components/Cover";
import { Alert, Badge, Field, Loading, LoadError } from "@/components/ui";
import { post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { AlbumDetail } from "@/lib/types";

function Body({ id }: { id: string }) {
  const { data: a, error, loading, reload, setData } = useApi<AlbumDetail>(`/albums/${id}/`);
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const [t, setT] = useState({ title: "", language: "" });
  const [ver, setVer] = useState(0);
  if (loading) return <Loading />;
  if (error || !a) return <LoadError message={error || "Album not found."} retry={reload} />;
  const say = (kind: "" | "red" | "green", text: string) => setMsg({ kind, text });
  const run = async (fn: () => Promise<AlbumDetail>, ok: string) => { try { setData(await fn()); setVer((v) => v + 1); say("green", ok); } catch (e) { say("red", e instanceof Error ? e.message : "Failed"); } };
  const file = (path: string, extra: Record<string, string>, ok: string) => async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]; e.target.value = "";
    if (!f) return;
    const fd = new FormData(); Object.entries(extra).forEach(([k, v]) => fd.set(k, v)); fd.set("file", f);
    await run(() => upload<AlbumDetail>(path, fd), ok);
  };
  const full = a.tracks.length >= a.max_tracks;
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b className="num">Album · {a.reference}</b></div>
          <div className="fig mn">{a.title}</div>
          <div className="s">{a.track_count} of {a.max_tracks} tracks</div>
          <div className="pf-tools" style={{ marginTop: 12 }}><Badge status={a.status} label={a.status_label} /><Link className="btn small" href="/albums">← Albums</Link></div>
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      </section>

      <section className="phone">
      <section className="card" style={{ marginBottom: 14 }}>
        <h2>Front and back cover <span className="badge copper" style={{ verticalAlign: "middle" }}>Once for the whole album</span></h2>
        <p className="muted small" style={{ marginTop: -6 }}>The covers you will use to market this release. Generic or placeholder covers are not accepted. Tracks do not need their own.</p>
        <div className="grid g2">
          {(["front", "back"] as const).map((side) => {
            const has = side === "front" ? a.has_artwork : a.has_artwork_back;
            return (
              <label key={`${side}${ver}`} className={`upload-drop ${has ? "ok" : ""}`} style={{ minHeight: 200 }}>
                {has && <div style={{ width: "100%", maxWidth: 180 }}><PrivateImage path={`/api/zam/albums/${a.id}/artwork/?side=${side}&v=${ver}`} alt={`${side} cover`} /></div>}
                <b>{has ? `✓ ${side} cover` : `Tap to add the ${side} cover`}</b>
                <span className="small muted">{has ? (a.editable ? "Tap to replace" : "") : "JPG, PNG or WebP"}</span>
                {a.editable && <input type="file" hidden accept="image/jpeg,image/png,image/webp" onChange={file(`/albums/${a.id}/artwork/`, { side }, `${side === "front" ? "Front" : "Back"} cover added.`)} />}
              </label>
            );
          })}
        </div>
      </section>

      <section className="card" style={{ marginBottom: 14 }}>
        <h2>Studio receipt <span className="badge copper" style={{ verticalAlign: "middle" }}>Once for the whole album</span></h2>
        <p className="muted small" style={{ marginTop: -6 }}>One receipt from the studio that recorded the album. Your identity is already verified in Account.</p>
        <label className={`upload-drop ${a.has_receipt ? "ok" : ""}`}>
          <b>{a.has_receipt ? "✓ Studio receipt attached" : "Tap to add the studio receipt"}</b><span className="small muted">PDF, JPG or PNG</span>
          {a.editable && <input type="file" hidden accept=".pdf,.jpg,.jpeg,.png" onChange={file(`/albums/${a.id}/receipt/`, {}, "Studio receipt added.")} />}
        </label>
      </section>

      </section>

      <section className="phone">
      <section className="card" style={{ marginBottom: 14 }}>
        <h2>Tracks</h2>
        {a.tracks.length === 0 && <p className="muted">No tracks yet. Add the first one below.</p>}
        {a.tracks.map((w, i) => (
          <div key={w.id} className="row spread" style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
            <div><span className="muted num">{i + 1}.</span> <Link className="rowlink" href={`/works/${w.id}`}><b>{w.title}</b></Link><div className="small muted">{w.writers ? `${w.writers} writer${w.writers > 1 ? "s" : ""}` : "No writers yet"}{w.language ? ` · ${w.language}` : ""}</div></div>
            <div className="row" style={{ gap: 8 }}>
              <Badge status={w.status} label={w.status_label} />
              <Link className="btn small ghost" href={`/works/${w.id}?step=2`}>Writers &amp; shares</Link>
              {a.editable && <button className="btn small danger" onClick={() => run(() => post<AlbumDetail>(`/albums/${a.id}/tracks/${w.id}/remove/`), "Track removed.")}>Remove</button>}
            </div>
          </div>))}
        {a.editable && (full ? <Alert>An album holds at most {a.max_tracks} tracks.</Alert> : (
          <form style={{ marginTop: 14 }} onSubmit={(e) => { e.preventDefault(); void run(() => post<AlbumDetail>(`/albums/${a.id}/tracks/`, t), "Track added. Now add its writers and shares.").then(() => setT({ title: "", language: "" })); }}>
            <div className="grid g2">
              <Field label="Track title" htmlFor="tt"><input id="tt" className="input" value={t.title} onChange={(e) => setT({ ...t, title: e.target.value })} /></Field>
              <Field label="Language" htmlFor="tl"><input id="tl" className="input" value={t.language} onChange={(e) => setT({ ...t, language: e.target.value })} /></Field>
            </div>
            <button className="btn ghost" disabled={!t.title.trim()}>Add track</button>
          </form>
        ))}
      </section>

      </section>

      {a.editable && (
        <section className="phone">
          <h2 className="st-h">Submit the album</h2>
          {a.missing.length > 0 ? <Alert>Still needed: {a.missing.join(", ")}.</Alert> : <p>Everything is in place. Submitting sends all {a.track_count} tracks to ZAMCOPS for review, each one reviewed on its own.</p>}
          <button className="btn copper" disabled={!a.can_submit} onClick={() => run(() => post<AlbumDetail>(`/albums/${a.id}/submit/`), "Submitted. ZAMCOPS will review each track.")}>Submit album</button>
        </section>
      )}
    </div>
  );
}
export default function Page() { const { id } = useParams<{ id: string }>(); return <NeedsActive><Body id={id} /></NeedsActive>; }
