"use client";
import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";
import { useApi } from "@/lib/hooks";
import { kwacha } from "@/lib/format";
import type { Tariffs } from "@/lib/types";

/** Sign-in and registration, the form on the left; on the right the brand field with a record and what membership costs. */
export function AuthFrame({ title, kicker = "Zambian Music Copyright Protection Society", blurb, facts = true, home = "/", children }: {
  title: string; kicker?: string; blurb?: string; facts?: boolean; home?: string; children: ReactNode;
}) {
  const { data: t } = useApi<Tariffs>("/tariffs/");
  const m = t?.membership;
  return (
    <div className="auth">
      <div className="auth-left">
        <Link href={home} className="auth-logo" aria-label="ZAMCOPS">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/brand/zamcops-wordmark.png" alt="ZAMCOPS" width={153} height={36} />
        </Link>
        <div className="auth-form">{children}</div>
      </div>
      <aside className="auth-art" aria-label="About ZAMCOPS">
        <div className="auth-disc" aria-hidden><div className="disc"><Image src="/photos/drummer.jpg" alt="" fill sizes="(max-width: 960px) 1px, 60vw" /></div></div>
        <div className="auth-card">
          <p>{kicker}</p>
          <h2>{title}</h2>
          {blurb && <p>{blurb}</p>}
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
