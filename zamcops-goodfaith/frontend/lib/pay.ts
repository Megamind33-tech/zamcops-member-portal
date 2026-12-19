import { post } from "./api";
import type { Payment } from "./types";

/** Ask the server to begin (or resume) payment, then send the member to the gateway. Never marks anything paid. */
export async function startPayment(reference: string): Promise<void> {
  const r = await post<{ payment: Payment; redirect_url: string }>(`/payments/${reference}/pay/`);
  if (r.redirect_url) window.location.href = r.redirect_url;
}
