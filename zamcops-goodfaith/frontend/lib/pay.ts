import { post } from "./api";
import type { Payment } from "./types";

/**
 * Ask the server to begin (or resume) payment, then send the member to the gateway. Never marks anything paid.
 *
 * If there is nowhere to send the member, this throws a readable message. Callers show it, so a click on a
 * payment button can never end in silence.
 */
export async function startPayment(reference: string): Promise<void> {
  const r = await post<{ payment: Payment; redirect_url: string; instructions?: string }>(`/payments/${reference}/pay/`);
  if (r.redirect_url) {
    window.location.href = r.redirect_url;
    return;
  }
  if (r.payment?.status === "SUCCEEDED") throw new Error("This payment has already been made. Your receipt is on the Payments page.");
  throw new Error(r.instructions || "The payment could not be started. Refresh the page and try again.");
}
