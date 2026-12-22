"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { IconBooks, IconCard, IconCoin, IconHash, IconNote, IconScale, IconUpload } from "@/components/icons";
import { Loading, LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { useStaff } from "@/lib/staff";

const CARDS: [string, string, string, () => ReactNode][] = [
  ["applications_waiting", "Applications waiting", "/staff/applications", IconCard],
  ["works_waiting", "Works waiting for review", "/staff/works", IconNote],
  ["works_disputed", "Works with a dispute", "/staff/works", IconScale],
  ["iswc_requests", "ISWC requests", "/staff/iswc", IconHash],
  ["catalogues_waiting", "Catalogues to review", "/staff/catalogues", IconBooks],
  ["imports_ready_to_activate", "Paid imports ready to activate", "/staff/imports", IconUpload],
  ["payments_pending", "Payments pending", "/staff/payments?status=PENDING", IconCoin],
  ["payouts_waiting", "Members asking to be paid", "/staff/pay-members", IconCoin],
  ["payments_failed", "Payments failed", "/staff/payments?status=FAILED", IconCoin],
];

export default function Overview() {
  const { me } = useStaff();
  const { data, error, loading, reload } = useApi<Record<string, number>>("/staff/overview/");
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const cards = CARDS.filter(([k]) => k in data).sort((a, b) => Number(data[b[0]] > 0) - Number(data[a[0]] > 0)); // what needs work first
  const total = cards.reduce((n, [k]) => n + (data[k] || 0), 0);
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Hello, {me?.name.split(" ")[0] ?? ""}</h1></div>
          <div className="fig num">{total}</div>
          <div className="s">{total === 0 ? "All clear." : `item${total === 1 ? "" : "s"} need${total === 1 ? "s" : ""} attention.`}</div>
        </div>
      </section>
      <section className="panel" aria-label="To do">
        {cards.map(([k, l, href, Icon]) => (
          <Link key={k} href={href} className="entry">
            <span className={data[k] ? "thumb coin" : "thumb coin zero"} aria-hidden><Icon /></span>
            <b>{l}</b>
            {data[k] > 0 ? <span className="count num">{data[k]}</span> : <span className="muted small">None</span>}
          </Link>
        ))}
      </section>
    </div>
  );
}
