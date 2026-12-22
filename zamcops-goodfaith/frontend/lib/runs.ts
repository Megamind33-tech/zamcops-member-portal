/** One bulk payment to members, paid from money another officer released. */
export type Run = {
  id: number; status: "CHECKING" | "READY" | "SENDING" | "DONE" | "CANCELLED"; status_label: string; created_by: string; created_at: string; approved_by: string; approved_at: string | null;
  count: number; total: string; paid_count: number; paid: string; failed: number; can_pay: boolean;
};
export type RunItem = {
  id: number; state: "NEW" | "PROBLEM" | "OK" | "SENDING" | "PAID" | "FAILED"; state_label: string; note: string; checked_name: string; name_differs: boolean; reference: string; member_name: string; legal_name: string;
  member_number: string; amount: string; method_label: string; is_bank: boolean; account_name: string; account_number: string; bank_name: string;
};
export type RunDetail = Run & { blocked: string; items: RunItem[]; banks: { id: string; name: string }[] };
/** Which badge colour each state borrows. */
export const RUN_TONE: Record<string, string> = { CHECKING: "PENDING", READY: "SUBMITTED", SENDING: "PENDING", DONE: "ACTIVE", CANCELLED: "CANCELLED", NEW: "PENDING", PROBLEM: "FAILED", OK: "ACTIVE", PAID: "ACTIVE", FAILED: "FAILED" };
