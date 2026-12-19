import { prisma } from "@/lib/db";
import { getSetting } from "@/lib/settings";
import { notifyMember } from "@/lib/notify";
import { RENEWAL_DEFAULTS, renewalState, type RenewalSettings } from "@/lib/renewalShared";

export const getRenewalSettings = (): Promise<RenewalSettings> => getSetting("renewal", { ...RENEWAL_DEFAULTS });

const REMIND_EVERY_MS = 14 * 24 * 60 * 60 * 1000;

/**
 * Moves members whose year (plus grace) has run out to "Lapsed", and tells them.
 *
 * There is no scheduler in this deployment, so this runs whenever someone looks —
 * staff opening the console, or a member opening the portal — and only ever
 * touches Active members with a recorded expiry. Idempotent: lapsed members are
 * not selected again.
 */
export async function sweepLapsed(memberId?: string): Promise<number> {
  const settings = await getRenewalSettings();
  const cutoff = new Date(Date.now() - settings.graceDays * 24 * 60 * 60 * 1000);
  const due = await prisma.member.findMany({
    where: { membershipStatus: "Active", membershipExpiresAt: { lt: cutoff }, ...(memberId ? { id: memberId } : {}) },
    select: { id: true },
  });
  if (!due.length) return 0;
  await prisma.member.updateMany({
    where: { id: { in: due.map((m) => m.id) }, membershipStatus: "Active" },
    data: { membershipStatus: "Lapsed" },
  });
  await Promise.all(
    due.map((m) =>
      notifyMember(m.id, {
        title: "Membership lapsed",
        body: "Your annual ZAMCOPS membership has lapsed. Renew to restore full access.",
        type: "action",
        href: "/renewal",
      }),
    ),
  );
  return due.length;
}

/** Nudges a member whose renewal is due or overdue — at most once a fortnight. */
export async function remindIfDue(memberId: string): Promise<void> {
  const m = await prisma.member.findUnique({
    where: { id: memberId },
    select: { membershipStatus: true, membershipExpiresAt: true, renewalRemindedAt: true },
  });
  if (!m) return;
  const settings = await getRenewalSettings();
  const st = renewalState(m, settings);
  if (st.phase !== "due" && st.phase !== "grace") return;
  if (m.renewalRemindedAt && Date.now() - m.renewalRemindedAt.getTime() < REMIND_EVERY_MS) return;

  const when = st.expiresAt!.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  await prisma.member.update({ where: { id: memberId }, data: { renewalRemindedAt: new Date() } });
  await notifyMember(memberId, {
    title: st.phase === "due" ? "Membership renewal due" : "Membership renewal overdue",
    body:
      st.phase === "due"
        ? `Your annual membership runs until ${when}. Renew now to stay active without a break.`
        : `Your annual membership ended on ${when}. Renew within ${settings.graceDays} days to keep your membership active.`,
    type: "action",
    href: "/renewal",
  });
}
