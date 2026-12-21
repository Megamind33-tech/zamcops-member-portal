import Link from "next/link";
import type { ReactNode } from "react";

export type NavItem = { href: string; label: string; icon: () => ReactNode; group: string };

/** The ZAMCOPS logo as supplied. Its size is set by the place it stands in. */
export function Wordmark() {
  // eslint-disable-next-line @next/next/no-img-element
  return <img src="/brand/zamcops-wordmark.png" alt="" width={136} height={32} />;
}

export function BrandMark({ href, note }: { href: string; note: string }) {
  return <div className="brand"><Link href={href} aria-label="ZAMCOPS"><Wordmark /></Link><small>{note}</small></div>;
}

/** Links under their headings, for the side menu and the phone's More menu. A heading shows only when one of its links does. */
export function NavGroups({ items, isCurrent, onPick }: { items: readonly NavItem[]; isCurrent: (href: string) => boolean; onPick?: () => void }) {
  const groups = [...new Set(items.map((i) => i.group))];
  return (
    <nav aria-label="Sections">
      {groups.map((g) => (
        <div key={g} className="nav-group">
          {g && <div className="nav-h">{g}</div>}
          {items.filter((i) => i.group === g).map((i) => (
            <Link key={i.href} href={i.href} className="navlink" aria-current={isCurrent(i.href) ? "page" : undefined} onClick={onPick}><i.icon /><span>{i.label}</span></Link>
          ))}
        </div>
      ))}
    </nav>
  );
}
