"use client";
import { ThemeToggle } from "@/components/ThemeToggle";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { useSession } from "@/lib/session";
import { Loading } from "./ui";
import { IconBars, IconBooks, IconCard, IconMic, IconCoin, IconFile, IconHash, IconHome, IconMore, IconNote, IconOut, IconPie, IconPlus, IconUser } from "./icons";

type Item = { href: string; label: string; icon: () => ReactNode; publisherOnly?: boolean };
export const NAV: Item[] = [
  { href: "/home", label: "Home", icon: IconHome },
  { href: "/membership", label: "My Membership", icon: IconCard },
  { href: "/works", label: "My Works", icon: IconNote },
  { href: "/works/new", label: "Register a Work", icon: IconPlus },
  { href: "/artists", label: "My Artists", icon: IconMic, publisherOnly: true },
  { href: "/rights", label: "My Rights", icon: IconPie },
  { href: "/catalogues", label: "My Catalogues", icon: IconBooks, publisherOnly: true },
  { href: "/iswc", label: "ISWC Services", icon: IconHash },
  { href: "/royalties", label: "Royalties", icon: IconBars },
  { href: "/documents", label: "Documents", icon: IconFile },
  { href: "/payments", label: "Payments", icon: IconCoin },
  { href: "/account", label: "Account", icon: IconUser },
];

/** What a member can open before they have paid: existing members (locked) see only the fee and Payments; new applicants also need My Membership to apply and pay. */
export function lockState(m: { status: string; legacy_import: boolean; fee_paid_at?: string | null; confirmed_at?: string | null }): "open" | "locked" | "applicant" {
  if ((m.status === "ACTIVE" && !m.fee_paid_at) || (m.status === "LAPSED" && !m.confirmed_at) || (m.legacy_import && m.status === "PENDING_PAYMENT" && !m.fee_paid_at)) return "locked";
  if (!m.fee_paid_at) return "applicant";
  return "open";
}
const ALLOWED: Record<string, string[]> = { locked: ["/home", "/payments", "/account"], applicant: ["/home", "/membership", "/artists", "/royalties", "/payments", "/account"] };

function isCurrent(path: string, href: string) {
  if (href === "/works") return path === "/works" || (path.startsWith("/works/") && !path.startsWith("/works/new"));
  return path === href || path.startsWith(href + "/");
}

export function Shell({ children }: { children: ReactNode }) {
  const { member, loading, notMember, logout } = useSession();
  const router = useRouter();
  const path = usePathname();
  const [moreFor, setMoreFor] = useState<string | null>(null);
  const more = moreFor === path; // closes automatically when the route changes
  const setMore = (open: boolean) => setMoreFor(open ? path : null);

  const lock = member ? lockState(member) : "open";
  const allowed = ALLOWED[lock];
  const blocked = !!allowed && !allowed.some((h) => path === h || path.startsWith(h + "/"));

  useEffect(() => {
    if (!loading && !member && !notMember) router.replace("/login");
    else if (member && blocked) router.replace("/home");
  }, [loading, member, notMember, router, blocked]);

  if (loading) return <div className="main"><Loading /></div>;
  if (notMember) {
    return (
      <div className="public">
        <h1>This sign-in is for ZAMCOPS staff</h1>
        <p>Members use this portal. Staff review applications and works in the staff console.</p>
        <p className="row"><Link className="btn" href="/staff">Open staff console</Link><button className="btn ghost" onClick={() => void logout().then(() => router.replace("/login"))}>Sign out</button></p>
      </div>
    );
  }
  if (!member || blocked) return null;

  const items = NAV.filter((i) => (!i.publisherOnly || member.category === "PUBLISHER") && (!allowed || allowed.includes(i.href)));
  const out = async () => { await logout(); router.replace("/login"); };
  const tabs = allowed ? items.slice(0, 3) : [items[0], items[2], items[3], items.find((i) => i.href === "/payments")!];

  return (
    <div className="shell">
      <aside className="side" aria-label="Main">
        <div className="brand"><b>ZAMCOPS</b><small>Membership &amp; Repertoire</small></div>
        <nav style={{ display: "grid", gap: 2 }}>
          {items.map((i) => (
            <Link key={i.href} href={i.href} className="navlink" aria-current={isCurrent(path, i.href) ? "page" : undefined}>
              <i.icon />{i.label}
            </Link>
          ))}
        </nav>
        <div className="side-foot">
          <div style={{ color: "var(--on-night)" }}>{member.stage_name || member.legal_name}</div>
          <div>{member.category_label}{member.member_number ? ` · ${member.member_number}` : ""}</div>
          <ThemeToggle className="navlink" />
          <button className="navlink" style={{ padding: "10px 0" }} onClick={out}><IconOut />Sign out</button>
        </div>
      </aside>

      <div className="topbar"><b>ZAMCOPS</b><span style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 13, color: "var(--on-night-2)" }}>{member.category_label}<ThemeToggle className="iconbtn" withLabel={false} /></span></div>
      <main className="main" id="content">{children}</main>

      <nav className="tabbar" aria-label="Main">
        {tabs.map((i, n) => (
          <Link key={i.href} href={i.href} className={`tab ${n === 2 && !allowed ? "primary" : ""}`} aria-current={isCurrent(path, i.href) ? "page" : undefined}>
            {n === 2 && !allowed ? <span className="fab"><i.icon /></span> : <i.icon />}
            <span>{n === 2 && !allowed ? "Register" : i.label.replace("My ", "")}</span>
          </Link>
        ))}
        <button className="tab" onClick={() => setMore(true)} aria-haspopup="dialog" aria-expanded={more}><IconMore /><span>More</span></button>
      </nav>

      {more && (
        <>
          <div className="sheet-back" onClick={() => setMore(false)} />
          <div className="sheet" role="dialog" aria-label="More">
            {items.filter((i) => !tabs.includes(i)).map((i) => (
              <Link key={i.href} href={i.href}><i.icon />{i.label}</Link>
            ))}
            <ThemeToggle className="item" />
            <button className="item" onClick={out}><IconOut />Sign out</button>
          </div>
        </>
      )}
    </div>
  );
}
