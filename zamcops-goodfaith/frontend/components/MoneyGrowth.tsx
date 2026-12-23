"use client";
import { useEffect, useRef, useState } from "react";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { Tabs } from "./StaffUi";
import { Empty, LoadError, Loading } from "./ui";
import { short } from "./Royalties";

type Month = { month: string; amount: string; count: number };
export type Trend = { months: Month[]; now: string; before: string; change: number | null; last_month: string; all_time: string };
type Summary = Trend & { period: string; parts: { label: string; count: number; amount: string }[]; refunded: { count: number; amount: string } };

const name = (m: string, long = false) => new Date(`${m}-15T12:00:00`).toLocaleDateString("en-GB", long ? { month: "long", year: "numeric" } : { month: "short" });
const payments = (n: number) => `${n} payment${n === 1 ? "" : "s"}`;

export const changeText = (d: Trend) => d.change === null ? (Number(d.now) > 0 ? "None by this day last month" : "None yet this month") : d.change === 0 ? "Same as this day last month" : `${d.change > 0 ? "Up" : "Down"} ${Math.abs(d.change)}% on the same days last month`;

/** The last six months at a glance, for a card. The figures themselves are on the page it opens. */
export function Spark({ months }: { months: Month[] }) {
  const v = months.map((m) => Math.max(Number(m.amount), 0)), high = Math.max(...v, 1);
  return <span className="spark" aria-hidden>{v.map((n, i) => <i key={months[i].month} style={{ height: `${Math.max((n / high) * 100, 4)}%` }} />)}</span>;
}

/** One bar a month. Press, hover or tab to a bar to read that month above the chart. */
function Months({ rows, what, verb }: { rows: Month[]; what: string; verb: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(320);
  const [at, setAt] = useState(rows.length - 1);
  useEffect(() => {
    const el = box.current; if (!el) return;
    const watch = new ResizeObserver(([e]) => setW(Math.max(200, e.contentRect.width)));
    watch.observe(el); return () => watch.disconnect();
  }, []);
  const H = 220, T = 24, B = 28;
  const vals = rows.map((r) => Number(r.amount));
  const high = Math.max(...vals, 0), low = Math.min(...vals, 0);
  const scale = (H - T - B) / (high - low || 1), zero = T + high * scale;
  const slot = W / rows.length, bar = Math.min(40, slot * 0.6);
  const picked = rows[at] ?? rows[rows.length - 1];
  return (
    <div ref={box}>
      <p aria-live="polite"><b className="num">{kwacha(picked.amount)}</b> <span className="muted">{verb} during {name(picked.month, true)}, {payments(picked.count)}{at === rows.length - 1 ? ", so far" : ""}</span></p>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="group" aria-label={`Money ${what} by month`}>
        {rows.map((r, i) => {
          const v = vals[i], x = slot * (i + 0.5), h = Math.max(Math.abs(v) * scale, 2);
          return (
            <g key={r.month} className={i === at ? "pick on" : "pick"} role="button" tabIndex={0} aria-pressed={i === at} aria-label={`${name(r.month, true)}: ${kwacha(r.amount)}, ${payments(r.count)}`}
              onClick={() => setAt(i)} onFocus={() => setAt(i)} onPointerEnter={(e) => { if (e.pointerType === "mouse") setAt(i); }}>
              <rect className="hit" x={slot * i} y={0} width={slot} height={H} />
              {v !== 0 && <rect x={x - bar / 2} width={bar} y={v > 0 ? zero - h : zero} height={h} rx={3} className={v < 0 ? "neg" : undefined} />}
              {v > 0 && (slot >= 52 || (slot >= 34 && i === at)) && <text x={Math.min(Math.max(x, 20), W - 20)} y={zero - h - 8} className="v">{short(v)}</text>}
              <text x={x} y={H - 6}>{slot < 34 ? name(r.month).slice(0, 1) : name(r.month)}</text>
            </g>
          );
        })}
        <line x1={0} x2={W} y1={zero} y2={zero} />
      </svg>
    </div>
  );
}

export function MoneyGrowth({ side }: { side: string }) {
  const [span, setSpan] = useState("6");
  const { data: d, error, loading, reload } = useApi<Summary>(`/staff/payments/summary/?side=${side}&months=${span}`);
  const what = side === "in" ? "in" : "out"; const verb = side === "in" ? "came in" : "went out";
  if (loading && !d) return <section className="panel"><Loading /></section>;
  if (error || !d) return <section className="panel"><LoadError message={error} retry={reload} /></section>;
  const most = Math.max(...d.parts.map((p) => Number(p.amount)), 1);
  return (
    <>
      <section className="panel">
        <div className="panel-head"><h2>{side === "in" ? "How money in is growing" : "How money out is changing"}</h2></div>
        <div className="stats">
          <div><span>This month so far</span><b className="num">{kwacha(d.now)}</b><small>{changeText(d)}</small></div>
          <div><span>Last month</span><b className="num">{kwacha(d.last_month)}</b><small>The whole month</small></div>
          <div><span>Total {what}</span><b className="num">{kwacha(d.all_time)}</b><small>Since the portal opened</small></div>
        </div>
        <Tabs value={span} onChange={setSpan} items={[["6", "6 months"], ["12", "12 months"]]} />
        {Number(d.period) === 0 && d.parts.length === 0 ? <Empty title={`No money ${what} yet`}>{side === "in" ? "Each month appears here once members pay." : "Each month appears here once money is paid out."}</Empty> : (
          <>
            <Months key={d.months[0].month} rows={d.months} what={what} verb={verb} />
            <details>
              <summary>See every month as a list</summary>
              <table className="table">
                <thead><tr><th>Month</th><th>Payments</th><th>Money {what}</th></tr></thead>
                <tbody>{[...d.months].reverse().map((m) => <tr key={m.month}><td>{name(m.month, true)}</td><td className="num">{m.count}</td><td className="num">{kwacha(m.amount)}</td></tr>)}</tbody>
                <tfoot><tr><td colSpan={2}>Total</td><td className="num">{kwacha(d.period)}</td></tr></tfoot>
              </table>
            </details>
          </>
        )}
      </section>
      {d.parts.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h2>{side === "in" ? "What members paid for" : "Where the money went"}</h2><span className="muted">Last {span} months</span></div>
          {d.parts.map((p) => (
            <div key={p.label} className="lined">
              <div className="row spread"><div><b>{p.label}</b><div className="small muted">{payments(p.count)}</div></div><b className="num">{kwacha(p.amount)}</b></div>
              <div className="bar full" aria-hidden><i style={{ width: `${(Number(p.amount) / most) * 100}%` }} /></div>
            </div>
          ))}
          {d.refunded.count > 0 && <div className="row spread lined"><div><b>Refunded to members</b><div className="small muted">{d.refunded.count} refund{d.refunded.count === 1 ? "" : "s"}, taken off the totals above</div></div><b className="num">{kwacha(-Number(d.refunded.amount))}</b></div>}
        </section>
      )}
    </>
  );
}
