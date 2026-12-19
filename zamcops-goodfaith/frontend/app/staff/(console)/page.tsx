"use client";
import Link from "next/link";
import { Badge, Loading, LoadError, PageHead } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { useStaff } from "@/lib/staff";

const CARDS: [string, string, string][] = [
  ["applications_waiting", "Applications waiting", "/staff/applications"], ["works_waiting", "Works waiting for review", "/staff/works"],
  ["works_disputed", "Works with a dispute", "/staff/works"], ["iswc_requests", "ISWC requests", "/staff/iswc"], ["catalogues_waiting", "Catalogues to review", "/staff/catalogues"],
  ["imports_ready_to_activate", "Paid — ready to activate", "/staff/imports"], ["payments_pending", "Payments pending", "/staff/payments?status=PENDING"], ["payments_failed", "Payments failed", "/staff/payments?status=FAILED"],
];

export default function Overview() {
  const { me } = useStaff();
  const { data, error, loading, reload } = useApi<Record<string, number>>("/staff/overview/");
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const cards = CARDS.filter(([k]) => k in data);
  return (
    <>
      <PageHead eyebrow="Staff console" title={`Hello, ${me?.name.split(" ")[0] ?? ""}`} lead="What needs attention, for your role." actions={me?.roles.map((r) => <Badge key={r.code} status="VERIFIED" label={r.label} />)} />
      <div className="grid g3">
        {cards.map(([k, l, href]) => <Link key={k} href={href} className="card stat" style={{ textDecoration: "none" }}><div className="v num" style={{ color: data[k] ? "var(--copper)" : undefined }}>{data[k]}</div><div className="l">{l}</div></Link>)}
      </div>
      {cards.every(([k]) => !data[k]) && <p className="muted" style={{ marginTop: 18 }}>Nothing is waiting. New applications and works will show up here.</p>}
    </>
  );
}
