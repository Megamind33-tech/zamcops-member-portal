"use client";
import { useState } from "react";
import { Empty, LoadError, Loading } from "@/components/ui";
import { Pager, Tabs } from "@/components/StaffUi";
import { dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type Line = { id: string; amount: string; type: string; narration: string; at: string | null };
type Account = { connected: false } | { connected: true; available: string; ledger: string; page: number; pages: number; results: Line[] };

export default function LencoAccount() {
  const [type, setType] = useState(""); const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<Account>(`/staff/lenco/?page=${page}&type=${type}`);
  if (loading && !data) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  if (!data.connected) return <div className="page"><section className="panel"><h1>Lenco account</h1><Empty title="Not connected">The Lenco account is connected on the server.</Empty></section></div>;
  const held = Number(data.ledger) - Number(data.available);
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Lenco account</h1></div>
          <div className="fig num">{kwacha(data.available)}</div>
          <div className="s">available now{held > 0 ? `, and ${kwacha(held)} still settling` : ""}.</div>
        </div>
        <Tabs value={type} onChange={(v) => { setType(v); setPage(1); }} items={[["", "All"], ["credit", "Money in"], ["debit", "Money out"]]} />
      </section>
      <section className="panel">
        {data.results.length === 0 ? <Empty title="No transactions">Nothing matches.</Empty> : data.results.map((t) => (
          <div key={t.id} className="row spread lined">
            <div><b>{t.type === "credit" ? "Money in" : "Money out"}</b><div className="small muted wrap-anywhere">{t.narration ? `${t.narration} · ` : ""}{dateTime(t.at)}</div></div>
            <span className="num">{t.type === "credit" ? "+" : "-"}{kwacha(t.amount)}</span>
          </div>
        ))}
        <Pager page={data.page} pages={data.pages} onPage={setPage} />
      </section>
    </div>
  );
}
