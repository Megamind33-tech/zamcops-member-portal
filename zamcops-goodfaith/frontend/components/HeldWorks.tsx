"use client";
import Link from "next/link";
import { useState } from "react";
import { Badge, Empty, Loading } from "@/components/ui";
import { useApi } from "@/lib/hooks";

type Row = { id: number; main_id: string; title: string; iswc: string; problems: string[]; reports: { status: string }[] };
type Held = { status: string; works?: { page: number; pages: number; results: Row[]; counts: { all: number; problems: number } } };

/** The works ZAMCOPS already held for a member before the portal, once their record is linked. */
export function HeldWorks() {
  const n = useApi<Held>("/me/wipo/").data?.works?.counts;
  if (!n?.all) return null;
  return (
    <section className="next" aria-label="Works ZAMCOPS holds for you">
      <div>
        <h2>ZAMCOPS holds {n.all.toLocaleString()} {n.all === 1 ? "work" : "works"} for you</h2>
        <p>{n.problems > 0 ? `${n.problems.toLocaleString()} ${n.problems === 1 ? "has" : "have"} a problem to put right.` : "Check that nothing is missing."}</p>
      </div>
      <Link href="/works" className="btn">See my works</Link>
    </section>
  );
}

/** The same works listed one by one on My works. Each opens to be read and corrected. */
export function HeldWorksList() {
  const [q, setQ] = useState(""); const [page, setPage] = useState(1);
  const d = useApi<Held>(`/me/wipo/?page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`).data?.works;
  if (!d) return q ? <Loading /> : null;
  if (!d.counts.all) return null;
  return (
    <section className="panel" aria-label="Works ZAMCOPS already holds">
      <div className="panel-head"><h2>Works ZAMCOPS already holds ({d.counts.all.toLocaleString()})</h2></div>
      <p className="muted">Open a work to see everyone on it, and to ask for a change if something is wrong.</p>
      <input className="search" type="search" placeholder="Search title, ISWC or work number" aria-label="Search works ZAMCOPS already holds" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      {d.results.length === 0 && <Empty title="No works match">Try part of the title.</Empty>}
      {d.results.map((w) => {
        const asked = w.reports.some((r) => r.status === "OPEN");
        return (
          <Link key={w.id} href={`/wipo/works/${w.id}`} className="rec-row">
            <span><b>{w.title || "(untitled)"}</b><small className="muted num">{w.main_id}{w.iswc ? `, ISWC ${w.iswc}` : ", no ISWC yet"}</small></span>
            <Badge status={asked || w.problems.length ? "PENDING" : "VERIFIED"} label={asked ? "Change asked for" : w.problems.length ? "Check this" : "Registered"} />
          </Link>
        );
      })}
      {d.pages > 1 && <div className="row spread"><span className="small muted">Page {d.page} of {d.pages}</span><span className="row tight"><button className="btn small ghost" disabled={d.page <= 1} onClick={() => setPage(d.page - 1)}>Previous</button><button className="btn small ghost" disabled={d.page >= d.pages} onClick={() => setPage(d.page + 1)}>Next</button></span></div>}
    </section>
  );
}
