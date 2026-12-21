"use client";
import Link from "next/link";
import type { ReactNode } from "react";

/** Standalone screens (sign-in, public checks): the logo, then one dark surface made of panels. Pass `.phone` sections as children. */
export function PublicFrame({ home = "/login", children }: { home?: string; children: ReactNode }) {
  return (
    <div className="pubpage" data-theme="dark">
      <div className="pubwrap">
        <Link href={home} className="auth-logo" aria-label="ZAMCOPS">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/brand/zamcops-wordmark.png" alt="ZAMCOPS" width={196} height={46} />
        </Link>
        <div className="phones">{children}</div>
      </div>
    </div>
  );
}
