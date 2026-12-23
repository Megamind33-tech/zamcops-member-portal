"use client";
import { ThemeToggle } from "@/components/ThemeToggle";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { useSession } from "@/lib/session";
import { MoreSheet } from "./MoreSheet";
import { Loading } from "./ui";
import { useScrolled } from "./useScrolled";
import { BrandMark, NavGroups, Wordmark } from "./NavGroups";
import { IconBars, IconBooks, IconCard, IconCoin, IconFile, IconGlobe, IconHash, IconHeir, IconHome, IconList, IconMic, IconMore, IconNote, IconOut, IconPie, IconPlus, IconScale, IconSwap, IconUser } from "./icons";

type Item = { href: string; label: string; icon: () => ReactNode; group: string; publisherOnly?: boolean };
export const NAV: Item[] = [
  { href: "/home", label: "Home", icon: IconHome, group: "" },
  { href: "/works", label: "My Works", icon: IconNote, group: "Music" },
  { href: "/works/new", label: "Register Your Music", icon: IconPlus, group: "Music" },
  { href: "/artists", label: "My Artists", icon: IconMic, group: "Music", publisherOnly: true },
  { href: "/catalogues", label: "My Catalogues", icon: IconBooks, group: "Music", publisherOnly: true },
  { href: "/rights", label: "My Rights", icon: IconPie, group: "Music" },
  { href: "/iswc", label: "ISWC Services", icon: IconHash, group: "Music" },
  { href: "/transfers", label: "Transfers", icon: IconSwap, group: "Music", publisherOnly: true },
  { href: "/disputes", label: "Disputes", icon: IconScale, group: "Music" },
  { href: "/royalties", label: "Royalties", icon: IconBars, group: "Money" },
  { href: "/statements", label: "Past Statements", icon: IconList, group: "Money" },
  { href: "/payments", label: "Payments", icon: IconCoin, group: "Money" },
  { href: "/membership", label: "My Membership", icon: IconCard, group: "Membership" },
  { href: "/wipo", label: "My ZAMCOPS Record", icon: IconGlobe, group: "Membership" },
  { href: "/estates", label: "Late relative's estate", icon: IconHeir, group: "Membership" },
  { href: "/documents", label: "Documents", icon: IconFile, group: "Membership" },
  { href: "/account", label: "Account", icon: IconUser, group: "Membership" },
];

/** What a member can open before they have paid: existing members (locked) see only the fee and Payments; new applicants also need My Membership to apply and pay. */
export function lockState(m: { status: string; legacy_import: boolean; fee_paid_at?: string | null; confirmed_at?: string | null }): "open" | "locked" | "applicant" | "expired" {
  if ((m.status === "ACTIVE" && !m.fee_paid_at) || (m.status === "LAPSED" && !m.confirmed_at) || (m.legacy_import && m.status === "PENDING_PAYMENT" && !m.fee_paid_at)) return "locked";
  if (!m.fee_paid_at) return "applicant";
  if (m.status === "LAPSED") return "expired"; // the membership ran out: look at what is here and renew, change nothing
  return "open";
}
const ALLOWED: Record<string, string[]> = { locked: ["/home", "/payments", "/pay", "/account", "/wipo", "/estates"], applicant: ["/home", "/membership", "/artists", "/royalties", "/payments", "/pay", "/account", "/wipo", "/estates"],
  expired: ["/home", "/membership", "/works", "/royalties", "/payments", "/pay", "/account", "/wipo", "/estates"] };

/** Can send in works: active members, and applicants who have paid. */
export const canRegister = (m: { status: string; fee_paid_at?: string | null }) => !!m.fee_paid_at && (m.status === "ACTIVE" || m.status === "SUBMITTED");

const initials = (n: string) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");

function isCurrent(path: string, href: string) {
  if (href === "/works") return path === "/works" || path.startsWith("/albums") || (path.startsWith("/works/") && !path.startsWith("/works/new"));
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
  const blocked = !!allowed && !allowed.some((h) => path === h || path.startsWith(h + "/")) || (lock === "expired" && path === "/works/new");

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
  const tabs = (allowed && lock !== "expired" ? [items[0], pick("/membership"), pick("/payments"), pick("/account")] : [items[0], pick("/works"), pick("/royalties"), pick(lock === "expired" ? "/membership" : "/payments")]).filter((i): i is (typeof items)[number] => !!i);

  const here = items.filter((i) => isCurrent(path, i.href)).sort((a, b) => b.href.length - a.href.length)[0];
  const rest = items.filter((i) => !tabs.includes(i));
  const title = here ? here.label : path.startsWith("/albums") ? "Singles and albums" : "ZAMCOPS";

  return (
    <div className="shell">
      <aside className="side" aria-label="Main">
        <BrandMark href="/home" note="Member portal" />
        {pick("/works/new") && <Link href="/works/new" className="btn side-cta"><IconPlus />Register your music</Link>}
        <NavGroups items={items.filter((i) => i.href !== "/works/new")} isCurrent={(h) => isCurrent(path, h)} />
        <div className="side-foot">
          <div className="side-who"><b>{member.stage_name || member.legal_name}</b>{member.category_label}{member.member_number ? `, ${member.member_number}` : ""}</div>
          <ThemeToggle className="navlink" />
          <button className="navlink" onClick={out}><IconOut />Sign out</button>
        </div>
      </aside>

      <header className={up ? "topbar up" : "topbar"}>
        <Link href="/home" aria-label="ZAMCOPS home"><Wordmark /></Link>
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
        <button className="tab" onClick={() => setMore(true)} aria-haspopup="dialog" aria-expanded={more} aria-current={here && rest.includes(here) ? "page" : undefined}><IconMore /><span>More</span></button>
      </nav>

      {more && <MoreSheet items={rest} isCurrent={(h) => isCurrent(path, h)} onClose={() => setMore(false)} onSignOut={out} />}
    </div>
  );
}
