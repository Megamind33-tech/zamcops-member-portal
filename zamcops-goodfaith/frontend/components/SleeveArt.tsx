import type { ReactNode } from "react";

/** Six printed record sleeves. A song with no artwork gets one picked by its title, with that title printed on it. */
const ART: ReactNode[] = [
  // Sun over water
  <g key="0"><circle cx="50" cy="72" r="30" fill="#ff6a00" /><g fill="none" stroke="#0a4a32" strokeWidth="4"><path d="M0 76q12.5-7 25 0t25 0 25 0 25 0" /><path d="M0 86q12.5-7 25 0t25 0 25 0 25 0" /><path d="M0 96q12.5-7 25 0t25 0 25 0 25 0" /></g></g>,
  // Drum skin lacing
  <g key="1"><path d="M0 48h100v52H0z" fill="#1d0f03" /><path d="M0 92 12.5 56 25 92 37.5 56 50 92 62.5 56 75 92 87.5 56 100 92" fill="none" stroke="#ffc94d" strokeWidth="5" /><path d="M0 48h100" stroke="#fff" strokeWidth="6" /></g>,
  // Record sliding out of the corner
  <g key="2"><circle cx="82" cy="88" r="54" fill="#e0b43a" /><g fill="none" stroke="#13211b" strokeWidth="2.5"><circle cx="82" cy="88" r="46" /><circle cx="82" cy="88" r="38" /><circle cx="82" cy="88" r="30" /></g><circle cx="82" cy="88" r="17" fill="#b02318" /></g>,
  // Level bars
  <g key="3" fill="#ffd9b8"><path d="M8 78h10v22H8zM22 62h10v38H22zM36 50h10v50H36zM64 56h10v44H64zM78 70h10v30H78z" /><path d="M50 42h10v58H50z" fill="#e0b43a" /></g>,
  // Woven cloth
  <g key="4"><path d="M0 46h100v54H0z" fill="#0a4a32" /><g fill="#e0b43a"><path d="M12.5 50 25 73 12.5 96 0 73zM37.5 50 50 73 37.5 96 25 73zM62.5 50 75 73 62.5 96 50 73zM87.5 50 100 73 87.5 96 75 73z" /></g><g fill="#b02318"><path d="M12.5 62 18 73l-5.5 11L7 73zM37.5 62 43 73l-5.5 11L32 73zM62.5 62 68 73l-5.5 11L57 73zM87.5 62 93 73l-5.5 11L82 73z" /></g></g>,
  // Guitar body and strings
  <g key="5"><path d="M100 34C78 34 74 52 60 56S34 72 40 100h60z" fill="#ff9d57" /><circle cx="80" cy="76" r="13" fill="#0e2c3d" /><g stroke="#fff" strokeWidth="1.4"><path d="M0 72h100M0 76h100M0 80h100" /></g></g>,
];

export function sleeveIndex(title: string) {
  let h = 0;
  for (const ch of title) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h % ART.length;
}

/** What is printed on the sleeve. Goes inside a `.cover` box; the title shows only when the box is big enough to read it. */
export function SleeveArt({ title }: { title: string }) {
  return (
    <>
      <svg viewBox="0 0 100 100" aria-hidden className="cover-art">{ART[sleeveIndex(title)]}</svg>
      <span className="cover-title">{title.trim() || "Untitled"}</span>
    </>
  );
}
