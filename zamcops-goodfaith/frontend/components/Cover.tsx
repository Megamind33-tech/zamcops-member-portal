"use client";
import { useEffect, useState } from "react";
import { API_URL } from "@/lib/api";

function hash(s: string) {
  let h = 0;
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h;
}

const cache = new Map<string, string>();

/** Authenticated image: fetched with the member's sign-in cookie (artwork is private), cached per session. */
export function useArtwork(path: string | null) {
  const [url, setUrl] = useState<string | null>(path ? (cache.get(path) ?? null) : null);
  useEffect(() => {
    if (!path || cache.has(path)) return;
    let live = true;
    fetch(`${API_URL}${path}`, { credentials: "include" })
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
  return src ? <img className="size-full object-cover" src={src} alt="Back cover" /> : null;
}

/** Square cover: the member's artwork when there is one, otherwise a record in one of the brand colours with the title's first letter (never a fake picture). */
export function Cover({ workId, title, has }: { workId: number; title: string; has: boolean }) {
  const src = useArtwork(has ? `/api/zam/works/${workId}/artwork/` : null);
  return (
    <div className={`cover c${hash(title) % 6}`} role="img" aria-label={`Cover for ${title}`}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" loading="lazy" />
      ) : (
        <>
          <svg viewBox="0 0 100 100" aria-hidden className="cover-disc">
            <circle cx="50" cy="50" r="42" fill="#0e0c0a" />
            {[38, 34, 30, 26].map((r) => <circle key={r} cx="50" cy="50" r={r} fill="none" stroke="#fff" strokeOpacity=".16" strokeWidth=".6" />)}
            <circle cx="50" cy="50" r="21" fill="var(--label)" />
          </svg>
          <span className="cover-initial">{title.trim().charAt(0).toUpperCase() || "♪"}</span>
        </>
      )}
    </div>
  );
}


/** A private image fetched with the signed-in user's token (staff covers). Click to open full size in a new tab. */
export function PrivateImage({ path, alt, onOpen }: { path: string; alt: string; onOpen?: () => void }) {
  const src = useArtwork(path);
  if (!src) return <div className="muted small no-image">Not provided</div>;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} onClick={onOpen} className={onOpen ? "photo-open cursor-zoom-in" : "photo-open"} />;
}

export const CARD_PATH = "/api/zam/me/card.png";
export const PHOTO_PATH = "/api/zam/me/photo/";
export function bustPhoto() { cache.delete(`${CARD_PATH}?side=front`); cache.delete(`${CARD_PATH}?side=back`); cache.delete(PHOTO_PATH); }
