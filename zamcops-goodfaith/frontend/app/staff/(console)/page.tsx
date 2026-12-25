"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { IconBooks, IconCard, IconCheck, IconClock, IconCoin, IconHash, IconNote, IconScale, IconSwap, IconUser } from "@/components/icons";
import { changeText, Spark, type Trend } from "@/components/MoneyGrowth";
import { Loading, LoadError } from "@/components/ui";
import { dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useStaff } from "@/lib/staff";

type Key = "applications_waiting" | "works_waiting" | "works_disputed" | "disputes_open" | "disputes_overdue" | "transfers_waiting" | "iswc_requests" | "catalogues_waiting" | "imports_ready_to_activate" | "payments_pending" | "payouts_waiting" | "payments_failed" | "changes_asked" | "shares_late";
type Counts = Partial<Record<Key, number>>;
type Pulse = { money?: Trend; members?: Trend; works?: Trend; oldest: Partial<Record<Key, string>>; activity?: { id: number; at: string; actor: string; summary: string }[] };
/** What an officer has to do, most pressing first. "part": already counted by another card. "watch": usually sorts itself out. */
const TODO: { key: Key; label: string; href: string; icon: () => ReactNode; act: string; kind?: "late" | "part" | "watch" }[] = [
  { key: "disputes_overdue", label: "Disputes past their deadline", href: "/staff/disputes", icon: IconClock, act: "Decide disputes", kind: "late" },
  { key: "applications_waiting", label: "Applicants", href: "/staff/applications", icon: IconCard, act: "Review applicants" },
  { key: "works_waiting", label: "Works to review", href: "/staff/works", icon: IconNote, act: "Review works" },
  { key: "changes_asked", label: "Changes members asked for", href: "/staff/wipo-corrections?status=ASKED", icon: IconNote, act: "Open the requests" },
  { key: "shares_late", label: "New shares WIPO Connect is not paying on yet", href: "/staff/wipo-corrections?status=LATE", icon: IconNote, act: "Check them" },
  { key: "payouts_waiting", label: "Members asking to be paid", href: "/staff/pay-members", icon: IconSwap, act: "Open pay members" },
  { key: "disputes_open", label: "Open disputes", href: "/staff/disputes", icon: IconScale, act: "Open disputes" },
  { key: "transfers_waiting", label: "Transfers to approve", href: "/staff/transfers", icon: IconSwap, act: "Review transfers" },
  { key: "catalogues_waiting", label: "Catalogues to review", href: "/staff/catalogues", icon: IconBooks, act: "Review catalogues" },
  { key: "imports_ready_to_activate", label: "Paid members to activate", href: "/staff/claimed-accounts", icon: IconUser, act: "Activate members" },
  { key: "iswc_requests", label: "ISWC requests", href: "/staff/iswc", icon: IconHash, act: "Open ISWC requests" },
  { key: "works_disputed", label: "Works with a dispute", href: "/staff/works", icon: IconScale, act: "Open works", kind: "part" },
  { key: "payments_failed", label: "Payments that failed", href: "/staff/payments?status=FAILED", icon: IconCoin, act: "See failed payments", kind: "watch" },
  { key: "payments_pending", label: "Payments not finished", href: "/staff/payments?status=PENDING", icon: IconCoin, act: "See unfinished payments", kind: "watch" },
];
const DAY = 86400000;

const waited = (at: string, now: number) => { const d = Math.floor((now - new Date(at).getTime()) / DAY); return d < 1 ? "Oldest came today" : `Oldest has waited ${d} day${d === 1 ? "" : "s"}`; };

function Growth({ label, href, figure, trend }: { label: string; href: string; figure: string; trend: Trend }) {
  return <Link href={href} className="tile trend"><span className="k">{label}</span><Spark months={trend.months} /><b className="fig num">{figure}</b><span className="s">This month so far. {changeText(trend)}.</span></Link>;
}

function Command({ data, pulse, name, now }: { data: Counts; pulse: Pulse | null; name: string; now: number }) {
  const cards = TODO.filter((t) => t.key in data);
  const live = cards.filter((t) => data[t.key]! > 0), clear = cards.filter((t) => !data[t.key]);
  const total = live.filter((t) => !t.kind).reduce((n, t) => n + data[t.key]!, 0);
  const top = live[0];
  const hour = new Date(now).getHours();
  return (
    <div className="page">
      <h1>{hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening"}, {name}</h1>
      <div className="command">
        <section className="balance" aria-label="Waiting for you">
          <span className="k">{total > 0 ? "Waiting for you" : "All clear"}</span>
          <b className="fig num">{total}</b>
          <span className="s">{total > 0 ? `Start with: ${top.label.toLowerCase().replace("iswc", "ISWC")} (${data[top.key]}).` : "Nothing is waiting for your decision."}</span>
          {top && <Link className="btn" href={top.href}>{top.act}</Link>}
        </section>
        {pulse?.money && <Growth label="Money in" href="/staff/payments" figure={kwacha(pulse.money.now)} trend={pulse.money} />}
      </div>
      {(pulse?.members || pulse?.works) && (
        <section aria-label="Growth" className="command">
          {pulse.members && <Growth label="New members" href="/staff/members" figure={pulse.members.now} trend={pulse.members} />}
          {pulse.works && <Growth label="Works sent in" href="/staff/works" figure={pulse.works.now} trend={pulse.works} />}
        </section>
      )}
      {live.length > 0 && (
        <section className="stack" aria-label="To do">
          <h2>What needs doing</h2>
          <div className="tiles todo">
            {live.map((t) => {
              const old = pulse?.oldest[t.key];
              return (
                <Link key={t.key} href={t.href} className="tile">
                  <span className="k">{t.label}</span><span className={t.kind === "late" ? "thumb coin late" : t.kind ? "thumb coin zero" : "thumb coin"} aria-hidden><t.icon /></span>
                  <b className="fig num">{data[t.key]}</b>
                  <span className={t.kind === "late" ? "s bad" : "s"}>{t.kind === "late" ? "Decide these first" : old ? waited(old, now) : t.act}</span>
                </Link>
              );
            })}
          </div>
        </section>
      )}
      {clear.length > 0 && (
        <section className="stack tight" aria-label="Nothing waiting">
          <h2>Nothing waiting</h2>
          <div className="clear">{clear.map((t) => <Link key={t.key} href={t.href} className="btn small ghost"><IconCheck />{t.label}</Link>)}</div>
        </section>
      )}
      {pulse?.activity && pulse.activity.length > 0 && (
        <section className="panel" aria-label="Latest activity">
          <div className="panel-head"><h2>Latest activity</h2><Link href="/staff/audit" className="text-link">See the audit log</Link></div>
          <ul className="feed">{pulse.activity.map((a) => <li key={a.id}><span className="dot" aria-hidden /><div className="wrap-anywhere"><b>{a.summary}</b><div className="small muted">{a.actor}</div></div><span className="small muted">{dateTime(a.at)}</span></li>)}</ul>
        </section>
      )}
    </div>
  );
}

export default function Overview() {
  const { me } = useStaff();
  const { data, error, loading, reload } = useApi<Counts>("/staff/overview/");
  const { data: pulse } = useApi<Pulse>("/staff/overview/pulse/");
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  return <Command data={data} pulse={pulse} name={me?.name.split(" ")[0] ?? ""} now={new Date().getTime()} />;
}
