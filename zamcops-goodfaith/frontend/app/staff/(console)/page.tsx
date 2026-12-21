"use client";
import Link from "next/link";
import { Badge, Loading, LoadError } from "@/components/ui";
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
  const total = cards.reduce((n, [k]) => n + (data[k] || 0), 0);
  return (
    <div className="phones">
      <section className="phone">
        <div className="st-card">
          <div className="row"><h1>Hello, {me?.name.split(" ")[0] ?? ""}</h1></div>
          <div className="fig num">{total}</div>
          <div className="s">{total === 0 ? "All clear." : `item${total === 1 ? "" : "s"} need${total === 1 ? "s" : ""} attention${me?.roles.length ? ` · ${me.roles.map((r) => r.label).join(", ")}` : ""}.`}</div>
        </div>
        <nav className="quick" aria-label="Quick actions">
          <Link href="/staff/applications"><i aria-hidden>☺</i><span>Members</span></Link>
          <Link href="/staff/works"><i aria-hidden>♪</i><span>Songs</span></Link>
          <Link href="/staff/payments"><i aria-hidden>K</i><span>Payments</span></Link>
          <Link href="/staff/royalties"><i aria-hidden>↗</i><span>Royalties</span></Link>
        </nav>
      </section>
      <section className="phone">
        <div className="pf-head"><h2>To do</h2></div>
        {cards.map(([k, l, href]) => (
          <Link key={k} href={href} className="pf-item">
            <span className="pf-thumb coin num" aria-hidden>{data[k]}</span>
            <span><b>{l}</b><small>{data[k] ? "Open" : "Clear"}</small></span>
            {data[k] > 0 ? <Badge status="PENDING" label="To do" /> : <Badge status="VERIFIED" label="Clear" />}
          </Link>
        ))}
      </section>
    </div>
  );
}
