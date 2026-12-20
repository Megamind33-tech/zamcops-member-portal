"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { useApi } from "@/lib/hooks";
import { kwacha } from "@/lib/format";
import type { Tariffs } from "@/lib/types";

/** Sign-in / registration frame: the form on a dark panel, a stage-light scene beside it. Always dark. */
export function AuthFrame({ title, kicker = "Zambia Copyright Protection Society", blurb, facts = true, home = "/login", children }: {
  title: string; kicker?: string; blurb?: string; facts?: boolean; home?: string; children: ReactNode;
}) {
  const { data: t } = useApi<Tariffs>("/tariffs/");
  const m = t?.membership;
  return (
    <div className="auth" data-theme="dark">
      <section className="auth-panel">
        <div className="auth-form">
          <Link href={home} className="auth-logo" aria-label="ZAMCOPS">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/brand/zamcops-wordmark.png" alt="ZAMCOPS" width={196} height={46} />
          </Link>
          {children}
        </div>
      </section>
      <aside className="auth-stage">
        <span className="beam b1" /><span className="beam b2" /><span className="beam b3" /><span className="beam b4" /><span className="beam b5" />
        <span className="lamp l1" /><span className="lamp l2" /><span className="lamp l3" /><span className="lamp red" />
        <svg className="stage-rings" viewBox="0 0 400 400" fill="none" stroke="currentColor" aria-hidden="true">
          {[40, 70, 100, 130, 160, 190].map((r, i) => <circle key={r} cx="200" cy="200" r={r} strokeWidth={i % 2 ? 0.6 : 1.1} />)}
        </svg>
        <div className="stage-copy">
          <div className="eyebrow">{kicker}</div>
          <h1>{title}</h1>
          <p>{blurb ?? "Register as a composer, author or music publisher, and put your musical works on the record, with ownership stated clearly from the start."}</p>
          {facts && (
            <ul>
              {m?.COMPOSER && <li>Composers and authors: {kwacha(m.COMPOSER.first)} to join, {kwacha(m.COMPOSER.renewal)} a year to renew</li>}
              {m?.PUBLISHER && <li>Music publishers: {kwacha(m.PUBLISHER.first)} to join, {kwacha(m.PUBLISHER.renewal)} a year to renew</li>}
              <li>Every payment gets a receipt; every approval a certificate</li>
            </ul>
          )}
        </div>
      </aside>
    </div>
  );
}
