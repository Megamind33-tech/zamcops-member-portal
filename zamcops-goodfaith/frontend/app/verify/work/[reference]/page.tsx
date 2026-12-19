"use client";
import { useParams } from "next/navigation";
import { Loading } from "@/components/ui";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type V = { found: boolean; valid: boolean; reference: string; title: string; clearance_number: string; registered_on: string | null; registered_by: string; member_number: string | null };

export default function VerifyClearance() {
  const { reference } = useParams<{ reference: string }>();
  const { data, loading } = useApi<V>(`/verify/work/${encodeURIComponent(reference)}/`);
  if (loading) return <div className="public"><Loading /></div>;
  return (
    <div className="public">
      <div className="eyebrow">ZAMCOPS · Letter of clearance check</div>
      {data?.found && data.valid ? (
        <div className="cert" style={{ marginTop: 14 }}>
          <p className="muted" style={{ margin: 0 }}>Valid — this work is registered with ZAMCOPS</p>
          <h1 style={{ fontSize: 30, margin: "10px 0" }}>{data.title}</h1>
          <p className="num" style={{ margin: 0 }}>{data.clearance_number}</p>
          <p style={{ margin: "10px 0 0" }}>Registered by {data.registered_by}{data.member_number ? ` (${data.member_number})` : ""}</p>
          <p className="muted small">Registered {data.registered_on ? date(data.registered_on) : "—"}</p>
        </div>
      ) : data?.found ? (
        <div className="callout red" style={{ marginTop: 14 }}><b>Not currently valid.</b> The registration of “{data.title}” is not active. Contact ZAMCOPS.</div>
      ) : (
        <div className="callout red" style={{ marginTop: 14 }}><b>No registration found</b> for “{reference}”.</div>
      )}
    </div>
  );
}
