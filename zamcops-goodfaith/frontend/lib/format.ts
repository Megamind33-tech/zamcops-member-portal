export const kwacha = (v: string | number, currency = "ZMW") =>
  `${Number(v) < 0 ? "-" : ""}${currency === "ZMW" ? "K" : currency + " "}${Math.abs(Number(v)).toLocaleString("en-ZM", { minimumFractionDigits: Number(v) % 1 ? 2 : 0, maximumFractionDigits: 2 })}`;
export const date = (v?: string | null) => (v ? new Date(v).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—");
export const dateTime = (v?: string | null) => (v ? new Date(v).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");

const TONE: Record<string, string> = {
  ACTIVE: "green", APPROVED: "green", SUCCEEDED: "green", VERIFIED: "green", complete: "green", EXISTING: "green", ASSIGNED: "green",
  SUBMITTED: "blue", PENDING: "gold", PENDING_PAYMENT: "gold", DRAFT: "", incomplete: "gold", DUE_SOON: "gold", GRACE: "copper",
  REJECTED: "red", FAILED: "red", LAPSED: "red", SUSPENDED: "red", conflict: "red", disputed: "red", CANCELLED: "", REFUNDED: "blue",
};
export const tone = (s: string) => TONE[s] ?? "";
