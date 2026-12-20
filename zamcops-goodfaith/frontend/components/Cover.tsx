"use client";
import { useEffect, useState } from "react";
import { API_URL, tokenStore } from "@/lib/api";

const PALETTE = [
  ["#0d1914", "#ece6d6", "#a9541d"], ["#a9541d", "#fff3e6", "#f0c9a3"], ["#25506f", "#e8f1f8", "#8fb4cf"],
  ["#5b2a4a", "#f7e8f1", "#c58aa9"], ["#4b5a2a", "#f0f4e0", "#a9bb74"], ["#8a6a12", "#fff8dc", "#e3c766"],
];
function hash(s: string) {
  let h = 0;
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h;
}

const cache = new Map<string, string>();

/** Authenticated image: fetched with the member's token (artwork is private), cached per session. */
export function useArtwork(path: string | null) {
  const [url, setUrl] = useState<string | null>(path ? (cache.get(path) ?? null) : null);
  useEffect(() => {
    if (!path || cache.has(path)) return;
    let live = true;
    const token = tokenStore.get();
    fetch(`${API_URL}${path}`, { headers: token ? { Authorization: `Token ${token}` } : {} })
      .then((r) => (r.ok ? r.blob() : Promise.reject()))
      .then((b) => {
        const u = URL.createObjectURL(b);
        cache.set(path, u);
        if (live) setUrl(u);
      })
      .catch(() => {});
    return () => { live = false; };
  }, [path]);
  return path ? (cache.get(path) ?? url) : null;
}

export function bustCover(workId: number) {
  cache.delete(`/api/zam/works/${workId}/artwork/`);
  cache.delete(`/api/zam/works/${workId}/artwork/?side=back`);
}

/** The back cover, shown as uploaded (no cropping). Empty until the member adds one — never a placeholder picture. */
export function BackCover({ workId, has }: { workId: number; has: boolean }) {
  const src = useArtwork(has ? `/api/zam/works/${workId}/artwork/?side=back` : null);
  // eslint-disable-next-line @next/next/no-img-element
  return src ? <img src={src} alt="Back cover" style={{ width: "100%", height: "100%", objectFit: "cover", borderRadius: 8 }} /> : null;
}

/** Square cover: the member's artwork when there is one, otherwise a flat generated sleeve from the title (never a fake picture). */
export function Cover({ workId, title, has, size = "100%", label }: { workId: number; title: string; has: boolean; size?: number | string; label?: string }) {
  const src = useArtwork(has ? `/api/zam/works/${workId}/artwork/` : null);
  const [bg, fg, ring] = PALETTE[hash(title) % PALETTE.length];
  return (
    <div className="cover" style={{ width: size, background: bg, color: fg }} role="img" aria-label={`Cover for ${title}`}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" loading="lazy" />
      ) : (
        <>
          <svg viewBox="0 0 100 100" aria-hidden className="cover-rings">
            {[46, 36, 26, 16].map((r) => <circle key={r} cx="64" cy="64" r={r} fill="none" stroke={ring} strokeWidth="1.2" opacity={0.55} />)}
            <circle cx="64" cy="64" r="4" fill={ring} />
          </svg>
          <span className="cover-initial">{title.trim().charAt(0).toUpperCase() || "♪"}</span>
          {label && <span className="cover-label">{label}</span>}
        </>
      )}
    </div>
  );
}


/** A private image fetched with the signed-in user's token (staff covers). Click to open full size in a new tab. */
export function PrivateImage({ path, alt, onOpen }: { path: string; alt: string; onOpen?: () => void }) {
  const src = useArtwork(path);
  if (!src) return <div className="muted small" style={{ display: "grid", placeItems: "center", aspectRatio: "1", border: "1.5px dashed #c9c2b0", borderRadius: 8 }}>Not provided</div>;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} onClick={onOpen} style={{ width: "100%", aspectRatio: "1", objectFit: "cover", borderRadius: 8, cursor: onOpen ? "zoom-in" : undefined }} />;
}

export const CARD_PATH = "/api/zam/me/card.png";
export const PHOTO_PATH = "/api/zam/me/photo/";
export function bustPhoto() { cache.delete(`${CARD_PATH}?side=front`); cache.delete(`${CARD_PATH}?side=back`); cache.delete(PHOTO_PATH); }
