"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2 } from "lucide-react";
import { Button } from "@/components/zam/Button";
import { Field, Input, Select } from "@/components/zam/Input";
import { useApp } from "@/lib/store";
import { MEMBER_ROLES } from "@/lib/roles";
import { FORM_TYPES, type ApplicationFormType } from "@/lib/applicationForms";
import type { MemberRole } from "@/types";

const roles: MemberRole[] = [...MEMBER_ROLES];

export function RegisterForm() {
  const router = useRouter();
  const { register } = useApp();
  const inviteToken = useSearchParams().get("invite") ?? "";
  // null = no invitation; otherwise what the link resolved to
  const [invite, setInvite] = useState<null | { valid: boolean; name?: string; ipiNumber?: string }>(null);
  const [form, setForm] = useState({
    fullName: "",
    stageName: "",
    nrcOrPassport: "",
    phone: "",
    email: "",
    role: "Composer" as MemberRole,
    membershipType: "Individual" as ApplicationFormType,
    password: "",
  });
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!inviteToken) return;
    let live = true;
    fetch(`/api/auth/invite?token=${encodeURIComponent(inviteToken)}`)
      .then((r) => r.json())
      .then((d) => {
        if (!live) return;
        setInvite(d);
        if (d.valid) setForm((f) => ({ ...f, fullName: f.fullName || d.name || "", email: f.email || d.email || "", nrcOrPassport: f.nrcOrPassport || d.nrc || "" }));
      })
      .catch(() => live && setInvite({ valid: false }));
    return () => {
      live = false;
    };
  }, [inviteToken]);

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (!form.fullName || !form.phone || !form.email || !form.password) {
      setError("Please complete all required fields.");
      return;
    }
    if (form.password.length < 6) {
      setError("Password must be at least 6 characters.");
      return;
    }
    setBusy(true);
    try {
      const res = await register({
        fullName: form.fullName,
        stageName: form.stageName,
        nrcOrPassport: form.nrcOrPassport,
        phone: form.phone,
        email: form.email,
        role: form.role,
        membershipType: form.membershipType,
        password: form.password,
        ...(invite?.valid ? { invite: inviteToken } : {}),
      });
      if (res.ok) router.replace("/dashboard");
      else setError(res.error || "Registration failed.");
    } catch {
      setError("Could not reach the server — check your connection and try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <h1 className="font-display text-2xl font-semibold text-zam-ink">Create your account</h1>
      <p className="mt-1 text-sm text-zam-muted">
        Open to composers, authors and publishers of musical works. What you enter here starts your membership
        application — you will not be asked for it again.
      </p>

      {invite?.valid && (
        <p className="mt-4 rounded-xl bg-zam-green/10 px-4 py-3 text-sm text-zam-ink">
          You have been invited by ZAMCOPS{invite.name ? `, ${invite.name}` : ""}. Your account will be linked to the society&apos;s
          record{invite.ipiNumber ? ` (IPI ${invite.ipiNumber})` : ""}.
        </p>
      )}
      {inviteToken && invite && !invite.valid && (
        <p className="mt-4 rounded-xl bg-zam-amber/15 px-4 py-3 text-sm text-zam-ink">
          This invitation link is no longer valid. You can still register below, or ask ZAMCOPS to send a new invitation.
        </p>
      )}

      <form onSubmit={submit} className="mt-6">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Full legal name" required>
            <Input placeholder="Full legal name" value={form.fullName} onChange={set("fullName")} />
          </Field>
          <Field label="Pseudonym">
            <Input placeholder="Pseudonym" value={form.stageName} onChange={set("stageName")} />
          </Field>
          <Field label="NRC / passport number">
            <Input placeholder="NRC / passport number" value={form.nrcOrPassport} onChange={set("nrcOrPassport")} />
          </Field>
          <Field
            label="Registering as"
            hint={
              form.membershipType === "Individual"
                ? "One person, in their own name"
                : form.membershipType === "Group"
                  ? "A band, choir or ensemble — you register on its behalf"
                  : "A music publishing company"
            }
          >
            <Select value={form.membershipType} onChange={set("membershipType")}>
              {FORM_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t === "Individual" ? "An individual" : t === "Group" ? "A group" : "A publisher"}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="You are joining as">
            <Select value={form.role} onChange={set("role")}>
              {roles.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Phone number" required>
            <Input type="tel" inputMode="tel" autoComplete="tel" placeholder="+260…" value={form.phone} onChange={set("phone")} />
          </Field>
          <Field label="Email" required>
            <Input type="email" placeholder="you@email.com" value={form.email} onChange={set("email")} />
          </Field>
          <Field label="Password" required>
            <Input
              type={showPassword ? "text" : "password"}
              placeholder="Min. 6 characters"
              autoComplete="new-password"
              value={form.password}
              onChange={set("password")}
            />
            <label className="mt-1.5 flex items-center gap-2 text-xs text-zam-muted">
              <input type="checkbox" checked={showPassword} onChange={(e) => setShowPassword(e.target.checked)} />
              Show password
            </label>
          </Field>
        </div>

        <div className="mt-4 flex items-start gap-2 rounded-xl border border-zam-orange/20 bg-zam-orange-soft/50 p-3.5 text-xs leading-relaxed text-zam-ink">
          <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-zam-orange" />
          By registering you agree that, if admitted, collection of performing and mechanical royalties is assigned to
          ZAMCOPS under the Copyright and Performance Rights Act.
        </div>

        {error && <p className="mt-3 text-sm text-zam-red">{error}</p>}

        <Button type="submit" className="mt-5 w-full" loading={busy}>
          Create account
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-zam-muted">
        Already a member?{" "}
        <Link href="/login" className="font-semibold text-zam-orange hover:underline">
          Sign in
        </Link>
      </p>
    </>
  );
}
