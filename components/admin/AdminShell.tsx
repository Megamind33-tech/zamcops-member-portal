"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { CalendarClock,
  LayoutDashboard,
  Users,
  Contact,
  BookUser,
  FileText,
  Music2,
  Disc3,
  FolderOpen,
  Wallet,
  CalendarRange,
  Layers,
  Calculator,
  ListChecks,
  PiggyBank,
  Handshake,
  BarChart3,
  LifeBuoy,
  Bell,
  LogOut,
  Smartphone,
  Menu,
  X,
  ShieldCheck,
  PenLine,
  ChevronRight,
  UserRound,
  Library,
  UsersRound,
  Building2,
  Globe2,
  Table2,
  Fingerprint,
  BookMarked,
  FileSignature,
  FileSpreadsheet,
  Settings2,
  GitCompare,
  History,
  Music,
  Film,
  Clapperboard,
  Disc,
  BookText,
  Drama,
  Palette,
  SlidersHorizontal,
  Cable,
  ListPlus,
  AlertTriangle,
} from "lucide-react";
import { Logo } from "@/components/ui/Logo";
import { useAdminAuth } from "@/lib/adminAuth";
import { useAdminData } from "@/lib/adminClient";
import { cn } from "@/lib/format";

// The menu follows WIPO Connect's main menu (Rights Owners, Works, Matching and
// Distribution …) and its names. Pages that only exist because ZAMCOPS has a
// member portal sit in their own group at the end.
const sections = [
  { title: "Home", items: [{ href: "/admin", label: "Home page", icon: LayoutDashboard, exact: true }] },
  {
    title: "Rights Owners",
    items: [
      { href: "/admin/register", label: "Browse", icon: BookUser },
      { href: "/admin/groups", label: "Group", icon: UsersRound },
    ],
  },
  {
    title: "Works",
    items: [
      { href: "/admin/catalogue", label: "Browse all Creation Classes", icon: Library },
      { href: "/admin/catalogue?cc=MW", label: "Musical Works", icon: Music },
      { href: "/admin/catalogue?cc=AV", label: "AV Works", icon: Film },
      { href: "/admin/catalogue?cc=AVP", label: "AV Productions", icon: Clapperboard },
      { href: "/admin/catalogue?cc=SR", label: "Sound Recordings", icon: Disc },
      { href: "/admin/catalogue?cc=LW,LF,LN,DW,SM", label: "Textual Works and Publications", icon: BookText },
      { href: "/admin/catalogue?cc=DM", label: "Theatrical and Dance", icon: Drama },
      { href: "/admin/catalogue?cc=WA,PH", label: "Visual Arts", icon: Palette },
      { href: "/admin/works", label: "Pending", icon: FileText },
      { href: "/admin/work-sets", label: "Set", icon: ListChecks },
    ],
  },
  {
    title: "Agreements and Mandates",
    items: [{ href: "/admin/agreements", label: "Browse", icon: FileSignature }],
  },
  {
    title: "Matching and Distribution",
    items: [
      { href: "/admin/usage-log", label: "Usage Log", icon: FileSpreadsheet },
      { href: "/admin/matching-settings", label: "Matching Settings", icon: Settings2 },
      { href: "/admin/distributions", label: "Distribution", icon: CalendarRange },
      { href: "/admin/pools", label: "Distribution Pool", icon: Layers },
      { href: "/admin/allocation-methods", label: "Allocation Method", icon: Calculator },
      { href: "/admin/pending-matches", label: "Pending Matches", icon: GitCompare },
      { href: "/admin/reserves", label: "Reserve Management", icon: PiggyBank },
    ],
  },
  {
    title: "Operational",
    items: [
      { href: "/admin/reference/cmo", label: "CMO", icon: Building2 },
      { href: "/admin/reference/territories", label: "Territories", icon: Globe2 },
      { href: "/admin/reference/reference-table", label: "Reference Table", icon: Table2 },
      { href: "/admin/reference/identifiers", label: "Identifiers", icon: Fingerprint },
      { href: "/admin/reference/local-references", label: "Local References", icon: BookMarked },
    ],
  },
  {
    title: "BI & Reports",
    items: [
      { href: "/admin/reports", label: "Business Intelligence", icon: BarChart3 },
      { href: "/admin/audit", label: "Audit", icon: History },
    ],
  },
  {
    title: "Administration",
    items: [
      { href: "/admin/administration/accounts", label: "User Accounts", icon: UserRound },
      { href: "/admin/administration/security-groups", label: "Security Groups", icon: ShieldCheck },
      { href: "/admin/administration/parameters", label: "Parameters", icon: SlidersHorizontal },
      { href: "/admin/administration/technical-settings", label: "Technical Settings", icon: Cable },
      { href: "/admin/administration/dynamic-fields", label: "Dynamic Fields", icon: ListPlus },
      { href: "/admin/administration/issue-log", label: "Issue Log", icon: AlertTriangle },
    ],
  },
  {
    title: "Member Portal",
    items: [
      { href: "/admin/members", label: "Member Applications", icon: Users },
      { href: "/admin/directory", label: "All Members", icon: Contact },
      { href: "/admin/renewals", label: "Renewals", icon: CalendarClock },
      { href: "/admin/songs", label: "Song Submissions", icon: Music2 },
      { href: "/admin/albums", label: "Album Submissions", icon: Disc3 },
      { href: "/admin/files", label: "Uploaded Files", icon: FolderOpen },
      { href: "/admin/royalties", label: "Royalty Summary", icon: Wallet },
      { href: "/admin/licensing", label: "Licensing Desk", icon: Handshake },
      { href: "/admin/support", label: "Support Inbox", icon: LifeBuoy },
      { href: "/admin/notices", label: "Member notices", icon: Bell },
      { href: "/admin/signatures", label: "Official Signatures", icon: PenLine },
      { href: "/admin/member-reports", label: "Member reports", icon: BarChart3 },
    ],
  },
];
const nav: { href: string; label: string; icon: typeof LayoutDashboard; exact?: boolean }[] = sections.flatMap((x) => x.items);

