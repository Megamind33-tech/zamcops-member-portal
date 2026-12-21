import Link from "next/link";
import type { ReactNode } from "react";

/** Standalone screens (public checks, test payment, staff 2FA): a Handhold-style top nav, then one column of sections. `wide` leaves the layout to the page. */
export function PublicFrame({ home = "/", nav = true, wide, children }: { home?: string; nav?: boolean; wide?: boolean; children: ReactNode }) {
  return (
    <div className="pubpage">
      <header className="pubnav">
        <Link href={home} aria-label="ZAMCOPS">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/brand/zamcops-wordmark.png" alt="ZAMCOPS" width={136} height={32} />
        </Link>
        {nav && (
          <nav aria-label="Account">
            <Link href="/login">Sign in</Link>
            <Link href="/register" className="btn">Join ZAMCOPS</Link>
          </nav>
        )}
      </header>
      {wide ? children : <div className="pubwrap"><div className="phones">{children}</div></div>}
    </div>
  );
}
