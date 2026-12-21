"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { useApi } from "@/lib/hooks";
import { kwacha } from "@/lib/format";
import type { Tariffs } from "@/lib/types";

/** Sign-in and registration, laid out like Handhold's: the form on the left, a live-music photo on the right with what membership gives you. */
export function AuthFrame({ title, kicker = "Zambia Copyright Protection Society", blurb, facts = true, home = "/login", children }: {
  title: string; kicker?: string; blurb?: string; facts?: boolean; home?: string; children: ReactNode;
}) {
  const { data: t } = useApi<Tariffs>("/tariffs/");
  const m = t?.membership;
  return (
    <div className="hauth">
      <div className="hauth-left">
        <Link href={home} className="hauth-logo" aria-label="ZAMCOPS">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/brand/zamcops-wordmark.png" alt="ZAMCOPS" width={153} height={36} />
        </Link>
        <div className="hauth-form">{children}</div>
      </div>
      <aside className="hauth-art photo" aria-label="About ZAMCOPS">
        <div className="hauth-card">
          <div className="k">{kicker}</div>
          <h2>{title}</h2>
          {blurb && <p style={{ margin: "0 0 12px", fontSize: 14, color: "#3f3f46" }}>{blurb}</p>}
          {facts && (
            <ul>
              {m?.COMPOSER && <li>Composers and authors: {kwacha(m.COMPOSER.first)} to join, {kwacha(m.COMPOSER.renewal)} a year to renew</li>}
              {m?.PUBLISHER && <li>Music publishers: {kwacha(m.PUBLISHER.first)} to join, {kwacha(m.PUBLISHER.renewal)} a year to renew</li>}
              <li>Every payment gets a receipt; every approval a certificate</li>
            </ul>
          )}
        </div>
        <small className="photo-credit">Photo: Andrew Itaga / Unsplash</small>
      </aside>
    </div>
  );
}
