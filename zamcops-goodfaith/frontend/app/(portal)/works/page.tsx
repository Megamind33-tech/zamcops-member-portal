"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { HeldWorksList } from "@/components/HeldWorks";
import { NeedsActive } from "@/components/NeedsActive";
import { Cover } from "@/components/Cover";
import { Badge, Loading, LoadError, Empty } from "@/components/ui";
import { lockState } from "@/components/Shell";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Work } from "@/lib/types";

const FILTERS = [["", "All"], ["DRAFT", "Drafts"], ["SUBMITTED", "In review"], ["APPROVED", "Approved"], ["REJECTED", "Changes"]];

function List() {
  const { member } = useSession();
  const ended = !!member && lockState(member) === "expired";
  const [status, setStatus] = useState(useSearchParams().get("status") ?? "");
  const [q, setQ] = useState("");
  const qs = new URLSearchParams({ ...(status && { status }), ...(q && { q }) }).toString();
  const { data, error, loading, reload } = useApi<Work[]>(`/works/${qs ? `?${qs}` : ""}`);
  const all = useApi<Work[]>("/works/");
  const n = (st: string) => (all.data ?? []).filter((w) => w.status === st).length;
  const total = all.data?.length ?? 0;
  const held = useApi<{ works?: { counts: { all: number } } }>("/me/wipo/").data?.works?.counts.all ?? 0;
  const filtered = !!(status || q);
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>My works</h1></div>
          <div className="fig num">{(total + held).toLocaleString()}</div>
          <div className="s">{held > 0 ? `${held.toLocaleString()} already held by ZAMCOPS, ${total} registered here` : total === 0 ? "Start with your first song." : total === 1 ? "work in your repertoire" : "works in your repertoire"}</div>
          {ended ? <Link href="/membership" className="btn">Renew to register more</Link> : <Link href="/works/new" className="btn">Register your music</Link>}
        </div>
        <div className="stats three">
          <div><span>Approved</span><b className="num">{n("APPROVED")}</b></div>
          <div><span>In review</span><b className="num">{n("SUBMITTED")}</b></div>
          <div><span>Drafts</span><b className="num">{n("DRAFT")}</b></div>
          {n("REJECTED") > 0 && <div><span>Needs changes</span><b className="num bad">{n("REJECTED")}</b></div>}
        </div>
        <div className="row">{!ended && <Link href="/albums" className="btn ghost">Singles and albums</Link>}<Link href="/royalties" className="btn ghost">Royalties</Link></div>
      </section>
      <HeldWorksList />
      <section className="panel">
        <div className="panel-head"><h2>Works you registered here</h2></div>
        <input className="search" type="search" placeholder="Search title, reference or writer" aria-label="Search works" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="filters" role="group" aria-label="Filter by status">
          {FILTERS.map(([v, l]) => <button key={v} aria-pressed={status === v} onClick={() => setStatus(v)}>{l}</button>)}
        </div>
        {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? (
          <Empty title={filtered ? "No works match" : "Nothing registered yet"} action={!filtered && !ended && <Link href="/works/new" className="btn">Register your music</Link>}>{filtered ? "Try a different filter or search." : "Registered works appear here once you save them."}</Empty>
        ) : data.map((w) => (
          <Link key={w.id} href={`/works/${w.id}`} className="entry">
            <span className="thumb"><Cover workId={w.id} title={w.title} has={w.has_artwork} /></span>
            <span><b>{w.title}</b><small className="num">{w.reference}{w.iswc?.iswc ? ` · ${w.iswc.iswc}` : ""}</small></span>
            <Badge status={w.status} label={w.status_label} />
          </Link>
        ))}
      </section>
    </div>
  );
}

export default function WorksPage() {
  return <NeedsActive><Suspense fallback={<Loading />}><List /></Suspense></NeedsActive>;
}
