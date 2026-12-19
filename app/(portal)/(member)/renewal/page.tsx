"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CalendarClock, CheckCircle2, Clock3, XCircle } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/app/(portal)/(member)/layout";
import { Card, CardHeader } from "@/components/zam/Card";
import { Button } from "@/components/zam/Button";
import { Field, Input, Select, Textarea } from "@/components/zam/Input";
import { DocumentUpload } from "@/components/zam/DocumentUpload";
import { formatDate } from "@/lib/format";
import { PAYMENT_METHODS } from "@/lib/renewalShared";
import type { MembershipRenewal } from "@/types";

interface Standing {
  status: string;
  phase: "not-applicable" | "untracked" | "current" | "due" | "grace" | "lapsed";
  expiresAt?: string;
  daysLeft?: number;
  canRenew: boolean;
  awaitingReview: boolean;
  settings: { termMonths: number; feeAmount: number; currency: string; graceDays: number; paymentInstructions: string };
  renewals: MembershipRenewal[];
}

const money = (n: number, cur: string) => `${cur} ${n.toLocaleString("en-GB", { maximumFractionDigits: 2 })}`;

export default function RenewalScreen() {
  const [data, setData] = useState<Standing | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ method: PAYMENT_METHODS[0] as string, reference: "", amount: "", note: "" });
  const [proofName, setProofName] = useState("");
  const [proofId, setProofId] = useState("");

  const load = useCallback(async () => {
    const r = await fetch("/api/member/renewal", { cache: "no-store" });
    if (r.ok) setData(await r.json());
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (!form.reference.trim()) return setError("Enter the payment reference or receipt number.");
    setBusy(true);
    try {
      const res = await fetch("/api/member/renewal", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...form, amount: form.amount || undefined, proofUploadId: proofId }),
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) return setError(d.error || "Could not submit your renewal.");
      toast.success("Renewal sent to ZAMCOPS");
      setForm({ method: PAYMENT_METHODS[0], reference: "", amount: "", note: "" });
      setProofName("");
      setProofId("");
      await load();
    } catch {
      setError("Could not reach the server — check your connection and try again.");
    } finally {
      setBusy(false);
    }
  };

  if (!data) return <div className="p-6 text-sm text-zam-muted">Loading…</div>;

  const { settings: cfg } = data;
  const fee = cfg.feeAmount > 0 ? money(cfg.feeAmount, cfg.currency) : null;
  const headline =
    data.phase === "current"
      ? "Your membership is paid up"
      : data.phase === "due"
        ? "Your renewal is coming up"
        : data.phase === "grace"
          ? "Your membership has ended — renew to keep it"
          : data.phase === "lapsed"
            ? "Your membership has lapsed"
            : data.phase === "untracked"
              ? "Renew your annual membership"
              : "Renewal isn't available yet";

  return (
    <div className="max-w-3xl">
      <PageHeader title="Membership renewal" subtitle="ZAMCOPS membership runs for a year at a time." />

      <Card className="mb-6 p-5">
        <div className="flex items-start gap-3">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-zam-orange-soft text-zam-orange">
            <CalendarClock className="h-5 w-5" />
          </span>
          <div>
            <h2 className="font-display text-lg font-semibold text-zam-ink">{headline}</h2>
            {data.expiresAt ? (
              <p className="mt-0.5 text-sm text-zam-muted">
                {data.daysLeft !== undefined && data.daysLeft > 0 ? "Paid up until " : "Ended on "}
                <strong className="text-zam-ink">{formatDate(data.expiresAt)}</strong>
                {data.daysLeft !== undefined && data.daysLeft > 0 ? ` (${data.daysLeft} days left)` : ""}
              </p>
            ) : data.phase === "untracked" ? (
              <p className="mt-0.5 text-sm text-zam-muted">
                ZAMCOPS hasn&apos;t recorded when your year ends yet. Renewing sets it.
              </p>
            ) : null}
            {data.phase === "grace" && (
              <p className="mt-1 text-sm text-zam-muted">
                You stay active for {cfg.graceDays} days after the end date; after that your membership lapses.
              </p>
            )}
            {data.phase === "lapsed" && (
              <p className="mt-1 text-sm text-zam-muted">Renew to restore access to your documents and full membership.</p>
            )}
          </div>
        </div>
      </Card>

      {data.awaitingReview && (
        <Card className="mb-6 flex items-center gap-3 border-zam-amber/40 p-4">
          <Clock3 className="h-5 w-5 shrink-0 text-zam-amber" />
          <p className="text-sm text-zam-ink">
            Your renewal is with ZAMCOPS for confirmation. You&apos;ll be notified here as soon as it&apos;s done.
          </p>
        </Card>
      )}

      {data.canRenew && (
        <Card className="mb-6">
          <CardHeader title="Renew for another year" description={`One renewal covers ${cfg.termMonths} months.`} />
          <form onSubmit={submit} className="space-y-4 p-5">
            <div className="rounded-xl bg-zam-canvas p-4 text-sm text-zam-ink">
              <p>
                <span className="text-zam-muted">Annual fee: </span>
                <strong>{fee ?? "as advised by ZAMCOPS"}</strong>
              </p>
              {cfg.paymentInstructions ? (
                <p className="mt-2 whitespace-pre-line">{cfg.paymentInstructions}</p>
              ) : (
                <p className="mt-2 text-zam-muted">Ask ZAMCOPS how to pay, then enter the details of your payment below.</p>
              )}
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="How did you pay?" required>
                <Select value={form.method} onChange={(e) => setForm((f) => ({ ...f, method: e.target.value }))}>
                  {PAYMENT_METHODS.map((m) => (
                    <option key={m}>{m}</option>
                  ))}
                </Select>
              </Field>
              <Field label="Payment reference" required hint="Transaction ID or receipt number">
                <Input value={form.reference} onChange={(e) => setForm((f) => ({ ...f, reference: e.target.value }))} />
              </Field>
              <Field label={`Amount paid (${cfg.currency})`}>
                <Input
                  type="number"
                  inputMode="decimal"
                  min="0"
                  placeholder={cfg.feeAmount > 0 ? String(cfg.feeAmount) : ""}
                  value={form.amount}
                  onChange={(e) => setForm((f) => ({ ...f, amount: e.target.value }))}
                />
              </Field>
            </div>

            <DocumentUpload
              label="Proof of payment (optional)"
              hint="Screenshot of the mobile-money message, or a photo of the receipt"
              value={proofName}
              onChange={setProofName}
              onUploaded={setProofId}
              linkedTo="Membership renewal — proof of payment"
            />

            <Field label="Note for ZAMCOPS">
              <Textarea value={form.note} onChange={(e) => setForm((f) => ({ ...f, note: e.target.value }))} />
            </Field>

            {error && (
              <p className="rounded-xl border border-zam-red/20 bg-red-50 px-3 py-2 text-sm font-medium text-zam-red">{error}</p>
            )}
            <Button type="submit" loading={busy} disabled={busy} className="w-full sm:w-auto">
              Send renewal to ZAMCOPS
            </Button>
          </form>
        </Card>
      )}

      {data.phase === "current" && !data.awaitingReview && (
        <p className="mb-6 text-sm text-zam-muted">You can renew once you are within the reminder period before your year ends.</p>
      )}
      {data.phase === "not-applicable" && (
        <p className="mb-6 text-sm text-zam-muted">
          Renewal applies to active members. If your membership is pending or suspended, please contact ZAMCOPS.
        </p>
      )}

      {data.renewals.length > 0 && (
        <Card>
          <CardHeader title="Renewal history" />
          <ul className="divide-y divide-zam-line">
            {data.renewals.map((r) => (
              <li key={r.id} className="flex items-start gap-3 p-4 text-sm">
                {r.status === "Approved" ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-zam-green" />
                ) : r.status === "Rejected" ? (
                  <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-zam-red" />
                ) : (
                  <Clock3 className="mt-0.5 h-4 w-4 shrink-0 text-zam-amber" />
                )}
                <div className="min-w-0">
                  <p className="font-semibold text-zam-ink">
                    {r.status === "Approved" && r.periodEnd
                      ? `Renewed until ${formatDate(r.periodEnd)}`
                      : r.status === "Rejected"
                        ? "Not confirmed"
                        : "Awaiting confirmation"}
                  </p>
                  <p className="text-zam-muted">
                    {r.method} · ref {r.reference}
                    {r.amount > 0 ? ` · ${money(r.amount, r.currency)}` : ""} · sent {formatDate(r.submittedAt)}
                  </p>
                  {r.status === "Rejected" && r.rejectionReason && <p className="mt-0.5 text-zam-red">{r.rejectionReason}</p>}
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
