"use client";
import Link from "next/link";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Empty, Loading, LoadError, PageHead } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { Tariffs, Work } from "@/lib/types";

function Body() {
  const { data, error, loading, reload } = useApi<Work[]>("/works/?status=APPROVED");
  const t = useApi<Tariffs>("/tariffs/").data;
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  return (
    <>
      <PageHead title="ISWC Services" lead="The International Standard Musical Work Code identifies a work worldwide. ZAMCOPS requests and records codes — it never makes one up." />
      {t && !t.iswc_billing_enabled && <Alert kind="green">ISWC requests are currently free of charge.</Alert>}
      {data.length === 0 ? <Empty title="No approved works yet">ISWC requests open once ZAMCOPS has approved a work.</Empty> : (
        <table className="table card" style={{ padding: 8, marginTop: 14 }}>
          <thead><tr><th>Work</th><th>Reference</th><th>ISWC</th><th>State</th></tr></thead>
          <tbody>{data.map((w) => (
            <tr key={w.id}>
              <td data-label="Work"><Link className="rowlink" href={`/works/${w.id}`}>{w.title}</Link></td>
              <td data-label="Reference" className="num">{w.reference}</td>
              <td data-label="ISWC" className="num">{w.iswc?.iswc || "—"}</td>
              <td data-label="State">{w.iswc ? <Badge status={w.iswc.state} label={w.iswc.state_label} /> : <Link href={`/works/${w.id}`} className="btn small ghost">Add or request</Link>}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </>
  );
}
export default function IswcPage() { return <NeedsActive><Body /></NeedsActive>; }
