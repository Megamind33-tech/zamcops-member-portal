import { prisma } from "@/lib/db";
import { requireAdmin } from "@/lib/auth";
import { json, bad } from "@/lib/server";
import { renewalDTO } from "@/lib/serialize";
import { notifyMember } from "@/lib/notify";
import { logAudit } from "@/lib/audit";
import { putSetting } from "@/lib/settings";
import { getRenewalSettings, sweepLapsed } from "@/lib/renewal";
import { RENEWAL_DEFAULTS, nextExpiry, renewalState } from "@/lib/renewalShared";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const fmt = (d: Date) => d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

// Renewals awaiting confirmation (and recent decisions), the settings, and every
// member whose year is running out or has run out.
export async function GET() {
  const session = await requireAdmin();
  if (!session) return bad("Not authorized.", 401);

  await sweepLapsed().catch((e) => console.error("[renewal] sweep failed:", e));
  const settings = await getRenewalSettings();

  const renewals = await prisma.membershipRenewal.findMany({
    orderBy: { submittedAt: "desc" },
    take: 200,
    include: { owner: { select: { id: true, fullName: true, memberNumber: true, phone: true, membershipStatus: true, membershipExpiresAt: true } } },
  });
  const proofs = await prisma.uploadFile.findMany({
    where: { subjectType: "renewal", slot: "proof", subjectId: { in: renewals.map((r) => r.id) } },
    select: { id: true, subjectId: true, fileName: true },
  });
  const proofFor = new Map(proofs.map((p) => [p.subjectId, p]));

  const members = await prisma.member.findMany({
    where: { membershipStatus: { in: ["Active", "Lapsed"] } },
    select: { id: true, fullName: true, memberNumber: true, phone: true, membershipStatus: true, membershipExpiresAt: true },
  });
  const watch = members
    .map((m) => ({ m, st: renewalState(m, settings) }))
    .filter(({ st }) => st.phase === "due" || st.phase === "grace" || st.phase === "lapsed")
    .sort((a, b) => (a.st.daysLeft ?? -1e9) - (b.st.daysLeft ?? -1e9))
    .map(({ m, st }) => ({
      id: m.id,
      fullName: m.fullName,
      memberNumber: m.memberNumber,
      phone: m.phone,
      status: m.membershipStatus,
      phase: st.phase,
      expiresAt: st.expiresAt?.toISOString(),
      daysLeft: st.daysLeft,
    }));

  return json({
    settings,
    untracked: members.filter((m) => !m.membershipExpiresAt && m.membershipStatus === "Active").length,
    watch,
    renewals: renewals.map((r) => ({
      ...renewalDTO(r),
      member: {
        id: r.owner.id,
        fullName: r.owner.fullName,
        memberNumber: r.owner.memberNumber,
        phone: r.owner.phone,
        status: r.owner.membershipStatus,
        expiresAt: r.owner.membershipExpiresAt?.toISOString(),
      },
      proof: proofFor.get(r.id) ? { id: proofFor.get(r.id)!.id, fileName: proofFor.get(r.id)!.fileName } : undefined,
    })),
  });
}

// Confirm or reject a renewal.
export async function PATCH(req: Request) {
  const session = await requireAdmin();
  if (!session) return bad("Not authorized.", 401);

  const b = await req.json().catch(() => null);
  if (!b?.id) return bad("A renewal id is required.");
  if (b.status !== "Approved" && b.status !== "Rejected") return bad("Invalid decision.");
  const reason = String(b.reason ?? "").trim().slice(0, 500);
  if (b.status === "Rejected" && !reason) return bad("Give the member a reason so they can put it right.");

  const renewal = await prisma.membershipRenewal.findUnique({ where: { id: b.id }, include: { owner: true } });
  if (!renewal) return bad("Renewal not found.", 404);
  if (renewal.status !== "Submitted") return bad(`This renewal was already ${renewal.status.toLowerCase()}.`, 409);

  if (b.status === "Rejected") {
    await prisma.membershipRenewal.update({
      where: { id: renewal.id },
      data: { status: "Rejected", rejectionReason: reason, decidedAt: new Date(), decidedBy: session.sub },
    });
    await notifyMember(renewal.ownerId, {
      title: "Renewal not confirmed",
      body: `ZAMCOPS could not confirm your renewal payment: ${reason}`,
      type: "warning",
      href: "/renewal",
    });
    await logAudit(session.sub, "renewal.reject", {
      targetType: "Member",
      targetId: renewal.ownerId,
      summary: `Renewal rejected for ${renewal.owner.fullName} (${renewal.owner.memberNumber}): ${reason}`,
    });
    return json({ ok: true });
  }

  const settings = await getRenewalSettings();
  const { start, end } = nextExpiry(renewal.owner.membershipExpiresAt, settings);
  // Only a Lapsed member becomes Active again — never revive a Suspended or Rejected one.
  const reactivate = renewal.owner.membershipStatus === "Lapsed";
  await prisma.$transaction([
    prisma.membershipRenewal.update({
      where: { id: renewal.id },
      data: { status: "Approved", periodStart: start, periodEnd: end, decidedAt: new Date(), decidedBy: session.sub },
    }),
    prisma.member.update({
      where: { id: renewal.ownerId },
      data: { membershipExpiresAt: end, renewalRemindedAt: null, ...(reactivate ? { membershipStatus: "Active" } : {}) },
    }),
  ]);
  await notifyMember(renewal.ownerId, {
    title: "Membership renewed",
    body: `Thank you — your ZAMCOPS membership is paid up until ${fmt(end)}.`,
    type: "success",
    href: "/renewal",
  });
  await logAudit(session.sub, "renewal.approve", {
    targetType: "Member",
    targetId: renewal.ownerId,
    summary: `Renewal approved for ${renewal.owner.fullName} (${renewal.owner.memberNumber}) until ${fmt(end)}`,
  });
  return json({ ok: true, periodEnd: end.toISOString() });
}

// Save the renewal settings (fee, term, reminder and grace windows, how to pay).
export async function PUT(req: Request) {
  const session = await requireAdmin();
  if (!session) return bad("Not authorized.", 401);
  const b = await req.json().catch(() => null);
  if (!b) return bad("Invalid request body.");

  const num = (v: unknown, fallback: number, min: number, max: number) => {
    const n = Number(v);
    return Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : fallback;
  };
  const next = {
    termMonths: Math.round(num(b.termMonths, RENEWAL_DEFAULTS.termMonths, 1, 60)),
    feeAmount: num(b.feeAmount, 0, 0, 10_000_000),
    currency: String(b.currency ?? RENEWAL_DEFAULTS.currency).trim().slice(0, 6) || RENEWAL_DEFAULTS.currency,
    reminderDays: Math.round(num(b.reminderDays, RENEWAL_DEFAULTS.reminderDays, 0, 365)),
    graceDays: Math.round(num(b.graceDays, RENEWAL_DEFAULTS.graceDays, 0, 365)),
    paymentInstructions: String(b.paymentInstructions ?? "").slice(0, 2000),
  };
  await putSetting("renewal", next);
  await logAudit(session.sub, "renewal.settings", { targetType: "Setting", targetId: "renewal", summary: "Renewal settings updated" });
  return json({ settings: next });
}
