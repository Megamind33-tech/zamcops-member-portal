"use client";
import Link from "next/link";
import { NeedsActive } from "@/components/NeedsActive";
import { count } from "@/components/Release";
import { Badge, LoadError, Loading, Empty } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { Album } from "@/lib/types";

const next = (a: Album) => (a.songs_missing ? `${count(a.songs_missing)} missing` : a.audio_wanted ? "Recordings needed" : a.editable ? (a.can_submit ? "Ready to send" : "Not finished") : "");

function Body() {
  const { data, error, loading, reload } = useApi<Album[]>("/albums/");
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Singles and albums</h1></div>
          <div className="fig num">{data?.length ?? 0}</div>
          <div className="s">Send a link, say who wrote it, pay.</div>
          <div className="tools"><Link href="/works/new" className="btn">Register your music</Link><Link href="/works/new/profile" className="btn ghost">Register my whole profile</Link></div>
        </div>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Your releases</h2></div>
        {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? (
          <Empty title="Nothing here yet" action={<Link href="/works/new" className="btn">Register your music</Link>}>Your singles and albums appear here as soon as you start one.</Empty>
        ) : data.map((a) => (
          <Link key={a.id} href={`/albums/${a.id}`} className="entry">
            <span className="thumb coin" aria-hidden>{a.title.trim().charAt(0).toUpperCase()}</span>
            <span><b>{a.title}</b><small>{[a.artist, count(a.track_count), next(a)].filter(Boolean).join(", ")}</small></span>
            <Badge status={a.status} label={a.status_label} />
          </Link>
        ))}
      </section>
    </div>
  );
}
export default function Page() { return <NeedsActive><Body /></NeedsActive>; }
