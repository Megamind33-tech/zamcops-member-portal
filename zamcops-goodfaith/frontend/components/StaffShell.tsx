"use client";
import { ThemeToggle } from "@/components/ThemeToggle";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { useStaff } from "@/lib/staff";
import { Loading } from "./ui";
import { useScrolled } from "./useScrolled";
import { IconBooks, IconCard, IconCoin, IconFile, IconLink, IconHash, IconHome, IconMore, IconNote, IconOut, IconUser, IconScale, IconSwap } from "./icons";

const NAV = [
  { href: "/staff", label: "Overview", icon: IconHome, area: null },
  { href: "/staff/members", label: "Members", icon: IconUser, area: "members" },
  { href: "/staff/applications", label: "Applications", icon: IconCard, area: "applications" },
  { href: "/staff/works", label: "Works", icon: IconNote, area: "works" },
  { href: "/staff/catalogues", label: "Catalogues", icon: IconBooks, area: "catalogues" },
  { href: "/staff/imports", label: "Imports", icon: IconBooks, area: "imports" },
  { href: "/staff/disputes", label: "Disputes", icon: IconScale, area: "disputes" },
  { href: "/staff/transfers", label: "Transfers", icon: IconSwap, area: "transfers" },
  { href: "/staff/iswc", label: "ISWC", icon: IconHash, area: "iswc" },
  { href: "/staff/payments", label: "Payments", icon: IconCoin, area: "payments" },
  { href: "/staff/royalties", label: "Royalties", icon: IconCoin, area: "royalties" },
  { href: "/staff/estates", label: "Estates", icon: IconFile, area: "estates" },
  { href: "/staff/estate-claims", label: "Successor claims", icon: IconFile, area: "estates" },
  { href: "/staff/wipo", label: "WIPO Connect", icon: IconLink, area: "wipo" },
  { href: "/staff/rights-owners", label: "Rights owners", icon: IconLink, area: "wipo" },
  { href: "/staff/musical-works", label: "Musical works", icon: IconLink, area: "wipo" },
  { href: "/staff/wipo-corrections", label: "Corrections", icon: IconLink, area: "wipo" },
  { href: "/staff/kyc", label: "KYC updates", icon: IconUser, area: "wipo" },
  { href: "/staff/users", label: "Users", icon: IconUser, area: "users" },
  { href: "/staff/audit", label: "Audit log", icon: IconFile, area: "audit" },
  { href: "/staff/signatures", label: "Signatures", icon: IconFile, area: "signatures" },
  { href: "/staff/security", label: "Security", icon: IconUser, area: null },
] as const;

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
  const cur = (h: string) => (h === "/staff" ? path === "/staff" : path.startsWith(h));
  const tabs = items.slice(0, 4);
  const out = async () => { await logout(); router.replace("/staff/login"); };
  const title = [...items].filter((i) => cur(i.href)).sort((a, b) => b.href.length - a.href.length)[0]?.label ?? "Staff";
  return (
    <div className="shell staff">
      <aside className="side" aria-label="Staff">
        <div className="brand"><b>ZAMCOPS</b><small>Staff console</small></div>
        <nav style={{ display: "grid", gap: 2 }}>
          {items.map((i) => <Link key={i.href} href={i.href} className="navlink" aria-current={cur(i.href) ? "page" : undefined}><i.icon />{i.label}</Link>)}
        </nav>
        <div className="side-foot">
          <div style={{ color: "var(--on-night)" }}>{me.name}</div>
          <div>{me.roles.map((r) => r.label).join(", ")}</div>
          <ThemeToggle className="navlink" />
          <button className="navlink" style={{ padding: "10px 0" }} onClick={out}><IconOut />Sign out</button>
        </div>
      </aside>
      <header className={up ? "topbar up" : "topbar"}>
        <b>{title}</b>
        <Link href="/staff/security" className="me" aria-label={`Staff account: ${me.name}`}>{me.name.split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("")}</Link>
      </header>
      <main className="main" id="content" style={{ maxWidth: 1320 }}>{children}</main>
      <nav className="tabbar" aria-label="Staff" style={{ gridTemplateColumns: `repeat(${tabs.length + 1}, 1fr)` }}>
        {tabs.map((i) => <Link key={i.href} href={i.href} className="tab" aria-current={cur(i.href) ? "page" : undefined}><i.icon /><span>{i.label}</span></Link>)}
        <button className="tab" onClick={() => setMoreFor(path)}><IconMore /><span>More</span></button>
      </nav>
      {more && (<>
        <div className="sheet-back" onClick={() => setMoreFor(null)} />
        <div className="sheet" role="dialog" aria-label="More">
          <i className="grab" aria-hidden />
          <b className="sheet-h">More</b>
          {items.filter((i) => !tabs.includes(i)).map((i) => <Link key={i.href} href={i.href}><i.icon />{i.label}</Link>)}
          <ThemeToggle className="item" />
          <button className="item" onClick={out}><IconOut />Sign out</button>
        </div>
      </>)}
    </div>
  );
}
