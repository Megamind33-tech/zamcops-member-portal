"use client";
/* eslint-disable @next/next/no-img-element */
import { PHOTO_PATH, useArtwork } from "@/components/Cover";

const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("") || "♪";

/** The member's own portrait (private, fetched with their token). Without a photo: their initials, never a stock picture. */
export function Portrait({ name, has, size, bleed }: { name: string; has: boolean; size?: number; bleed?: boolean }) {
  const src = useArtwork(has ? PHOTO_PATH : null);
  return (
    <div className={bleed ? "portrait bleed" : "portrait"} style={size ? { width: size } : undefined} role="img" aria-label={has ? `Photo of ${name}` : `${name}, no photo yet`}>
      {src ? <img src={src} alt="" /> : <span aria-hidden>{initials(name)}</span>}
    </div>
  );
}