const crumbs: Record<string, string> = {};
for (const n of nav) {
  const path = n.href.split("?")[0];
  if (!(path in crumbs)) crumbs[path] = n.label;
}

function initials(name?: string): string {
  if (!name) return "ZS";
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "ZS";
}

export function AdminShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const search = useSearchParams();
  const router = useRouter();
  const { logout, admin } = useAdminAuth();
  const { members, supportTickets, error: dataError, reload } = useAdminData();
  const [open, setOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  const pendingMembers = members.filter((m) => m.membershipStatus === "Pending").length;
  const openTickets = supportTickets.filter((t) => t.status === "Open").length;

  // Close the mobile drawer on navigation.
  useEffect(() => {
    setOpen(false);
  }, [pathname]);

  // Dismiss the account menu on outside click.
  useEffect(() => {
    function onClick(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenuOpen(false);
    }
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  // Menu items can carry a creation-class filter (?cc=MW): they are on only when that filter is the one in use.
  const active = (href: string, exact?: boolean) => {
    const [path, query] = href.split("?");
    const cc = search.get("cc") ?? "";
    if (query) return pathname === path && cc === new URLSearchParams(query).get("cc");
    if (exact) return pathname === path;
    if (path === "/admin/catalogue" && pathname === path && cc) return false;
    return pathname === path || pathname.startsWith(path + "/");
  };

  // Detail pages sit under a list page: show the list as the parent crumb.
  const parent = nav.find((n) => !n.exact && n.href !== "/admin" && pathname.startsWith(n.href + "/"));
  const isDetail = !!parent;
  const crumb = parent
    ? ({ "/admin/members": "Member Detail", "/admin/register": "Right-holder", "/admin/catalogue": "Work", "/admin/groups": "Group", "/admin/distributions": "Distribution", "/admin/pools": "Pool", "/admin/work-sets": "Work Set" } as Record<string, string>)[parent.href] ?? "Detail"
    : crumbs[pathname] || "Dashboard";

  const doLogout = async () => {
    await logout();
    router.replace("/admin/login");
  };

  return (
    <div className="admin-surface lg:flex">
      {/* Mobile drawer overlay */}
      {open && (
        <button
          aria-label="Close menu"
          onClick={() => setOpen(false)}
          className="fixed inset-0 z-40 bg-zam-ink/50 backdrop-blur-sm lg:hidden"
        />
      )}

      {/* Sidebar — dark ink rail; off-canvas drawer on mobile */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-[250px] shrink-0 flex-col bg-[#1b3f66] transition-transform duration-300 ease-out",
          "lg:sticky lg:top-0 lg:z-auto lg:h-[100dvh] lg:translate-x-0",
          open ? "translate-x-0 shadow-2xl" : "-translate-x-full"
        )}
      >
        <div className="flex h-14 items-center justify-between px-4">
          <Logo size={26} onDark />
          <button
            onClick={() => setOpen(false)}
            className="grid h-9 w-9 place-items-center rounded-lg text-white/70 hover:bg-white/10 lg:hidden"
            aria-label="Close menu"
          >
            <X size={18} />
          </button>
        </div>

        <div className="flex items-center gap-2 border-y border-white/10 px-4 py-2">
          <span className="grid h-7 w-7 place-items-center rounded-lg bg-zam-orange/20 text-zam-orange">
            <ShieldCheck size={16} />
          </span>
          <span className="font-display text-sm font-semibold text-white">Staff Console</span>
        </div>

        <nav className="no-scrollbar flex-1 overflow-y-auto px-2 py-2">
          {sections.map((sec) => (
            <div key={sec.title} className="mb-2">
              <p className="px-3 pb-1 pt-2 text-[10px] font-bold uppercase tracking-[0.14em] text-white/40">{sec.title}</p>
              {(sec.items as typeof nav).map((n) => {
                const on = active(n.href, n.exact);
                return (
                  <Link
                    key={n.href}
                    href={n.href}
                    className={cn(
                      "flex items-center gap-2.5 border-l-[3px] px-3 py-1.5 text-[13px] transition",
                      on ? "border-zam-orange bg-white/10 font-semibold text-white" : "border-transparent text-white/70 hover:bg-white/5 hover:text-white"
                    )}
                  >
                    <n.icon size={16} className="shrink-0" />
                    <span className="flex-1 truncate">{n.label}</span>
                    {n.href === "/admin/members" && pendingMembers > 0 && (
                      <span className="grid h-4 min-w-[18px] place-items-center rounded-sm bg-zam-amber px-1 text-[10px] font-bold text-white">{pendingMembers}</span>
                    )}
                    {n.href === "/admin/support" && openTickets > 0 && (
                      <span className="grid h-4 min-w-[18px] place-items-center rounded-sm bg-zam-amber px-1 text-[10px] font-bold text-white">{openTickets}</span>
                    )}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="space-y-1 border-t border-white/10 p-3">
          <Link
            href="/dashboard"
            className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium text-white/60 transition hover:bg-white/5 hover:text-white"
          >
            <Smartphone size={18} /> Member App
          </Link>
          <button
            onClick={doLogout}
            className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium text-zam-red/90 transition hover:bg-zam-red/15 hover:text-zam-red"
          >
            <LogOut size={18} /> Log out
          </button>
          <p className="px-2 pt-2 text-[11px] text-white/35">ZAMCOPS Administration · 2026</p>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top bar */}
        <header className="sticky top-0 z-30 flex h-11 items-center gap-3 border-b border-[#d9dde3] bg-white px-4 lg:px-5">
          <button
            onClick={() => setOpen(true)}
            className="grid h-10 w-10 place-items-center rounded-xl border border-zam-line text-zam-ink lg:hidden"
            aria-label="Open menu"
          >
            <Menu size={20} />
          </button>

          <nav aria-label="Breadcrumb" className="hidden items-center gap-1.5 text-sm sm:flex">
            <Link href="/admin" className="font-medium text-zam-muted hover:text-zam-ink">
              Staff
            </Link>
            {isDetail && (
              <>
                <ChevronRight size={15} className="text-zam-muted/60" />
                <Link href={parent!.href} className="font-medium text-zam-muted hover:text-zam-ink">
                  {parent!.label}
                </Link>
              </>
            )}
            <ChevronRight size={15} className="text-zam-muted/60" />
            <span className="font-semibold text-zam-ink">{crumb}</span>
          </nav>

          <span className="font-display text-sm font-bold text-zam-ink sm:hidden">{crumb}</span>

          <div className="relative ml-auto" ref={menuRef}>
            <button
              onClick={() => setMenuOpen((o) => !o)}
              className="flex items-center gap-2.5 rounded-xl p-1 pr-2 hover:bg-zam-canvas"
            >
              <span className="grid h-9 w-9 place-items-center rounded-full brand-gradient-zam text-sm font-bold text-white">
                {initials(admin?.name)}
              </span>
              <span className="hidden flex-col items-start leading-tight sm:flex">
                <span className="text-sm font-semibold text-zam-ink">{admin?.name ?? "ZAMCOPS Staff"}</span>
                <span className="text-xs text-zam-muted">Administrator</span>
              </span>
            </button>
            {menuOpen && (
              <div className="absolute right-0 mt-2 w-56 rounded-2xl border border-zam-line bg-white p-2 shadow-[0_4px_16px_rgba(16,24,40,0.08)]">
                <div className="mb-1 border-b border-zam-line px-3 py-2.5">
                  <p className="text-sm font-semibold text-zam-ink">{admin?.name ?? "ZAMCOPS Staff"}</p>
                  <p className="text-xs text-zam-muted">{admin?.email ?? "Staff Console"}</p>
                </div>
                <Link
                  href="/dashboard"
                  className="flex h-10 w-full items-center gap-2.5 rounded-xl px-3 text-sm font-medium text-zam-ink hover:bg-zam-canvas"
                >
                  <UserRound size={16} className="text-zam-muted" /> Member App
                </Link>
                <button
                  onClick={doLogout}
                  className="flex h-10 w-full items-center gap-2.5 rounded-xl px-3 text-sm font-medium text-zam-red hover:bg-zam-red/10"
                >
                  <LogOut size={16} /> Sign out
                </button>
              </div>
            )}
          </div>
        </header>

        <main className="min-w-0 flex-1 overflow-x-hidden p-3 lg:p-4">
          {dataError && (
            <div role="alert" className="mb-4 flex items-center justify-between gap-3 rounded-xl bg-zam-red/10 px-4 py-3 text-sm text-zam-red">
              <span>Couldn&apos;t refresh the console data ({dataError}). What you see may be out of date.</span>
              <button onClick={() => reload()} className="shrink-0 font-semibold underline">
                Retry
              </button>
            </div>
          )}
          {children}
        </main>
      </div>
    </div>
  );
}

// Shared page header for admin pages: a WIPO-style strip with the page name in
// small capitals, an optional subtitle, and the page's actions on the right.
export function AdminHeader({
  title,
  subtitle,
  right,
}: {
  title: string;
  subtitle?: string;
  right?: React.ReactNode;
}) {
  return (
    <div className="mb-3 flex flex-col gap-2 border-b border-[#d9dde3] pb-2 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <h1 className="truncate text-[15px] font-bold uppercase tracking-wide text-[#1f4e79]">{title}</h1>
        {subtitle && <p className="mt-0.5 text-xs text-zam-muted">{subtitle}</p>}
      </div>
      {right && <div className="shrink-0">{right}</div>}
    </div>
  );
}
