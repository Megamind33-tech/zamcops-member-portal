"use client";
import Link from "next/link";
import { useApi } from "@/lib/hooks";

type Held = { status: string; works?: { counts: { all: number; problems: number } } };

/** The works ZAMCOPS already held for a member before the portal, once their record is linked. */
export function HeldWorks() {
  const n = useApi<Held>("/me/wipo/").data?.works?.counts;
  if (!n?.all) return null;
  return (
    <section className="next" aria-label="Works ZAMCOPS holds for you">
      <div>
        <h2>ZAMCOPS holds {n.all.toLocaleString()} {n.all === 1 ? "work" : "works"} for you</h2>
        <p>{n.problems > 0 ? `${n.problems.toLocaleString()} ${n.problems === 1 ? "has" : "have"} a problem to put right.` : "Check that nothing is missing."}</p>
      </div>
      <Link href="/wipo" className="btn">See my works</Link>
    </section>
  );
}
