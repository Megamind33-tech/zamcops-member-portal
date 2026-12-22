"use client";
import { useParams } from "next/navigation";
import { PublicFrame } from "@/components/PublicFrame";
import { Loading, LoadError } from "@/components/ui";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type V = { found: boolean; valid: boolean; reference: string; title: string; clearance_number: string; registered_on: string | null; registered_by: string; member_number: string | null; songs?: { reference: string; title: string }[] };

export default function VerifyClearance() {
  const { reference } = useParams<{ reference: string }>();
  const { data, error, notFound, loading, reload } = useApi<V>(`/verify/work/${encodeURIComponent(reference)}/`);
  if (loading) return <PublicFrame><section className="panel"><Loading /></section></PublicFrame>;
  if (error && !notFound) return <PublicFrame><section className="panel"><h1 className="panel-title">We could not check this</h1><LoadError message={error} retry={reload} /></section></PublicFrame>;
  const ok = !!(data?.found && data.valid);
  return (
    <PublicFrame>
      <section className="panel">
        <div className="top">
          <div className="row"><b>ZAMCOPS · Letter of clearance check</b></div>
          {ok && data ? (
            <>
              <h1 className="fig">{data.title}</h1>
              <div className="s">Valid: this {data.songs ? "album" : "work"} is registered with ZAMCOPS. <span className="num">{data.clearance_number}</span> · Registered by {data.registered_by}{data.member_number ? ` (${data.member_number})` : ""} · {data.registered_on ? date(data.registered_on) : "—"}</div>
            </>
          ) : data?.found ? (
            <>
              <h1 className="fig">Not currently valid</h1>
              <div className="s">The registration of “{data.title}” is not active. Contact ZAMCOPS.</div>
            </>
          ) : (
            <>
              <h1 className="fig">No registration found</h1>
              <div className="s">Nothing is registered under “{reference}”.</div>
            </>
          )}
        </div>
      </section>
      {ok && data?.songs && (
        <section className="panel">
          <div className="panel-head"><h2>Songs on this letter</h2></div>
          {data.songs.map((s) => <div key={s.reference} className="row spread lined"><b>{s.title}</b><span className="num small muted">{s.reference}</span></div>)}
        </section>
      )}
    </PublicFrame>
  );
}
