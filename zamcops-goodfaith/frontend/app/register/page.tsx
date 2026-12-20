"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthFrame } from "@/components/AuthFrame";
import { Alert, Field } from "@/components/ui";
import { ApiError, download, post } from "@/lib/api";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { SessionProvider, useSession } from "@/lib/session";
import type { Category, Tariffs } from "@/lib/types";

const CATS: { v: Category; label: string; blurb: string }[] = [
  { v: "COMPOSER", label: "Composer", blurb: "You write the music." },
  { v: "AUTHOR", label: "Author", blurb: "You write the words." },
  { v: "PUBLISHER", label: "Publisher", blurb: "You publish or administer works." },
];

function Form() {
  const { adopt } = useSession();
  const router = useRouter();
  const { data: t } = useApi<Tariffs>("/tariffs/");
  const [f, setF] = useState({ category: "COMPOSER" as Category, legal_name: "", email: "", phone: "", password: "", consent: false });
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState("");
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((s) => ({ ...s, [k]: v }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrs({});
    setGeneral("");
    try {
      const r = await post<{ token: string }>("/register/", f);
      await adopt(r.token);
      // the application form is filled in from what they just entered, and handed over straight away
      await download("/me/application.pdf", "ZAMCOPS-application-form.pdf").catch(() => {});
      router.replace("/membership");
    } catch (err) {
      if (err instanceof ApiError) {
        setErrs(err.fields);
        if (/Sign in|Claim your account/.test(err.fields.email ?? "")) setGeneral(err.fields.email);
        if (!Object.keys(err.fields).length) setGeneral(err.message);
      } else setGeneral("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }
  const fee = t?.membership?.[f.category]?.first;
  return (
    <form onSubmit={submit} noValidate>
      <h2 className="auth-h serif">Register as a member</h2>
      <p className="muted auth-sub">Start now. You can finish your profile and pay afterwards.</p>
      {general && <Alert kind="red">{general}{/Sign in|Claim your account/.test(general) && <> <Link href="/login"><b>Sign in</b></Link> · <Link href="/claim"><b>Claim your account</b></Link></>}</Alert>}
      <fieldset style={{ border: 0, padding: 0, margin: "16px 0" }}>
        <legend className="small" style={{ fontWeight: 600, marginBottom: 6 }}>I am a…</legend>
        <div className="seg">
          {CATS.map((c) => (
            <label key={c.v}><input type="radio" name="cat" checked={f.category === c.v} onChange={() => set("category", c.v)} />{c.label}</label>
          ))}
        </div>
        <p className="small muted" style={{ margin: "8px 0 0" }}>{CATS.find((c) => c.v === f.category)?.blurb}{fee && <> Registration fee: <b>{kwacha(fee)}</b>.</>}</p>
      </fieldset>
      <Field label={f.category === "PUBLISHER" ? "Registered publisher name" : "Full legal name"} htmlFor="n" error={errs.legal_name}><input id="n" className="input" autoComplete="name" value={f.legal_name} onChange={(e) => set("legal_name", e.target.value)} /></Field>
      <Field label="Email" htmlFor="e" error={errs.email}><input id="e" className="input" type="email" inputMode="email" autoComplete="email" value={f.email} onChange={(e) => set("email", e.target.value)} /></Field>
      <Field label="Mobile number" htmlFor="p" hint="e.g. 097 123 4567" error={errs.phone}><input id="p" className="input" type="tel" inputMode="tel" autoComplete="tel" value={f.phone} onChange={(e) => set("phone", e.target.value)} /></Field>
      <Field label="Password" htmlFor="pw" hint="At least 10 characters." error={errs.password}><input id="pw" className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => set("password", e.target.value)} /></Field>
      <div className="field">
        <label style={{ display: "flex", gap: 10, alignItems: "flex-start", fontWeight: 400 }}>
          <input type="checkbox" style={{ width: 22, height: 22, marginTop: 2 }} checked={f.consent} onChange={(e) => set("consent", e.target.checked)} />
          <span>I agree that ZAMCOPS may process my details to administer my membership and register my works.</span>
        </label>
        {errs.consent && <span className="err" role="alert">{errs.consent}</span>}
      </div>
      <button className="btn copper" style={{ width: "100%" }} disabled={busy}>{busy ? "Creating account…" : "Create my account"}</button>
      <div className="auth-links"><span className="muted small">Already a member? <Link href="/login"><b>Sign in</b></Link></span></div>
      <p className="muted small" style={{ marginTop: 14, textAlign: "center" }}>Prefer paper? Download the printable form:{" "}
        {([["composer", "Composer"], ["author", "Author"], ["publisher", "Publisher"]] as const).map(([k, l], i) => (
          <span key={k}>{i > 0 && " · "}<a href="#" onClick={(e) => { e.preventDefault(); download(`/forms/membership-${k}.pdf`, `ZAMCOPS-membership-form-${k}.pdf`).catch((x) => setGeneral(x.message)); }}><b>{l}</b></a></span>))}
      </p>
    </form>
  );
}

export default function RegisterPage() {
  return (
    <SessionProvider>
      <AuthFrame title="Join ZAMCOPS."><Form /></AuthFrame>
    </SessionProvider>
  );
}
