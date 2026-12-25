"use client";
import { ThemeToggle } from "@/components/ThemeToggle";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { useStaff } from "@/lib/staff";
import { MoreSheet } from "./MoreSheet";
import { Loading } from "./ui";
import { useScrolled } from "./useScrolled";
import { BrandMark, NavGroups, Wordmark } from "./NavGroups";
import { IconBars, IconBooks, IconCard, IconClock, IconCoin, IconEdit, IconFile, IconGlobe, IconHash, IconHeir, IconHome, IconLock, IconMail, IconMic, IconMore, IconNote, IconOut, IconPen, IconScale, IconSwap, IconUpload, IconUser, IconUsers } from "./icons";

const NAV = [
  { href: "/staff", label: "Overview", icon: IconHome, area: null, group: "" },
  { href: "/staff/members", label: "Members", icon: IconUsers, area: "members", group: "People" },
  { href: "/staff/claimed-accounts", label: "Claimed accounts", icon: IconUser, area: "members", group: "People" },
  { href: "/staff/applications", label: "Applications", icon: IconCard, area: "applications", group: "People" },
  { href: "/staff/kyc", label: "KYC updates", icon: IconEdit, area: "kyc", group: "People" },
  { href: "/staff/estates", label: "Estates", icon: IconHeir, area: "estates", group: "People" },
  { href: "/staff/estate-claims", label: "Successor claims", icon: IconFile, area: "estate_claims", group: "People" },
  { href: "/staff/emails", label: "Email members", icon: IconMail, area: "emails", group: "People" },
  { href: "/staff/works", label: "Works", icon: IconNote, area: "works", group: "Music" },
  { href: "/staff/catalogues", label: "Catalogues", icon: IconBooks, area: "catalogues", group: "Music" },
  { href: "/staff/imports", label: "Imports", icon: IconUpload, area: "imports", group: "Music" },
  { href: "/staff/iswc", label: "ISWC", icon: IconHash, area: "iswc", group: "Music" },
  { href: "/staff/transfers", label: "Transfers", icon: IconSwap, area: "transfers", group: "Music" },
  { href: "/staff/disputes", label: "Disputes", icon: IconScale, area: "disputes", group: "Music" },
  { href: "/staff/payments", label: "Payments", icon: IconCoin, area: "payments", group: "Money" },
  { href: "/staff/service-fees", label: "Service fees", icon: IconFile, area: "audit", group: "Money" },
  { href: "/staff/discounts", label: "Song discounts", icon: IconHash, area: "audit", group: "Money" },
  { href: "/staff/royalties", label: "Royalties", icon: IconBars, area: "royalties", group: "Money" },
  { href: "/staff/pay-members", label: "Pay members", icon: IconSwap, area: "pay_members", group: "Money" },
  { href: "/staff/wipo", label: "Link and claims", icon: IconGlobe, area: "wipo", group: "WIPO Connect" },
  { href: "/staff/rights-owners", label: "Rights owners", icon: IconUser, area: "wipo", group: "WIPO Connect" },
  { href: "/staff/musical-works", label: "Musical works", icon: IconMic, area: "wipo", group: "WIPO Connect" },
  { href: "/staff/wipo-corrections", label: "Corrections", icon: IconPen, area: "wipo", group: "WIPO Connect" },
  { href: "/staff/users", label: "Users", icon: IconUser, area: "users", group: "Administration" },
  { href: "/staff/audit", label: "Audit log", icon: IconClock, area: "audit", group: "Administration" },
  { href: "/staff/signatures", label: "Signatures", icon: IconPen, area: "signatures", group: "Administration" },
  { href: "/staff/security", label: "My account", icon: IconLock, area: null, group: "Administration" },
] as const;
/** The phone tab bar takes the first four of these that the officer may open. */
const TABS = ["/staff", "/staff/members", "/staff/applications", "/staff/works", "/staff/payments", "/staff/royalties", "/staff/pay-members", "/staff/rights-owners", "/staff/musical-works"];

export function StaffShell({ children }: { children: ReactNode }) {
  const { me, loading, denied, logout } = useStaff();
  const router = useRouter();
  const path = usePathname();
  const [moreFor, setMoreFor] = useState<string | null>(null);
  const up = useScrolled();
  const more = moreFor === path;

  useEffect(() => {
    if (loading) return;
    if (!me && !denied) router.replace("/staff/login");
    else if (me && !me.two_factor) router.replace("/staff/security");
  }, [loading, me, denied, router]);

  if (loading) return <div className="main"><Loading /></div>;
  if (denied) return (
    <div className="public"><h1>This is the staff console</h1><p>Your account is a member account. Members sign in at the member portal.</p>
      <p className="row"><Link className="btn" href="/home">Go to member portal</Link><button className="btn ghost" onClick={() => void logout().then(() => router.replace("/staff/login"))}>Sign out</button></p></div>
  );
  if (!me || !me.two_factor) return null;

  const items = NAV.filter((i) => !i.area || me.areas[i.area]);
  const cur = (h: string) => (h === "/staff" ? path === "/staff" : path === h || path.startsWith(h + "/"));
  const tabs = TABS.map((h) => items.find((i) => i.href === h)).filter((i): i is (typeof items)[number] => !!i).slice(0, 4);
  const out = async () => { await logout(); router.replace("/staff/login"); };
  const rest = items.filter((i) => !tabs.includes(i));
  const here = [...items].filter((i) => cur(i.href)).sort((a, b) => b.href.length - a.href.length)[0];
  const title = here?.label ?? "Staff";
  return (
    <div className="shell staff">
      <aside className="side" aria-label="Staff">
        <BrandMark href="/staff" note="Staff console" />
        <NavGroups items={items} isCurrent={cur} />
        <div className="side-foot">
          <div className="side-who"><b>{me.name}</b>{me.roles.map((r) => r.label).join(", ")}</div>
          <ThemeToggle className="navlink" />
          <button className="navlink" onClick={out}><IconOut />Sign out</button>
        </div>
      </aside>
      <header className={up ? "topbar up" : "topbar"}>
        <Link href="/staff" aria-label="Staff console overview"><Wordmark /></Link>
        <b>{title}</b>
        <Link href="/staff/security" className="me" aria-label={`Staff account: ${me.name}`}>{me.name.split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("")}</Link>
      </header>
      <main className="main" id="content">{children}</main>
      <nav className="tabbar" aria-label="Staff">
        {tabs.map((i) => <Link key={i.href} href={i.href} className="tab" aria-current={cur(i.href) ? "page" : undefined}><i.icon /><span>{i.label}</span></Link>)}
        <button className="tab" onClick={() => setMoreFor(path)} aria-haspopup="dialog" aria-expanded={more} aria-current={here && rest.includes(here) ? "page" : undefined}><IconMore /><span>More</span></button>
      </nav>
      {more && <MoreSheet items={rest} isCurrent={cur} onClose={() => setMoreFor(null)} onSignOut={out} />}
    </div>
  );
}
