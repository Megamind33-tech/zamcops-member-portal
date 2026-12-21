"use client";
import { useSyncExternalStore } from "react";

const sub = (cb: () => void) => { window.addEventListener("scroll", cb, { passive: true }); return () => window.removeEventListener("scroll", cb); };

/** True once the page has scrolled past `y`: the phone top bar then turns frosted and shows the page title, as native apps do. */
export function useScrolled(y = 24) {
  return useSyncExternalStore(sub, () => window.scrollY > y, () => false);
}
