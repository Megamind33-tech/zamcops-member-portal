"use client";
import { useEffect, useRef, useState } from "react";
import { kwacha } from "@/lib/format";
import type { Royalties } from "@/lib/types";

export const short = (n: number) => `${n < 0 ? "-" : ""}K${Math.abs(n) >= 1000 ? `${Math.round(Math.abs(n) / 100) / 10}k` : Math.round(Math.abs(n))}`;

/** What each quarter earned, one bar a quarter with its amount on it. Drawn at the real width of its card, so the figures are readable on a phone. */
export function RoyaltyChart({ quarters }: { quarters: Royalties["quarters"] }) {
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(320);
  useEffect(() => {
    const el = box.current; if (!el) return;
    const watch = new ResizeObserver(([e]) => setW(Math.max(200, e.contentRect.width)));
    watch.observe(el); return () => watch.disconnect();
  }, []);
  const H = 220, T = 24, B = 28;
  const vals = quarters.map((q) => Number(q.amount));
  const high = Math.max(...vals, 0), low = Math.min(...vals, 0);
  const foot = low < 0 ? 18 : 0; // room for the figure under a bar that goes below zero
  const scale = (H - T - B - foot) / (high - low || 1);
  const zero = T + high * scale || H - B;
  const slot = W / quarters.length, bar = Math.min(56, slot * 0.6);
  return (
    <div ref={box}>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Royalties by quarter: ${quarters.map((q) => `${q.label} ${kwacha(q.amount)}`).join(", ")}`}>
        {vals.map((v, i) => {
          const x = slot * (i + 0.5), h = Math.abs(v) * scale;
          return (
            <g key={quarters[i].label}>
              {v !== 0 && <rect x={x - bar / 2} width={bar} y={v > 0 ? zero - h : zero} height={Math.max(h, 2)} rx={3} className={v < 0 ? "neg" : undefined} />}
              <text x={x} y={v < 0 ? zero + h + 16 : zero - h - 8} className="v">{short(v)}</text>
              <text x={x} y={H - 6}>{quarters[i].label.replace(" 20", " ’")}</text>
            </g>
          );
        })}
        <line x1={0} x2={W} y1={zero} y2={zero} />
      </svg>
    </div>
  );
}
