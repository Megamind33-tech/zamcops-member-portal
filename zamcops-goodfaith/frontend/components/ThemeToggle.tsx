"use client";
import { useSyncExternalStore } from "react";

type Theme = "dark" | "light";
const KEY = "zam-theme";
const EVENT = "zam-theme-change";

const read = (): Theme => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");
const subscribe = (cb: () => void) => { window.addEventListener(EVENT, cb); return () => window.removeEventListener(EVENT, cb); };

/** Sun/moon switch. The choice is remembered on this device; the page script in layout.tsx applies it before first paint. */
export function ThemeToggle({ className = "navlink", withLabel = true }: { className?: string; withLabel?: boolean }) {
  const theme = useSyncExternalStore<Theme>(subscribe, read, () => "light");
  const next: Theme = theme === "dark" ? "light" : "dark";
  function flip() {
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem(KEY, next); } catch { /* private mode: the choice just isn't remembered */ }
    window.dispatchEvent(new Event(EVENT));
  }
  const label = theme === "dark" ? "Light mode" : "Dark mode";
  return (
    <button type="button" className={className} onClick={flip} aria-label={`Switch to ${next} mode`} title={label}>
      {theme === "dark" ? (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
      ) : (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" /></svg>
      )}
      {withLabel && <span>{label}</span>}
    </button>
  );
}
