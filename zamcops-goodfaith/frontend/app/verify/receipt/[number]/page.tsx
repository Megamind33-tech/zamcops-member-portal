"use client";
import { useParams } from "next/navigation";
import { PublicFrame } from "@/components/PublicFrame";
import { Loading, LoadError } from "@/components/ui";
import { dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type V = { found: boolean; number: string; issued_at: string; amount: string; currency: string; purpose: string };

export default function VerifyReceipt() {
  const { number } = useParams<{ number: string }>();
  const { data, error, notFound, loading, reload } = useApi<V>(`/verify/receipt/${encodeURIComponent(number)}/`);
  if (loading) return <PublicFrame><section className="panel"><Loading /></section></PublicFrame>;
  if (error && !notFound) return <PublicFrame><section className="panel"><h1 className="panel-title">We could not check this</h1><LoadError message={error} retry={reload} /></section></PublicFrame>;
  return (
    <PublicFrame>
      <section className="panel">
        <div className="top">
          <div className="row"><b>ZAMCOPS · Receipt check</b></div>
          {data?.found ? (
            <>
              <h1 className="fig mn num">{kwacha(data.amount, data.currency)}</h1>
              <div className="s">Genuine ZAMCOPS receipt <span className="num">{data.number}</span> · {data.purpose} · Issued {dateTime(data.issued_at)}</div>
            </>
          ) : (
            <>
              <h1 className="fig">No receipt found</h1>
              <div className="s">Nothing matches “{number}”. Check the number on the receipt.</div>
            </>
          )}
        </div>
      </section>
    </PublicFrame>
  );
}
