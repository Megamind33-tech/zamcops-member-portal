"use client";
import type { ReactNode } from "react";
import { kwacha } from "@/lib/format";
import type { Royalties } from "@/lib/types";

/** Four numbers a writer wants first: what is waiting for them, what they have been paid, this quarter, and what is on its way. */
export function RoyaltyCards({ r, action, skipMain }: { r: Royalties; action?: ReactNode; skipMain?: boolean }) {
  const waiting = Number(r.available) > 0;
  return (
    <div className={`money-grid ${skipMain ? "nomain" : ""}`}>
      {!skipMain && <div className={`card money main ${waiting ? "has" : ""}`}>
        <div className="k">Available to collect</div>
        <div className="v num">{kwacha(r.available)}</div>
        <div className="s">{waiting ? "Collected for you by ZAMCOPS and ready to be paid." : "Nothing waiting yet. When ZAMCOPS collects royalties for you, they appear here."}</div>
        {action}
      </div>}
      <div className="card money"><div className="k">Collected by you</div><div className="v num">{kwacha(r.collected)}</div><div className="s">Paid out to you so far</div></div>
      <div className="card money"><div className="k">{r.this_quarter.label}</div><div className="v num">{kwacha(r.this_quarter.amount)}</div><div className="s">Earned this quarter</div></div>
      {Number(r.requested) > 0 && <div className="card money"><div className="k">On its way</div><div className="v num">{kwacha(r.requested)}</div><div className="s">Requested, waiting for ZAMCOPS to pay</div></div>}
    </div>
  );
}

/** Earnings by quarter. A new member sees every quarter at K0 rather than an empty box. */
export function QuarterBars({ quarters }: { quarters: Royalties["quarters"] }) {
  const max = Math.max(...quarters.map((q) => Number(q.amount)), 0);
  return (
    <div className="qbars" role="img" aria-label={`Royalties by quarter: ${quarters.map((q) => `${q.label} ${kwacha(q.amount)}`).join(", ")}`}>
      {quarters.map((q, i) => {
        const h = max > 0 ? Math.max(4, Math.round((Number(q.amount) / max) * 100)) : 4;
        return (
          <div key={q.label} className={`qbar ${i === quarters.length - 1 ? "cur" : ""}`}>
            <span className="amt num">{Number(q.amount) > 0 ? kwacha(q.amount).replace(/\.00$/, "") : "K0"}</span>
            <i style={{ height: `${h}%` }} />
            <small>{q.label.replace(" ", "\u00a0")}</small>
          </div>
        );
      })}
    </div>
  );
}
