import Link from "next/link";
import type { ReactNode } from "react";

/** Standalone screens (public checks, test payment, staff 2FA): the public top nav, then one column of sections. `wide` leaves the layout to the page. */
export function PublicFrame({ home = "/", nav = true, wide, children }: { home?: string; nav?: boolean; wide?: boolean; children: ReactNode }) {
  return (
    <div className="pubpage">
      <header className="pubnav">
        <Link href={home} className="pub-brand" aria-label="ZAMCOPS Member Portal">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/brand/zamcops-wordmark.png" alt="ZAMCOPS" width={153} height={36} />
          <span>Member Portal</span>
        </Link>
        {nav && (
          <nav aria-label="Account">
            <Link href="/login">Sign in</Link>
            <Link href="/register" className="btn">Join ZAMCOPS</Link>
          </nav>
        )}
      </header>
      {wide ? children : <div className="pubwrap"><div className="page">{children}</div></div>}
    </div>
  );
}
