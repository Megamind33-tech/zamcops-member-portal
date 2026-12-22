"use client";
import { Field } from "@/components/ui";

export type Sign = { password: string; code: string };
export const NO_SIGN: Sign = { password: "", code: "" };
export const signed = (s: Sign) => !!s.password && /^\d{6}$/.test(s.code.replace(/\s/g, ""));

/** Password and authenticator code, asked every time before money can move. */
export function SignFields({ value, onChange }: { value: Sign; onChange: (s: Sign) => void }) {
  return (
    <>
      <Field label="Your password" htmlFor="sign-pw"><input id="sign-pw" type="password" className="input max-w-75" autoComplete="current-password" value={value.password} onChange={(e) => onChange({ ...value, password: e.target.value })} /></Field>
      <Field label="Authenticator code" htmlFor="sign-code" hint="The 6 digits your authenticator app shows now"><input id="sign-code" className="input max-w-75" inputMode="numeric" autoComplete="one-time-code" value={value.code} onChange={(e) => onChange({ ...value, code: e.target.value })} /></Field>
    </>
  );
}
