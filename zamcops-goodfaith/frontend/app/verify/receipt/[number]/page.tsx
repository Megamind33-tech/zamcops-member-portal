"use client";
import { useParams } from "next/navigation";
import { PublicFrame } from "@/components/PublicFrame";
import { Loading } from "@/components/ui";
import { dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type V = { found: boolean; number: string; issued_at: string; amount: string; currency: string; purpose: string };

export default function VerifyReceipt() {
  const { number } = useParams<{ number: string }>();
  const { data, loading } = useApi<V>(`/verify/receipt/${encodeURIComponent(number)}/`);
  if (loading) return <PublicFrame><section className="phone"><Loading /></section></PublicFrame>;
  return (
    <PublicFrame home="/login">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>ZAMCOPS · Receipt check</b></div>
          {data?.found ? (
            <>
              <div className="fig mn num">{kwacha(data.amount, data.currency)}</div>
              <div className="s">Genuine ZAMCOPS receipt <span className="num">{data.number}</span> · {data.purpose} · Issued {dateTime(data.issued_at)}</div>
            </>
          ) : (
            <>
              <div className="fig">No receipt found</div>
              <div className="s">Nothing matches “{number}”. Check the number on the receipt.</div>
            </>
          )}
        </div>
      </section>
    </PublicFrame>
  );
}
