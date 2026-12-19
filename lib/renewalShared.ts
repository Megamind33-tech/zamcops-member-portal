// Annual membership renewal — the rules, with no database in them so the portal,
// the staff console and the server all read a member's standing the same way.

export interface RenewalSettings {
  termMonths: number; // length of one renewal; ZAMCOPS membership is annual
  feeAmount: number; // 0 = not set; members are then told the fee is as advised by ZAMCOPS
  currency: string;
  reminderDays: number; // start reminding this long before expiry
  graceDays: number; // how long after expiry a member stays Active before lapsing
  paymentInstructions: string; // where and how to pay — shown to members, written by staff
}

export const RENEWAL_DEFAULTS: RenewalSettings = {
  termMonths: 12,
  feeAmount: 0,
  currency: "ZMW",
  reminderDays: 60,
  graceDays: 30,
  paymentInstructions: "",
};

export const PAYMENT_METHODS = ["Mobile money", "Bank deposit", "Paid at ZAMCOPS office"] as const;

export type RenewalPhase =
  | "not-applicable" // Pending / Rejected / Suspended: renewal is not the issue
  | "untracked" // Active, but no expiry on record yet
  | "current" // paid up, nothing to do yet
  | "due" // inside the reminder window
  | "grace" // expired, still Active while the grace period runs
  | "lapsed";

export interface RenewalState {
  phase: RenewalPhase;
  expiresAt?: Date;
  daysLeft?: number; // negative once expired
  canRenew: boolean;
}

const DAY = 24 * 60 * 60 * 1000;

/** Adds calendar months, clamping the day (31 Jan + 1 month = 28/29 Feb). */
export function addMonths(d: Date, months: number): Date {
  const out = new Date(d.getTime());
  const day = out.getUTCDate();
  out.setUTCDate(1);
  out.setUTCMonth(out.getUTCMonth() + months);
  const last = new Date(Date.UTC(out.getUTCFullYear(), out.getUTCMonth() + 1, 0)).getUTCDate();
  out.setUTCDate(Math.min(day, last));
  return out;
}

export function renewalState(
  member: { membershipStatus: string; membershipExpiresAt?: Date | string | null },
  settings: RenewalSettings,
  now = new Date(),
): RenewalState {
  const status = member.membershipStatus;
  const expiresAt = member.membershipExpiresAt ? new Date(member.membershipExpiresAt) : undefined;
  if (status !== "Active" && status !== "Lapsed") return { phase: "not-applicable", expiresAt, canRenew: false };

  const daysLeft = expiresAt ? Math.ceil((expiresAt.getTime() - now.getTime()) / DAY) : undefined;

  if (status === "Lapsed") return { phase: "lapsed", expiresAt, daysLeft, canRenew: true };
  if (!expiresAt || daysLeft === undefined) return { phase: "untracked", canRenew: true };
  if (daysLeft > settings.reminderDays) return { phase: "current", expiresAt, daysLeft, canRenew: false };
  if (daysLeft > 0) return { phase: "due", expiresAt, daysLeft, canRenew: true };
  if (-daysLeft <= settings.graceDays) return { phase: "grace", expiresAt, daysLeft, canRenew: true };
  return { phase: "lapsed", expiresAt, daysLeft, canRenew: true };
}

/**
 * The end of the year a renewal buys. A member who pays on time, or inside the
 * grace period, continues from their old expiry so nobody loses days by paying
 * early; one who has been lapsed longer starts afresh from the day they pay.
 */
export function nextExpiry(
  current: Date | null | undefined,
  settings: RenewalSettings,
  now = new Date(),
): { start: Date; end: Date } {
  const continuing = !!current && current.getTime() > now.getTime() - settings.graceDays * DAY;
  const start = continuing ? (current as Date) : now;
  return { start, end: addMonths(start, settings.termMonths) };
}
