"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Cover } from "@/components/Cover";
import { Badge, Loading, LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { Work } from "@/lib/types";

const FILTERS = [["", "All"], ["DRAFT", "Drafts"], ["SUBMITTED", "In review"], ["APPROVED", "Approved"], ["REJECTED", "Changes"]];

function List() {
  const [status, setStatus] = useState(useSearchParams().get("status") ?? "");
  const [q, setQ] = useState("");
  const qs = new URLSearchParams({ ...(status && { status }), ...(q && { q }) }).toString();
  const { data, error, loading, reload } = useApi<Work[]>(`/works/${qs ? `?${qs}` : ""}`);
  const all = useApi<Work[]>("/works/");
  const n = (st: string) => (all.data ?? []).filter((w) => w.status === st).length;
  const total = all.data?.length ?? 0;
  const filtered = !!(status || q);
  return (
    <div className="phones">
      <section className="phone">
        <div className="st-top"><span /><b>Library</b><span /></div>
        <div className="st-card">
          <div className="row"><b>Works registered</b></div>
          <div className="fig num">{total}</div>
          <div className="s">{total === 0 ? "Start with your first song." : `${n("APPROVED")} approved · ${n("SUBMITTED")} in review`}</div>
          <Link href="/works/new" className="st-card-btn">Register a work</Link>
        </div>
        <div className="pf-stats">
          <div><span>Approved</span><b className="num">{n("APPROVED")}</b></div>
          <div><span>In review</span><b className="num">{n("SUBMITTED")}</b></div>
          <div><span>Drafts</span><b className="num">{n("DRAFT")}</b></div>
          {n("REJECTED") > 0 && <div><span>Needs changes</span><b className="num pf-bad">{n("REJECTED")}</b></div>}
        </div>
        <div className="pf-btns"><Link href="/albums" className="pf-btn">Albums</Link><Link href="/royalties" className="pf-btn">Royalties</Link></div>
      </section>
      <section className="phone">
        <div className="st-top"><span /><b>Your works</b><span /></div>
        <input className="pf-search" type="search" placeholder="Search title, reference or writer" aria-label="Search works" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="pills pf-filters" role="group" aria-label="Filter by status">
          {FILTERS.map(([v, l]) => <button key={v} aria-pressed={status === v} onClick={() => setStatus(v)}>{l}</button>)}
        </div>
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? (
          <div className="pf-empty">
            <h2 className="st-h">{filtered ? "No works match" : "Nothing registered yet"}</h2>
            <p className="st-empty">{filtered ? "Try a different filter or search." : "Registered works appear here once you save them."}</p>
            {!filtered && <Link href="/works/new" className="pf-btn primary">Register your first work</Link>}
          </div>
        ) : data.map((w) => (
          <Link key={w.id} href={`/works/${w.id}`} className="pf-item">
            <span className="pf-thumb"><Cover workId={w.id} title={w.title} has={w.has_artwork} /></span>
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
