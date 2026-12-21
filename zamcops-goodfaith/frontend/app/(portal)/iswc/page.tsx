"use client";
import Link from "next/link";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { Tariffs, Work } from "@/lib/types";

function Body() {
  const { data, error, loading, reload } = useApi<Work[]>("/works/?status=APPROVED");
  const t = useApi<Tariffs>("/tariffs/").data;
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const withCode = data.filter((w) => w.iswc?.iswc).length;
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>ISWC Services</b></div>
          <div className="fig num">{withCode}<span style={{ fontSize: "0.5em", opacity: 0.8 }}> of {data.length}</span></div>
          <div className="s">approved works with an ISWC. The code identifies a work worldwide. ZAMCOPS requests and records codes; it never makes one up.</div>
        </div>
        {t && !t.iswc_billing_enabled && <Alert kind="green">ISWC requests are currently free of charge.</Alert>}
      </section>
      <section className="phone">
        <div className="pf-head"><h2>Approved works</h2></div>
        {data.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No approved works yet</h2><p className="st-empty">ISWC requests open once ZAMCOPS has approved a work.</p></div>
        ) : data.map((w) => (
          <Link key={w.id} href={`/works/${w.id}`} className="pf-item">
            <span className="pf-thumb coin" aria-hidden>{w.title.charAt(0).toUpperCase()}</span>
            <span><b>{w.title}</b><small className="num">{w.iswc?.iswc || w.reference}</small></span>
            {w.iswc ? <Badge status={w.iswc.state} label={w.iswc.state_label} /> : <span className="pf-buy">Add or request</span>}
          </Link>
        ))}
      </section>
    </div>
  );
}
export default function IswcPage() { return <NeedsActive><Body /></NeedsActive>; }
