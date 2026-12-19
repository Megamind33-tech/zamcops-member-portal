"use client";
import type { ReactNode } from "react";
import { useSession } from "@/lib/session";
import { Empty, LinkBtn, Loading } from "./ui";

/** Works, rights and ISWC need an approved membership — say so plainly instead of showing errors. */
export function NeedsActive({ children }: { children: ReactNode }) {
  const { member } = useSession();
  if (!member) return <Loading />;
  if (member.status !== "ACTIVE")
    return (
      <Empty title="Available once you are an approved member" action={<LinkBtn href="/membership" kind="copper">Go to My Membership</LinkBtn>}>
        {member.status === "SUBMITTED" ? "ZAMCOPS is reviewing your application." : "Finish your application and pay the registration fee to start registering works."}
      </Empty>
    );
  return <>{children}</>;
}
