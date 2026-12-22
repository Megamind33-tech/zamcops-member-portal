"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Declaration } from "@/components/Declaration";
import { NeedsActive } from "@/components/NeedsActive";
import { PrivateImage } from "@/components/Cover";
import { Alert, Badge, Field, Loading, LoadError } from "@/components/ui";
import { download, post, upload } from "@/lib/api";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import type { AlbumDetail, Payment } from "@/lib/types";

function Body({ id }: { id: string }) {
  const { data: a, error, loading, reload, setData } = useApi<AlbumDetail>(`/albums/${id}/`);
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const [t, setT] = useState({ title: "", language: "" });
  const [ver, setVer] = useState(0);
  const [declared, setDeclared] = useState(false);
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
  const submit = async () => {
    try {
      const r = await post<AlbumDetail | { payment: Payment }>(`/albums/${id}/submit/`, { declared });
      if ("payment" in r) return await startPayment(r.payment.reference);
      setData(r); say("green", "Submitted. ZAMCOPS will review each track.");
    } catch (e) { say("red", e instanceof Error ? e.message : "Failed"); }
  };
  const full = a.tracks.length >= a.max_tracks;
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <Link className="back" href="/albums">Albums</Link>
          <div className="row"><b className="num">Album · {a.reference}</b></div>
          <h1 className="fig mn">{a.title}</h1>
          <div className="s">{a.track_count} of {a.max_tracks} tracks</div>
          <div className="tools above">
            <Badge status={a.status} label={a.status_label} />
            {a.letter && <button type="button" className="btn small" onClick={() => download(`/albums/${a.id}/clearance.pdf`, `ZAMCOPS-clearance-${a.reference}.pdf`).catch((e) => say("red", e.message))}>Download clearance letter</button>}
          </div>
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      </section>

      <section className="panel">
      <section className="card gap">
        <h2>Front and back cover</h2>
        <p className="muted small under">Once for the whole album.</p>
        <div className="grid g2">
          {(["front", "back"] as const).map((side) => {
            const has = side === "front" ? a.has_artwork : a.has_artwork_back;
            return (
              <label key={`${side}${ver}`} className={`upload-drop ${has ? "ok" : ""} tall`}>
                {has && <div className="w-full max-w-45"><PrivateImage path={`/api/zam/albums/${a.id}/artwork/?side=${side}&v=${ver}`} alt={`${side} cover`} /></div>}
                <b>{has ? `${side} cover added` : `Tap to add the ${side} cover`}</b>
                <span className="small muted">{has ? (a.editable ? "Tap to replace" : "") : "JPG, PNG or WebP"}</span>
                {a.editable && <input type="file" hidden accept="image/jpeg,image/png,image/webp" onChange={file(`/albums/${a.id}/artwork/`, { side }, `${side === "front" ? "Front" : "Back"} cover added.`)} />}
              </label>
            );
          })}
        </div>
      </section>

      <section className="card gap">
        <h2>Studio receipt</h2>
        <p className="muted small under">From the recording studio. Once for the whole album.</p>
        <label className={`upload-drop ${a.has_receipt ? "ok" : ""}`}>
          <b>{a.has_receipt ? "Studio receipt attached" : "Tap to add the studio receipt"}</b><span className="small muted">PDF, JPG or PNG</span>
          {a.editable && <input type="file" hidden accept=".pdf,.jpg,.jpeg,.png" onChange={file(`/albums/${a.id}/receipt/`, {}, "Studio receipt added.")} />}
        </label>
      </section>

      </section>

      <section className="panel">
      <section className="card gap">
        <h2>Tracks</h2>
        {a.tracks.length === 0 && <p className="muted">No tracks yet. Add the first one below.</p>}
        {a.tracks.map((w, i) => (
          <div key={w.id} className="row spread lined">
            <div><span className="muted num">{i + 1}.</span> <Link className="rowlink" href={`/works/${w.id}`}><b>{w.title}</b></Link><div className="small muted">{w.writers ? `${w.writers} writer${w.writers > 1 ? "s" : ""}` : "No writers yet"}{w.language ? ` · ${w.language}` : ""}</div></div>
            <div className="row tight">
              <Badge status={w.status} label={w.status_label} />
              <Link className="btn small ghost" href={`/works/${w.id}?step=2`}>Writers &amp; shares</Link>
              {a.editable && <button className="btn small danger" onClick={() => run(() => post<AlbumDetail>(`/albums/${a.id}/tracks/${w.id}/remove/`), "Track removed.")}>Remove</button>}
            </div>
          </div>))}
        {a.editable && (full ? <Alert>An album holds at most {a.max_tracks} tracks.</Alert> : (
          <form onSubmit={(e) => { e.preventDefault(); void run(() => post<AlbumDetail>(`/albums/${a.id}/tracks/`, t), "Track added. Now add its writers and shares.").then(() => setT({ title: "", language: "" })); }}>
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
        <section className="panel">
          <h2 className="panel-title">Submit the album</h2>
          {a.missing.length > 0 ? <Alert>Still needed: {a.missing.join(", ")}.</Alert> : <p>Everything is in place. Submitting sends all {a.track_count} tracks to ZAMCOPS for review, each one reviewed on its own.</p>}
          {a.can_submit && <Declaration checked={declared} onChange={setDeclared} />}
          <button className="btn" disabled={!a.can_submit || !declared} onClick={submit}>{Number(a.fee) > 0 ? `Pay ${kwacha(a.fee)} and submit` : "Submit album"}</button>
        </section>
      )}
    </div>
  );
}
export default function Page() { const { id } = useParams<{ id: string }>(); return <NeedsActive><Body id={id} /></NeedsActive>; }
