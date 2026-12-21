"use client";
import { useParams } from "next/navigation";
import { PublicFrame } from "@/components/PublicFrame";
import { Badge, Loading, LoadError } from "@/components/ui";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type V = { found: boolean; valid: boolean; name: string; category: string; member_number: string; valid_until: string | null };

/** Public. Shows name, category and validity only — nothing else about a member is ever exposed here. */
export default function VerifyMember() {
  const { number } = useParams<{ number: string }>();
  const { data, error, notFound, loading, reload } = useApi<V>(`/verify/${encodeURIComponent(number)}/`);
  if (loading) return <PublicFrame><section className="phone"><Loading /></section></PublicFrame>;
  if (error && !notFound) return <PublicFrame><section className="phone"><h1 className="st-h">We could not check this</h1><LoadError message={error} retry={reload} /></section></PublicFrame>;
  return (
    <PublicFrame>
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>ZAMCOPS · Membership check</b></div>
          {data?.found ? (
            <>
              <h1 className="fig">{data.name}</h1>
              <div className="s">{data.category} · <span className="num">{data.member_number}</span>{data.valid && <> · Valid until {date(data.valid_until)}</>}</div>
            </>
          ) : (
            <>
              <h1 className="fig">No member found</h1>
              <div className="s">Nobody has the number “{number}”. Check the certificate and try again.</div>
            </>
          )}
        </div>
        {data?.found && <div style={{ marginTop: 14 }}><Badge status={data.valid ? "ACTIVE" : "LAPSED"} label={data.valid ? "Valid member" : "Not currently valid"} /></div>}
      </section>
    </PublicFrame>
  );
}
