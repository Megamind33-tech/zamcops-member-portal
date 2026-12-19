"use client";
import { useParams } from "next/navigation";
import { Badge, Loading } from "@/components/ui";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type V = { found: boolean; valid: boolean; name: string; category: string; member_number: string; valid_until: string | null };

/** Public. Shows name, category and validity only — nothing else about a member is ever exposed here. */
export default function VerifyMember() {
  const { number } = useParams<{ number: string }>();
  const { data, loading } = useApi<V>(`/verify/${encodeURIComponent(number)}/`);
  if (loading) return <div className="public"><Loading /></div>;
  return (
    <div className="public">
      <div className="eyebrow">ZAMCOPS · Membership check</div>
      {data?.found ? (
        <div className="cert" style={{ marginTop: 14 }}>
          <Badge status={data.valid ? "ACTIVE" : "LAPSED"} label={data.valid ? "Valid member" : "Not currently valid"} />
          <h1 style={{ fontSize: 34, margin: "14px 0 4px" }}>{data.name}</h1>
          <p className="muted" style={{ margin: 0 }}>{data.category}</p>
          <p className="num" style={{ fontSize: 20, margin: "16px 0 0" }}>{data.member_number}</p>
          {data.valid && <p className="muted small">Valid until {date(data.valid_until)}</p>}
        </div>
      ) : (
        <div className="callout red" style={{ marginTop: 14 }}><b>No member found</b> with number “{number}”. Check the certificate and try again.</div>
      )}
    </div>
  );
}
