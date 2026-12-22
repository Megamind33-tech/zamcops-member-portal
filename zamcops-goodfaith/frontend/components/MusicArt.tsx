import type { ReactNode } from "react";

const INK = "#1d0f03";
const GREEN = "#0a5c3d";
const GOLD = "#ffc94d";
const BARS = [70, 120, 92, 140];

/** Flat music drawings with a hard dark shadow, each in its own box. The moving part of each carries an `mv` class (see globals.css). */
export const SHAPES = {
  record: { w: 236, h: 236, art: (
    <>
      <circle cx="128" cy="126" r="108" fill={GREEN} />
      <g className="mv mv-spin">
        <circle cx="108" cy="108" r="108" fill={INK} />
        {[92, 78, 64, 50].map((r, i) => <circle key={r} cx="108" cy="108" r={r} pathLength="100" strokeDasharray="38 12" strokeDashoffset={i * 5} fill="none" stroke="#fff" strokeOpacity=".34" strokeWidth="2.5" />)}
        <circle cx="108" cy="108" r="36" fill={GOLD} />
        <path d="M108 80a28 28 0 0 1 28 28" fill="none" stroke={INK} strokeWidth="5" />
        <circle cx="108" cy="108" r="8" fill={INK} />
      </g>
    </>
  ) },
  notes: { w: 158, h: 182, art: (
    <g className="mv mv-sway">
      {[["translate(17 32)", INK], ["translate(6 21)", "#fff"]].map(([t, fill]) => (
        <g key={fill} transform={t} fill={fill} stroke={INK} strokeWidth="7" strokeLinejoin="round">
          <path d="M34 0 128-18V20L52 34V118H34z M110 22h18v78h-18z" />
          <ellipse cx="26" cy="120" rx="28" ry="20" transform="rotate(-18 26 120)" />
          <ellipse cx="102" cy="102" rx="28" ry="20" transform="rotate(-18 102 102)" />
        </g>
      ))}
    </g>
  ) },
  bars: { w: 142, h: 156, art: (
    <>
      {BARS.map((h, i) => (
        <g key={h} className={`mv mv-bar b${i}`}>
          <path d={`M${11 + i * 34} ${152 - h}h24v${h}h-24z`} fill={INK} />
          <path d={`M${3 + i * 34} ${144 - h}h24v${h}h-24z`} fill={GREEN} stroke={INK} strokeWidth="6" />
        </g>
      ))}
    </>
  ) },
  drum: { w: 160, h: 186, art: (
    <g className="mv mv-beat" strokeLinejoin="round">
      <path d="M16 27 44 113 34 167H126L116 113 144 27z" transform="translate(12 10)" fill={INK} />
      <path d="M4 27 36 113 26 167H118L108 113 140 27z" fill={GREEN} stroke={INK} strokeWidth="7" />
      <path d="M14 45 36 89 54 47 72 91 90 47 108 89 130 45" fill="none" stroke={GOLD} strokeWidth="7" />
      <ellipse cx="72" cy="25" rx="68" ry="20" fill="#fff" stroke={INK} strokeWidth="7" />
    </g>
  ) },
  cd: { w: 216, h: 196, art: (
    <>
      <path d="M14 16h168v176H14z" fill={INK} />
      <path d="M4 4h168v176H4z" fill={GREEN} stroke={INK} strokeWidth="7" strokeLinejoin="round" />
      <path d="M24 4v176" stroke={INK} strokeWidth="6" />
      <g className="mv mv-spin">
        <circle cx="128" cy="92" r="76" fill="#dfe6ea" stroke={INK} strokeWidth="7" />
        <path d="M128 92 176 38A72 72 0 0 1 200 92z" fill="#ff9d57" /><path d="M128 92 200 92A72 72 0 0 1 184 137z" fill={GOLD} />
        <path d="M128 92 80 146A72 72 0 0 1 56 92z" fill="#8fd3b6" /><path d="M128 92 56 92A72 72 0 0 1 72 47z" fill="#fff" />
        <circle cx="128" cy="92" r="26" fill="#fff" stroke={INK} strokeWidth="6" /><circle cx="128" cy="92" r="9" fill={INK} />
      </g>
    </>
  ) },
  phone: { w: 136, h: 216, art: (
    <g className="mv mv-tilt">
      <rect x="14" y="14" width="118" height="198" rx="20" fill={INK} />
      <rect x="4" y="4" width="118" height="198" rx="20" fill="#fff" stroke={INK} strokeWidth="8" />
      <rect x="20" y="24" width="86" height="78" rx="6" fill="#ff6a00" stroke={INK} strokeWidth="5" />
      <g fill={INK}>{[30, 48, 62, 40, 24].map((h, i) => <rect key={h} className={`mv mv-level b${i % 4}`} x={31 + i * 14} y={63 - h / 2} width="8" height={h} rx="4" />)}</g>
      <path d="M20 120h86" stroke="#c9beb4" strokeWidth="7" strokeLinecap="round" /><path d="M20 120h48" stroke={GREEN} strokeWidth="7" strokeLinecap="round" /><circle cx="68" cy="120" r="8" fill={GREEN} />
      <circle cx="63" cy="162" r="24" fill={GOLD} stroke={INK} strokeWidth="6" /><path d="M56 150v24l19-12z" fill={INK} />
    </g>
  ) },
  headphones: { w: 196, h: 186, art: (
    <g className="mv mv-beat">
      {[["translate(12 10)", INK, INK], ["", GOLD, "#fff"]].map(([t, cup, band]) => (
        <g key={cup} transform={t || undefined} strokeLinejoin="round">
          <path d="M22 108V92a70 70 0 0 1 140 0v16" fill="none" stroke={INK} strokeWidth="28" /><path d="M22 108V92a70 70 0 0 1 140 0v16" fill="none" stroke={band} strokeWidth="14" />
          <rect x="6" y="98" width="42" height="72" rx="16" fill={cup} stroke={INK} strokeWidth="7" /><rect x="136" y="98" width="42" height="72" rx="16" fill={cup} stroke={INK} strokeWidth="7" />
        </g>
      ))}
    </g>
  ) },
} satisfies Record<string, { w: number; h: number; art: ReactNode }>;

export type Shape = keyof typeof SHAPES;

/** One drawing on its own. Decoration only, so it is hidden from screen readers. */
export function MusicArt({ shape, className = "" }: { shape: Shape; className?: string }) {
  const { w, h, art } = SHAPES[shape];
  return <svg className={`art ${className}`} viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-hidden focusable="false">{art}</svg>;
}
