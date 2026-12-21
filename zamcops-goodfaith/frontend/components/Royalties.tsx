"use client";
import { useState, type ReactNode } from "react";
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

/** Earnings over time as a smooth line with range pills, like a streaming-stats screen. A member with nothing yet sees a flat line at K0, not an empty box. */
export function RoyaltyLine({ quarters }: { quarters: Royalties["quarters"] }) {
  const [range, setRange] = useState<2 | 4 | 6>(6);
  const q = quarters.slice(-range);
  const W = 380, H = 250, L = 20, R = 38, T = 14, B = 30;
  const vals = q.map((x) => Number(x.amount));
  const max = Math.max(...vals, 0);
  const top = max > 0 ? max * 1.15 : 100;
  const pts = q.map((x, i) => [L + (i * (W - L - R)) / Math.max(q.length - 1, 1), T + (1 - Number(x.amount) / top) * (H - T - B)] as const);
  const d = pts.map(([x, y], i) => {
    if (i === 0) return `M${x},${y}`;
    const [px, py] = pts[i - 1]; const cx = (px + x) / 2;
    return `C${cx},${py} ${cx},${y} ${x},${y}`;
  }).join(" ");
  const grid = [0, 0.25, 0.5, 0.75, 1];
  const fmt = (n: number) => (n >= 1000 ? `${Math.round(n / 100) / 10}k` : String(Math.round(n)));
  return (
    <div>
      <div className="pills" role="group" aria-label="Range">
        {([[2, "6M"], [4, "1Y"], [6, "All time"]] as const).map(([n, l]) => <button key={l} type="button" aria-pressed={range === n} onClick={() => setRange(n)}>{l}</button>)}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="linechart" role="img" aria-label={`Royalties by quarter: ${q.map((x) => `${x.label} ${kwacha(x.amount)}`).join(", ")}`}>
        <defs>
          <linearGradient id="rl-stroke" x1="0" x2="1"><stop offset="0" stopColor="#2fa66a" /><stop offset="1" stopColor="#9be8b8" /></linearGradient>
          <linearGradient id="rl-fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#2fa66a" stopOpacity=".28" /><stop offset="1" stopColor="#2fa66a" stopOpacity="0" /></linearGradient>
        </defs>
        {grid.map((g) => { const y = T + (1 - g) * (H - T - B); return <g key={g}><line x1={L} x2={W - R + 8} y1={y} y2={y} className="gl" /><text x={W - 2} y={y + 4} textAnchor="end" className="yl">{g === 0 ? "0" : fmt(top * g)}</text></g>; })}
        <path d={`${d} L${pts[pts.length - 1][0]},${H - B} L${pts[0][0]},${H - B} Z`} fill="url(#rl-fill)" />
        <path d={d} fill="none" stroke="url(#rl-stroke)" strokeWidth="3" strokeLinecap="round" />
        {pts.map(([x, y], i) => <circle key={i} cx={x} cy={y} r={i === pts.length - 1 ? 5 : 3} className={i === pts.length - 1 ? "dot cur" : "dot"} />)}
        {q.map((x, i) => <text key={x.label} x={pts[i][0]} y={H - 8} textAnchor="middle" className="xl">{x.label.replace(" 20", " ’")}</text>)}
      </svg>
    </div>
  );
}
