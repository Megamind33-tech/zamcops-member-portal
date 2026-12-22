"use client";
import { useEffect, useRef, type KeyboardEvent } from "react";
import { NavGroups, type NavItem } from "./NavGroups";
import { ThemeToggle } from "./ThemeToggle";
import { IconOut } from "./icons";


/** The phone menu behind the "More" tab, for both shells. Focus stays inside while it is open and returns to the tab on close. */
export function MoreSheet({ items, isCurrent, onClose, onSignOut }: { items: readonly NavItem[]; isCurrent: (href: string) => boolean; onClose: () => void; onSignOut: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const scroll = document.body.style.overflow;
    ref.current?.focus();
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = scroll; prev?.focus?.(); };
  }, []);
  function keys(e: KeyboardEvent) {
    if (e.key === "Escape") return onClose();
    if (e.key !== "Tab" || !ref.current) return;
    const all = ref.current.querySelectorAll<HTMLElement>("a, button");
    const first = all[0], last = all[all.length - 1], at = document.activeElement;
    if (e.shiftKey && (at === first || at === ref.current)) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && at === last) { e.preventDefault(); first.focus(); }
  }
  return (
    <>
      <div className="sheet-back" onClick={onClose} />
      <div className="sheet" role="dialog" aria-modal="true" aria-label="More" ref={ref} tabIndex={-1} onKeyDown={keys}>
        <i className="grab" aria-hidden />
        <div className="sheet-top"><b className="sheet-h">More</b><button className="btn small ghost" onClick={onClose}>Close</button></div>
        <NavGroups items={items} isCurrent={isCurrent} onPick={onClose} />
        <ThemeToggle className="navlink" />
        <button className="navlink" onClick={onSignOut}><IconOut />Sign out</button>
      </div>
    </>
  );
}
