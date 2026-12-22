"use client";
import type { ReactNode } from "react";
import { useSession } from "@/lib/session";
import { canRegister, lockState } from "./Shell";
import { Empty, LinkBtn, Loading } from "./ui";

/** Works, rights and ISWC need a paid registration — say so plainly instead of showing errors. */
export function NeedsActive({ children }: { children: ReactNode }) {
  const { member } = useSession();
  if (!member) return <Loading />;
  if (!canRegister(member) && lockState(member) !== "expired")
    return (
      <Empty title="Available once your fee is paid" action={<LinkBtn href="/membership" kind="copper">Go to My Membership</LinkBtn>}>
        {member.fee_paid_at ? "Your fee is paid. ZAMCOPS will now activate your account and your works." : "Finish your application and pay the registration fee to start registering works."}
      </Empty>
    );
  return <>{children}</>;
}
