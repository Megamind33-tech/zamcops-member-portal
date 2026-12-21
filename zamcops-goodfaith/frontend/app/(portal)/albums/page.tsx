"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Field, LoadError } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Album, AlbumDetail } from "@/lib/types";

function Body() {
  const router = useRouter();
  const { data, error, loading, reload } = useApi<Album[]>("/albums/");
  const [title, setTitle] = useState(""); const [err, setErr] = useState("");
  async function create(e: React.FormEvent) {
    e.preventDefault();
    try { const a = await post<AlbumDetail>("/albums/", { title }); router.push(`/albums/${a.id}`); } catch (x) { setErr(x instanceof Error ? x.message : "Failed"); }
  }
  const covers = (x: Album) => (x.has_artwork && x.has_artwork_back ? "covers done" : x.has_artwork || x.has_artwork_back ? "one cover missing" : "no covers");
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Albums and EPs</b></div>
          <div className="fig num">{data?.length ?? 0}</div>
          <div className="s">An album or EP holds up to 10 tracks. You add the front cover, back cover and studio receipt once, for all of them.</div>
        </div>
        {err && <Alert kind="red">{err}</Alert>}
        <form onSubmit={create} className="pf-new">
          <Field label="New album title" htmlFor="at"><input id="at" className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Kopala Nights" /></Field>
          <button className="btn" disabled={!title.trim()}>Start album</button>
        </form>
      </section>
      <section className="phone">
        <div className="pf-head"><h2>Your albums</h2></div>
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? (
          <div className="pf-empty">
            <h2 className="st-h">No albums yet</h2>
            <p className="st-empty">Single works are registered from My Works. Start an album when you are releasing several tracks together.</p>
          </div>
        ) : data.map((a) => (
          <Link key={a.id} href={`/albums/${a.id}`} className="pf-item">
            <span className="pf-thumb coin" aria-hidden>{a.title.trim().charAt(0).toUpperCase()}</span>
            <span><b>{a.title}</b><small className="num">{a.reference} · {a.track_count}/{a.max_tracks} tracks</small><small>{covers(a)} · receipt {a.has_receipt ? "attached" : "missing"}</small></span>
            <Badge status={a.status} label={a.status_label} />
          </Link>
        ))}
      </section>
    </div>
  );
}
export default function Page() { return <NeedsActive><Body /></NeedsActive>; }
