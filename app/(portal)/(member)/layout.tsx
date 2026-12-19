"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { MailWarning } from "lucide-react";
import { useApp } from "@/lib/store";
import { MemberSidebar } from "@/components/member/MemberSidebar";
import { MemberTopbar } from "@/components/member/MemberTopbar";
import { MemberBottomBar } from "@/components/member/MemberBottomBar";
import { InstallAppBanner } from "@/components/member/InstallApp";
import { RenewalBanner } from "@/components/member/RenewalBanner";

const titles: Record<string, string> = {
  "/dashboard": "Dashboard",
  "/application": "Membership Application",
  "/renewal": "Membership renewal",
  "/documents": "Documents",
  "/works": "My catalogue",
  "/submit": "Register a work",
  "/uploads": "Files",
  "/royalties": "Royalties",
  "/statements": "Statements",
  "/notifications": "Notifications",
  "/profile": "Profile",
  "/support": "Support",
  "/settings": "Settings",
};

export default function MemberLayout({ children }: { children: React.ReactNode }) {
  const { ready, currentMember } = useApp();
  const router = useRouter();
  const pathname = usePathname();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  useEffect(() => {
    if (ready && !currentMember) router.replace("/login");
  }, [ready, currentMember, router]);

  // Close the drawer on navigation.
  useEffect(() => {
    setSidebarOpen(false);
  }, [pathname]);

  if (!ready || !currentMember) {
    return (
      <div className="grid min-h-[100dvh] place-items-center bg-zam-canvas">
        <span className="h-7 w-7 animate-spin rounded-full border-2 border-zam-line border-t-zam-orange" />
      </div>
    );
  }

  const base = "/" + (pathname.split("/")[1] || "");
  const breadcrumb = titles[base] || "Dashboard";

  return (
    <div className="flex min-h-[100dvh] bg-zam-canvas">
      <MemberSidebar open={sidebarOpen} onClose={() => setSidebarOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <MemberTopbar breadcrumb={breadcrumb} onMenu={() => setSidebarOpen(true)} />
        {!currentMember.emailVerified && (
          <div className="mx-auto mt-4 w-full max-w-[1400px] px-4 lg:px-8">
            <Link
              href="/verify-email"
              className="flex items-center gap-3 rounded-2xl border border-zam-amber/40 bg-zam-amber/10 px-4 py-3 text-sm text-zam-ink transition hover:bg-zam-amber/15"
            >
              <MailWarning size={17} className="shrink-0 text-zam-amber" />
              <span>
                <strong>Verify your email address</strong> to submit your membership application — tap here to enter
                the code we sent to {currentMember.email}.
              </span>
            </Link>
          </div>
        )}
        <RenewalBanner status={currentMember.membershipStatus} />
        <InstallAppBanner />
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 pb-24 pt-6 lg:px-8 lg:pb-10">{children}</main>
        <MemberBottomBar />
      </div>
    </div>
  );
}

// Reusable member page header (ported from the reference).
export function PageHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <h1 className="font-display text-[1.75rem] font-semibold tracking-tight text-zam-ink sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-zam-muted">{subtitle}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
