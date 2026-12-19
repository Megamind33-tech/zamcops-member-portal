"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CalendarClock, Download, Hourglass, UserX } from "lucide-react";
import { toast } from "sonner";
import { AdminHeader } from "@/components/admin/AdminShell";
import { AdminStat, Panel, ReviewActions, StatusBadge, Td, Th } from "@/components/admin/widgets";
import { Field, Input, Textarea } from "@/components/zam/Input";
import { Button } from "@/components/zam/Button";
import { formatDate } from "@/lib/format";
import type { MembershipRenewal } from "@/types";
import type { RenewalSettings } from "@/lib/renewalShared";

type Row = MembershipRenewal & {
  member: { id: string; fullName: string; memberNumber: string; phone: string; status: string; expiresAt?: string };
  proof?: { id: string; fileName: string };
};
type Watch = {
  id: string; fullName: string; memberNumber: string; phone: string; status: string;
  phase: "due" | "grace" | "lapsed"; expiresAt?: string; daysLeft?: number;
};

const PHASE_LABEL = { due: "Due soon", grace: "Overdue (grace)", lapsed: "Lapsed" } as const;
const money = (n: number, cur: string) => `${cur} ${n.toLocaleString("en-GB", { maximumFractionDigits: 2 })}`;

export default function AdminRenewalsPage() {
  const [rows, setRows] = useState<Row[]>([]);
  const [watch, setWatch] = useState<Watch[]>([]);
  const [untracked, setUntracked] = useState(0);
  const [cfg, setCfg] = useState<RenewalSettings | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    const r = await fetch("/api/admin/renewals", { cache: "no-store" });
    if (r.ok) {
      const d = await r.json();
      setRows(d.renewals);
      setWatch(d.watch);
      setUntracked(d.untracked);
      setCfg(d.settings);
    }
    setLoading(false);
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const decide = async (id: string, status: "Approved" | "Rejected", reason?: string) => {
    if (status === "Rejected" && !reason) return toast.error("A reason is needed so the member can put it right.");
    const res = await fetch("/api/admin/renewals", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, status, reason }),
    });
    const d = await res.json().catch(() => ({}));
    if (!res.ok) return toast.error(d.error || "Could not save that decision.");
    toast.success(status === "Approved" ? "Renewal confirmed — membership extended" : "Renewal rejected");
    await load();
  };

  const saveSettings = async () => {
    if (!cfg) return;
    setBusy(true);
    const res = await fetch("/api/admin/renewals", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cfg),
    });
    setBusy(false);
    if (res.ok) toast.success("Renewal settings saved");
    else toast.error("Could not save the settings.");
  };

  const pending = rows.filter((r) => r.status === "Submitted");
  const num = (k: keyof RenewalSettings) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setCfg((c) => (c ? { ...c, [k]: e.target.value === "" ? 0 : Number(e.target.value) } : c));

  return (
    <div>
      <AdminHeader title="Membership renewals" subtitle="Annual renewal: confirm payments, watch who is due, set the fee" />

      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-3">
        <AdminStat icon={<Hourglass size={18} />} label="Renewals to confirm" value={pending.length} tone="gold" />
        <AdminStat icon={<CalendarClock size={18} />} label="Due or overdue" value={watch.filter((w) => w.phase !== "lapsed").length} tone="amber" />
        <AdminStat icon={<UserX size={18} />} label="Lapsed" value={watch.filter((w) => w.phase === "lapsed").length} tone="emerald" />
      </div>

      <Panel title={`To confirm (${pending.length})`}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px]">
            <thead className="bg-zam-canvas">
              <tr>
                <Th>Member</Th>
                <Th>Payment</Th>
                <Th>Proof</Th>
                <Th>Sent</Th>
                <Th className="text-right">Decision</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zam-line">
              {pending.map((r) => (
                <tr key={r.id} className="align-top hover:bg-zam-canvas">
                  <Td className="text-xs">
                    <Link href={`/admin/members/${r.member.id}`} className="font-semibold text-zam-orange hover:underline">
                      {r.member.fullName}
                    </Link>
                    <div className="text-zam-muted">{r.member.memberNumber} · {r.member.phone}</div>
                    <div className="text-zam-muted">
                      {r.member.status}
                      {r.member.expiresAt ? ` · year ends ${formatDate(r.member.expiresAt)}` : " · no end date on record"}
                    </div>
                  </Td>
                  <Td className="text-xs">
                    <div className="font-semibold text-zam-ink">{r.method}</div>
                    <div className="font-mono text-zam-muted">ref {r.reference}</div>
                    {r.amount > 0 && <div className="text-zam-muted">{money(r.amount, r.currency)}</div>}
                    {r.note && <div className="mt-1 text-zam-muted">“{r.note}”</div>}
                  </Td>
                  <Td className="text-xs">
                    {r.proof ? (
                      <span className="flex items-center gap-1.5">
                        <a href={`/api/admin/files/${r.proof.id}`} target="_blank" rel="noreferrer" className="max-w-[160px] truncate font-semibold text-zam-orange hover:underline">
                          {r.proof.fileName}
                        </a>
                        <a href={`/api/admin/files/${r.proof.id}?download=1`} title="Download" className="text-zam-muted hover:text-zam-ink">
                          <Download size={12} />
                        </a>
                      </span>
                    ) : (
                      <span className="text-zam-muted">None sent</span>
                    )}
                  </Td>
                  <Td className="text-zam-muted">{formatDate(r.submittedAt)}</Td>
                  <Td>
                    <ReviewActions onApprove={() => decide(r.id, "Approved")} onReject={(reason) => decide(r.id, "Rejected", reason)} />
                  </Td>
                </tr>
              ))}
              {!loading && pending.length === 0 && (
                <tr>
                  <Td className="py-8 text-center text-zam-muted">No renewals waiting for confirmation.</Td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Panel>

      <div className="mt-6" />
      <Panel title={`Due, overdue and lapsed (${watch.length})`}>
        {untracked > 0 && (
          <p className="border-b border-zam-line bg-zam-amber/10 px-4 py-2.5 text-xs text-zam-ink">
            {untracked} active member{untracked === 1 ? " has" : "s have"} no year-end on record, so they aren&apos;t tracked here yet.
            Set one on the member&apos;s page, or they&apos;ll get one when they renew.
          </p>
        )}
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px]">
            <thead className="bg-zam-canvas">
              <tr>
                <Th>Member</Th>
                <Th>Year ends</Th>
                <Th>Standing</Th>
                <Th>Status</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zam-line">
              {watch.map((w) => (
                <tr key={w.id} className="hover:bg-zam-canvas">
                  <Td className="text-xs">
                    <Link href={`/admin/members/${w.id}`} className="font-semibold text-zam-orange hover:underline">{w.fullName}</Link>
                    <div className="text-zam-muted">{w.memberNumber} · {w.phone}</div>
                  </Td>
                  <Td className="text-zam-muted">{w.expiresAt ? formatDate(w.expiresAt) : "—"}</Td>
                  <Td className="text-xs font-semibold text-zam-ink">
                    {PHASE_LABEL[w.phase]}
                    {w.daysLeft !== undefined && (
                      <span className="font-normal text-zam-muted">
                        {" "}· {w.daysLeft > 0 ? `${w.daysLeft} days left` : `${Math.abs(w.daysLeft)} days ago`}
                      </span>
                    )}
                  </Td>
                  <Td><StatusBadge status={w.status} /></Td>
                </tr>
              ))}
              {!loading && watch.length === 0 && (
                <tr>
                  <Td className="py-8 text-center text-zam-muted">Nobody is due or overdue.</Td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Panel>

      {cfg && (
        <>
          <div className="mt-6" />
          <Panel title="Renewal settings">
            <div className="grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="Annual fee" hint="0 = shown to members as “as advised by ZAMCOPS”">
                <Input type="number" min="0" value={cfg.feeAmount} onChange={num("feeAmount")} />
              </Field>
              <Field label="Currency">
                <Input value={cfg.currency} onChange={(e) => setCfg({ ...cfg, currency: e.target.value })} />
              </Field>
              <Field label="Term (months)" hint="12 = annual">
                <Input type="number" min="1" value={cfg.termMonths} onChange={num("termMonths")} />
              </Field>
              <Field label="Start reminding (days before)">
                <Input type="number" min="0" value={cfg.reminderDays} onChange={num("reminderDays")} />
              </Field>
              <Field label="Grace period (days after)" hint="Still active this long after the year ends">
                <Input type="number" min="0" value={cfg.graceDays} onChange={num("graceDays")} />
              </Field>
              <div className="sm:col-span-2 lg:col-span-3">
                <Field label="How to pay" hint="Shown to members on the renewal page — mobile-money number, bank details, office address">
                  <Textarea value={cfg.paymentInstructions} onChange={(e) => setCfg({ ...cfg, paymentInstructions: e.target.value })} />
                </Field>
              </div>
            </div>
            <div className="border-t border-zam-line p-4">
              <Button onClick={saveSettings} loading={busy} disabled={busy}>Save settings</Button>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
