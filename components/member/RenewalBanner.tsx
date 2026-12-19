"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { CalendarClock } from "lucide-react";

type Standing = { phase: string; daysLeft?: number; awaitingReview?: boolean };

// A strip across the portal when the member's year is running out, or has run
// out. Hidden for everyone who is paid up, and once a renewal is with staff.
export function RenewalBanner({ status }: { status?: string }) {
  const [s, setS] = useState<Standing | null>(null);

  useEffect(() => {
    if (status !== "Active" && status !== "Lapsed") return;
    let live = true;
    fetch("/api/member/renewal", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => live && d && setS(d))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [status]);

  if (!s || s.awaitingReview || !["due", "grace", "lapsed"].includes(s.phase)) return null;

  const days = Math.abs(s.daysLeft ?? 0);
  const text =
    s.phase === "due"
      ? `Your annual membership ends in ${days} day${days === 1 ? "" : "s"}.`
      : s.phase === "grace"
        ? "Your annual membership has ended — renew now to keep it active."
        : "Your membership has lapsed — renew to restore full access.";

  return (
    <div className="mx-auto mt-4 w-full max-w-[1400px] px-4 lg:px-8">
      <Link
        href="/renewal"
        className="flex items-center gap-3 rounded-2xl border border-zam-orange/40 bg-zam-orange-soft/60 px-4 py-3 text-sm text-zam-ink transition hover:bg-zam-orange-soft"
      >
        <CalendarClock size={17} className="shrink-0 text-zam-orange" />
        <span>
          <strong>{text}</strong> Tap to renew.
        </span>
      </Link>
    </div>
  );
}
