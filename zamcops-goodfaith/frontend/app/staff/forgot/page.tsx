"use client";
import { AuthFrame } from "@/components/AuthFrame";
import { ForgotForm } from "@/components/ForgotForm";

export default function StaffForgot() {
  return (
    <AuthFrame title="Review with care." kicker="Staff console" facts={false} home="/staff/login" blurb="Applications, works, ISWC requests and payments. Everything you do here is recorded in the audit log.">
      <ForgotForm staff />
    </AuthFrame>
  );
}
