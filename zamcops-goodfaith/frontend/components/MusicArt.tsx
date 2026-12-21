import type { ReactNode } from "react";

const INK = "#1d0f03";
const GREEN = "#0a5c3d";
const GOLD = "#ffc94d";
const WAVE = "M27 116c30-70 70-70 92-12s62 58 92-12 62-70 92-12";
const PICK = "M0-62c34 0 62 14 62 36 0 34-38 88-62 88s-62-54-62-88c0-22 28-36 62-36z";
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
  wave: { w: 346, h: 196, art: (
    <g className="mv mv-wave">
      <path d={WAVE} transform="translate(12 16)" fill="none" stroke={INK} strokeWidth="54" />
      <path d={WAVE} fill="none" stroke={INK} strokeWidth="54" />
      <path d={WAVE} fill="none" stroke="#fff" strokeWidth="38" />
    </g>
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
  pick: { w: 146, h: 146, art: (
    <g className="mv mv-strum">
      <g transform="translate(68 68) rotate(18)">
        <path d={PICK} transform="translate(12 10)" fill={INK} />
        <path d={PICK} fill={GOLD} stroke={INK} strokeWidth="8" strokeLinejoin="round" />
      </g>
    </g>
  ) },
} satisfies Record<string, { w: number; h: number; art: ReactNode }>;

export type Shape = keyof typeof SHAPES;

/** One drawing on its own. Decoration only, so it is hidden from screen readers. */
export function MusicArt({ shape, className = "" }: { shape: Shape; className?: string }) {
  const { w, h, art } = SHAPES[shape];
  return <svg className={`art ${className}`} viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-hidden focusable="false">{art}</svg>;
}
