"use client";
import { useParams } from "next/navigation";
import { Loading } from "@/components/ui";
import { dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type V = { found: boolean; number: string; issued_at: string; amount: string; currency: string; purpose: string };

export default function VerifyReceipt() {
  const { number } = useParams<{ number: string }>();
  const { data, loading } = useApi<V>(`/verify/receipt/${encodeURIComponent(number)}/`);
  if (loading) return <div className="public"><Loading /></div>;
  return (
    <div className="public">
      <div className="eyebrow">ZAMCOPS · Receipt check</div>
      {data?.found ? (
        <div className="cert" style={{ marginTop: 14 }}>
          <p className="muted" style={{ margin: 0 }}>Genuine ZAMCOPS receipt</p>
          <h1 className="num" style={{ fontSize: 30, margin: "10px 0" }}>{data.number}</h1>
          <p style={{ margin: 0 }}>{data.purpose}</p>
          <p className="serif num" style={{ fontSize: 36, margin: "10px 0 4px" }}>{kwacha(data.amount, data.currency)}</p>
          <p className="muted small">Issued {dateTime(data.issued_at)}</p>
        </div>
      ) : (
        <div className="callout red" style={{ marginTop: 14 }}><b>No receipt found</b> with number “{number}”.</div>
      )}
    </div>
  );
}
