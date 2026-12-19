import { prisma } from "@/lib/db";
import { requireAdmin } from "@/lib/auth";
import { json, bad } from "@/lib/server";
import { memberDTO } from "@/lib/serialize";
import { notifyMember } from "@/lib/notify";
import { getRenewalSettings } from "@/lib/renewal";
import { addMonths } from "@/lib/renewalShared";
import { logAudit } from "@/lib/audit";

export const runtime = "nodejs";

const STATUSES = ["Pending", "Active", "Suspended", "Lapsed", "Rejected"];

// Member-facing notification copy per membership decision.
const NOTICE: Record<string, { title: string; body: string; type: string }> = {
  Active: {
    title: "Membership approved",
    body: "Welcome aboard — your ZAMCOPS membership has been approved and is now active.",
    type: "success",
  },
  Rejected: {
    title: "Membership application declined",
    body: "Your ZAMCOPS membership application was not approved. Please contact support for details.",
    type: "warning",
  },
  Suspended: {
    title: "Membership suspended",
    body: "Your ZAMCOPS membership has been suspended. Please contact support.",
    type: "warning",
  },
  Lapsed: {
    title: "Membership lapsed",
    body: "Your ZAMCOPS membership has lapsed. Renew to restore full access.",
    type: "warning",
  },
};

// Admin sets a member's membership status (approve / reject / suspend / etc.)
// and notifies the member of the decision.
export async function PATCH(req: Request) {
  const session = await requireAdmin();
  if (!session) return bad("Not authorized.", 401);

  const b = await req.json().catch(() => null);
  if (!b) return bad("Invalid request body.");
  const { id, status } = b;

  // Staff vouch for a member's email when the code never reached them (an
  // inbox that doesn't receive it, no email provider set up yet). Without this a
  // member whose code is lost can never submit their application.
  if (id && b.verifyEmail === true) {
    const member = await prisma.member.update({
      where: { id },
      data: { emailVerifiedAt: new Date(), otpHash: "", otpExpiresAt: null, otpAttempts: 0 },
    });
    await logAudit(session.sub, "member.verify-email", {
      targetType: "Member",
      targetId: id,
      summary: `Email confirmed by staff for ${member.fullName} (${member.memberNumber})`,
    });
    return json({ member: memberDTO(member) });
  }

  // Staff correct a member's "paid up until" date — for members who pre-date
  // renewals, or whose payment was taken at the office. Empty clears it.
  if (id && "expiresAt" in b) {
    let when: Date | null = null;
    if (b.expiresAt) {
      when = new Date(`${String(b.expiresAt).slice(0, 10)}T23:59:59.000Z`);
      if (Number.isNaN(when.getTime())) return bad("Enter a valid date.");
    }
    const m = await prisma.member.update({ where: { id }, data: { membershipExpiresAt: when, renewalRemindedAt: null } });
    await logAudit(session.sub, "member.expiry", {
      targetType: "Member",
      targetId: id,
      summary: `Paid-up date for ${m.fullName} (${m.memberNumber}) set to ${when ? when.toISOString().slice(0, 10) : "none"}`,
    });
    return json({ member: memberDTO(m) });
  }

  if (!id || !STATUSES.includes(status)) return bad("Invalid member status payload.");

  // Making a member Active starts (or restarts) their year when none is running —
  // otherwise a reactivated lapsed member would lapse again on the next sweep.
  const before = await prisma.member.findUnique({ where: { id }, select: { membershipExpiresAt: true } });
  const data: { membershipStatus: string; membershipExpiresAt?: Date } = { membershipStatus: status };
  if (status === "Active" && (!before?.membershipExpiresAt || before.membershipExpiresAt.getTime() < Date.now())) {
    data.membershipExpiresAt = addMonths(new Date(), (await getRenewalSettings()).termMonths);
  }
  const member = await prisma.member.update({ where: { id }, data });

  const notice = NOTICE[status];
  if (notice) {
    await notifyMember(id, {
      title: notice.title,
      body: notice.body,
      type: notice.type as "success" | "warning",
      href: "/application",
    });
  }

  await logAudit(session.sub, "member.status", {
    targetType: "Member",
    targetId: id,
    summary: `${member.fullName} (${member.memberNumber}) → ${status}`,
  });

  return json({ member: memberDTO(member) });
}
