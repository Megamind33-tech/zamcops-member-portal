import { prisma } from "@/lib/db";
import { requireMember } from "@/lib/auth";
import { json, bad } from "@/lib/server";
import { renewalDTO } from "@/lib/serialize";
import { notifyMember } from "@/lib/notify";
import { linkUploads } from "@/lib/uploadLinks";
import { rateLimit } from "@/lib/rateLimit";
import { getRenewalSettings, remindIfDue, sweepLapsed } from "@/lib/renewal";
import { PAYMENT_METHODS, renewalState } from "@/lib/renewalShared";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// The member's renewal standing, what to pay, and their renewal history.
export async function GET() {
  const session = await requireMember();
  if (!session) return bad("Not authenticated.", 401);

  await sweepLapsed(session.sub).catch((e) => console.error("[renewal] sweep failed:", e));
  await remindIfDue(session.sub).catch((e) => console.error("[renewal] reminder failed:", e));

  const [member, settings, renewals] = await Promise.all([
    prisma.member.findUnique({
      where: { id: session.sub },
      select: { membershipStatus: true, membershipExpiresAt: true },
    }),
    getRenewalSettings(),
    prisma.membershipRenewal.findMany({ where: { ownerId: session.sub }, orderBy: { submittedAt: "desc" } }),
  ]);
  if (!member) return bad("Not authenticated.", 401);

  const st = renewalState(member, settings);
  const pending = renewals.some((r) => r.status === "Submitted");
  return json({
    status: member.membershipStatus,
    phase: st.phase,
    expiresAt: st.expiresAt?.toISOString(),
    daysLeft: st.daysLeft,
    canRenew: st.canRenew && !pending,
    awaitingReview: pending,
    settings: {
      termMonths: settings.termMonths,
      feeAmount: settings.feeAmount,
      currency: settings.currency,
      graceDays: settings.graceDays,
      paymentInstructions: settings.paymentInstructions,
    },
    renewals: renewals.map(renewalDTO),
  });
}

// Lodges a renewal for staff to confirm. The member has paid ZAMCOPS outside the
// portal; this carries the reference (and proof) staff check it against.
export async function POST(req: Request) {
  const session = await requireMember();
  if (!session) return bad("Not authenticated.", 401);
  if (!rateLimit(`renewal:${session.sub}`, 10, 60 * 60_000)) return bad("Too many attempts — please try again later.", 429);

  const b = await req.json().catch(() => null);
  if (!b) return bad("Invalid request body.");

  const method = String(b.method ?? "");
  if (!(PAYMENT_METHODS as readonly string[]).includes(method)) return bad("Choose how you paid.");
  const reference = String(b.reference ?? "").trim().slice(0, 120);
  if (!reference) return bad("Enter the payment reference or receipt number so staff can find your payment.");

  const [member, settings, open] = await Promise.all([
    prisma.member.findUnique({
      where: { id: session.sub },
      select: { membershipStatus: true, membershipExpiresAt: true, fullName: true },
    }),
    getRenewalSettings(),
    prisma.membershipRenewal.findFirst({ where: { ownerId: session.sub, status: "Submitted" }, select: { id: true } }),
  ]);
  if (!member) return bad("Not authenticated.", 401);
  if (open) return bad("Your renewal is already with ZAMCOPS for confirmation.", 409);

  const st = renewalState(member, settings);
  if (!st.canRenew) {
    if (member.membershipStatus === "Suspended") return bad("Your membership is suspended — please contact ZAMCOPS.", 403);
    if (st.phase === "current") return bad("Your membership is paid up. You can renew once it is within the reminder period.", 409);
    return bad("Renewal is only open to active or lapsed members.", 403);
  }

  const amount = Number(b.amount);
  const renewal = await prisma.membershipRenewal.create({
    data: {
      ownerId: session.sub,
      amount: Number.isFinite(amount) && amount > 0 ? amount : settings.feeAmount,
      currency: settings.currency,
      method,
      reference,
      note: String(b.note ?? "").trim().slice(0, 1000),
    },
  });
  await linkUploads(session.sub, "renewal", renewal.id, [{ id: b.proofUploadId, slot: "proof" }]);

  await notifyMember(session.sub, {
    title: "Renewal received",
    body: "ZAMCOPS will confirm your payment and extend your membership. You'll be notified here.",
    type: "info",
    href: "/renewal",
  });
  return json({ renewal: renewalDTO(renewal) }, 201);
}
