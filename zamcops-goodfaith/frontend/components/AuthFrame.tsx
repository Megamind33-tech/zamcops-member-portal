"use client";
import type { ReactNode } from "react";
import { PublicFrame } from "@/components/PublicFrame";
import { useApi } from "@/lib/hooks";
import { kwacha } from "@/lib/format";
import type { Tariffs } from "@/lib/types";

/** Sign-in / registration frame: a green hero panel on top, the form as the second panel of the same surface. */
export function AuthFrame({ title, kicker = "Zambia Copyright Protection Society", blurb, facts = true, home = "/login", children }: {
  title: string; kicker?: string; blurb?: string; facts?: boolean; home?: string; children: ReactNode;
}) {
  const { data: t } = useApi<Tariffs>("/tariffs/");
  const m = t?.membership;
  return (
    <PublicFrame home={home}>
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>{kicker}</b></div>
          <div className="fig">{title}</div>
          <div className="s">{blurb ?? "Register as a composer, author or music publisher, and put your musical works on the record, with ownership stated clearly from the start."}</div>
          {facts && (
            <ul>
              {m?.COMPOSER && <li>Composers and authors: {kwacha(m.COMPOSER.first)} to join, {kwacha(m.COMPOSER.renewal)} a year to renew</li>}
              {m?.PUBLISHER && <li>Music publishers: {kwacha(m.PUBLISHER.first)} to join, {kwacha(m.PUBLISHER.renewal)} a year to renew</li>}
              <li>Every payment gets a receipt; every approval a certificate</li>
            </ul>
          )}
        </div>
      </section>
      <section className="phone">{children}</section>
    </PublicFrame>
  );
}
