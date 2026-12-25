"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AskForChanges, Holders, type Request, type Sharing } from "@/components/WorkEdit";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type W = { id: number; main_id: string; title: string; other_titles: string[]; iswc: string; status: string; registration_date: string | null; synced_at: string; problems: string[]; sharing: Sharing; can_ask: boolean; requests: Request[] };

export default function HeldWork() {
  const { id } = useParams<{ id: string }>();
  const { data: w, error, loading, reload } = useApi<W>(`/me/wipo/works/${id}/`);
  if (loading && !w) return <Loading />;
  if (error || !w) return <LoadError message={error || "Work not found."} retry={reload} />;
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <Link className="back" href="/wipo">All my ZAMCOPS works</Link>
          <div className="row"><b className="num">{w.main_id}</b>{w.status && <Badge status={w.status === "VALID" ? "VERIFIED" : "PENDING"} label={w.status.charAt(0) + w.status.slice(1).toLowerCase().replaceAll("_", " ")} />}</div>
          <h1 className="fig mn">{w.title || "(untitled)"}</h1>
        </div>
        {w.problems.map((p) => <Alert key={p}>{p}</Alert>)}
        <dl>
          <dt>Other titles</dt><dd>{w.other_titles.join(", ") || "None"}</dd>
          <dt>ISWC</dt><dd className="mono">{w.iswc || "Not issued yet"}</dd>
          <dt>Registered</dt><dd>{w.registration_date ? date(w.registration_date) : "—"}</dd>
        </dl>
      </section>
      <section className="panel"><div className="panel-head"><h2>Writers and shares</h2></div><Holders s={w.sharing} /></section>
      <AskForChanges url={`/me/wipo/works/${w.id}/`} start={{ title: w.title, other_titles: w.other_titles, iswc: w.iswc, sharing: w.sharing }} canAsk={w.can_ask} requests={w.requests} onDone={reload} />
      <p className="small muted">Last copied from ZAMCOPS&apos;s main records on {date(w.synced_at)}.</p>
    </div>
  );
}
