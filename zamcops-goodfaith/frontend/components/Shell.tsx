"use client";
import { ThemeToggle } from "@/components/ThemeToggle";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { useSession } from "@/lib/session";
import { Loading } from "./ui";
import { useScrolled } from "./useScrolled";
import { IconBars, IconList, IconBooks, IconCard, IconMic, IconCoin, IconFile, IconHash, IconHome, IconLink, IconMore, IconNote, IconOut, IconPie, IconPlus, IconScale, IconSwap, IconUser } from "./icons";

type Item = { href: string; label: string; icon: () => ReactNode; publisherOnly?: boolean };
export const NAV: Item[] = [
  { href: "/home", label: "Home", icon: IconHome },
  { href: "/membership", label: "My Membership", icon: IconCard },
  { href: "/works", label: "My Works", icon: IconNote },
  { href: "/works/new", label: "Register a Work", icon: IconPlus },
  { href: "/artists", label: "My Artists", icon: IconMic, publisherOnly: true },
  { href: "/rights", label: "My Rights", icon: IconPie },
  { href: "/catalogues", label: "My Catalogues", icon: IconBooks, publisherOnly: true },
  { href: "/transfers", label: "Transfers", icon: IconSwap, publisherOnly: true },
  { href: "/disputes", label: "Disputes", icon: IconScale },
  { href: "/iswc", label: "ISWC Services", icon: IconHash },
  { href: "/royalties", label: "Royalties", icon: IconBars },
  { href: "/wipo", label: "My WIPO Record", icon: IconLink },
  { href: "/estates", label: "Late relative's estate", icon: IconLink },
  { href: "/statements", label: "Past Statements", icon: IconList },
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
const ALLOWED: Record<string, string[]> = { locked: ["/home", "/payments", "/account", "/wipo", "/estates"], applicant: ["/home", "/membership", "/artists", "/royalties", "/payments", "/account", "/wipo", "/estates"] };

const initials = (n: string) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");

function isCurrent(path: string, href: string) {
  if (href === "/works") return path === "/works" || (path.startsWith("/works/") && !path.startsWith("/works/new"));
  return path === href || path.startsWith(href + "/");
}

export function Shell({ children }: { children: ReactNode }) {
  const { member, loading, notMember, logout } = useSession();
  const router = useRouter();
  const path = usePathname();
  const [moreFor, setMoreFor] = useState<string | null>(null);
  const up = useScrolled();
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
  const pick = (h: string) => items.find((i) => i.href === h);
  const tabs = allowed ? items.slice(0, 3) : [items[0], pick("/works"), pick("/royalties"), pick("/payments")].filter((i): i is (typeof items)[number] => !!i);

  const here = items.filter((i) => isCurrent(path, i.href)).sort((a, b) => b.href.length - a.href.length)[0];
  const title = here ? here.label : path.startsWith("/albums") ? "Albums" : "ZAMCOPS";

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

      <header className={up ? "topbar up" : "topbar"}>
        <b>{title}</b>
        <Link href="/account" className="me" aria-label={`Account: ${member.stage_name || member.legal_name}`}>{initials(member.stage_name || member.legal_name)}</Link>
      </header>
      <main className="main" id="content">{children}</main>

      <nav className="tabbar" aria-label="Main">
        {tabs.map((i) => (
          <Link key={i.href} href={i.href} className="tab" aria-current={isCurrent(path, i.href) ? "page" : undefined}>
            <i.icon />
            <span>{i.label.replace("My ", "")}</span>
          </Link>
        ))}
        <button className="tab" onClick={() => setMore(true)} aria-haspopup="dialog" aria-expanded={more}><IconMore /><span>More</span></button>
      </nav>

      {more && (
        <>
          <div className="sheet-back" onClick={() => setMore(false)} />
          <div className="sheet" role="dialog" aria-label="More">
            <i className="grab" aria-hidden />
            <b className="sheet-h">More</b>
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
