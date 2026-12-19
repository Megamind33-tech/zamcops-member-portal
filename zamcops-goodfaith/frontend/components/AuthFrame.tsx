"use client";
import type { ReactNode } from "react";
import { useApi } from "@/lib/hooks";
import { kwacha } from "@/lib/format";
import type { Tariffs } from "@/lib/types";

export function AuthFrame({ title, children }: { title: string; children: ReactNode }) {
  const { data: t } = useApi<Tariffs>("/tariffs/");
  const m = t?.membership;
  return (
    <div className="auth">
      <aside className="auth-art">
        <div>
          <div className="serif" style={{ fontSize: 24, letterSpacing: ".05em" }}>ZAMCOPS</div>
          <div className="eyebrow" style={{ color: "var(--on-night-2)", marginTop: 4 }}>Zambia Copyright Protection Society</div>
          <h1>{title}</h1>
          <p className="long">Register as a composer, author or music publisher, and put your musical works on the record — with ownership stated clearly from the start.</p>
        </div>
        <ul>
          {m?.COMPOSER && <li>Composers and authors: {kwacha(m.COMPOSER.first)} to join, {kwacha(m.COMPOSER.renewal)} a year to renew</li>}
          {m?.PUBLISHER && <li>Music publishers: {kwacha(m.PUBLISHER.first)} to join, {kwacha(m.PUBLISHER.renewal)} a year to renew</li>}
          <li>Every payment gets a receipt; every approval a certificate</li>
        </ul>
      </aside>
      <section className="auth-form">{children}</section>
    </div>
  );
}
