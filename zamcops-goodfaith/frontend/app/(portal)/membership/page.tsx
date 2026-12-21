"use client";
import { useState } from "react";
import { MemberCard, PhotoUpload } from "@/components/MemberCard";
import { SignaturePad } from "@/components/SignaturePad";
import { ActivationCard } from "@/components/ActivationCard";
import { Alert, Badge, Field, Loading, LoadError, PageHead } from "@/components/ui";
import { ApiError, download, patch, post, upload } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import { useSession } from "@/lib/session";
import type { Member, MemberDoc, Payment } from "@/lib/types";

type F = { k: keyof Member; label: string; type?: string; hint?: string; area?: boolean; options?: [string, string][] };
const COMMON: F[] = [
  { k: "legal_name", label: "Legal name" }, { k: "stage_name", label: "Stage or pen name", hint: "Optional" },
  { k: "phone", label: "Mobile number", type: "tel" }, { k: "physical_address", label: "Physical address", area: true },
  { k: "nationality", label: "Nationality" }, { k: "ipi_number", label: "IPI number", hint: "If you already have one — 9 to 11 digits" },
  { k: "biography", label: "Short biography", area: true, hint: "Optional" },
];
const PERSON: F[] = [
  { k: "date_of_birth", label: "Date of birth", type: "date" },
  { k: "national_id_type", label: "ID type", options: [["NRC", "National Registration Card"], ["PASSPORT", "Passport"], ["OTHER", "Other"]] },
  { k: "national_id_number", label: "ID number" },
];
const AUTHOR: F[] = [{ k: "author_category", label: "What do you write?", hint: "Lyrics, poetry, scripts…" }, { k: "contribution_notes", label: "Notes on your contribution", area: true, hint: "Optional" }];
const PUBLISHER: F[] = [
  { k: "registration_number", label: "Company registration number" }, { k: "contact_person", label: "Contact person" },
  { k: "publisher_identifier", label: "Publisher IPI / CAE", hint: "Optional" },
];
const fieldsFor = (c: string) => [...COMMON, ...(c === "PUBLISHER" ? PUBLISHER : c === "AUTHOR" ? [...PERSON, ...AUTHOR] : PERSON)];

const DOC_TYPES: Record<string, [string, string][]> = {
  PUBLISHER: [["BUSINESS_REG", "Business registration"], ["PUBLISHING_AGREEMENT", "Publishing agreement"], ["MANDATE", "Rights administration mandate"], ["OTHER", "Other"]],
  PERSON: [["ID", "National ID / passport"], ["ADDRESS", "Proof of address"], ["OTHER", "Other"]],
};

const MISSING: Record<string, string> = {
  privacy_consent_at: "privacy consent", representatives: "at least one representative", business_registration_document: "business registration document",
  id_document: "ID document", legal_name: "legal name", phone: "mobile number", physical_address: "physical address", date_of_birth: "date of birth",
  national_id_type: "ID type", national_id_number: "ID number", nationality: "nationality", registration_number: "registration number", contact_person: "contact person",
  author_category: "what you write",
};
const human = (k: string) => MISSING[k] ?? k.replace(/_/g, " ");

type Rep = { id: number; full_name: string; position: string; phone: string; email: string; is_authorised_signatory: boolean };

function Representatives({ editable, onChange }: { editable: boolean; onChange: () => void }) {
  const reps = useApi<Rep[]>("/me/representatives/");
  const [r, setR] = useState({ full_name: "", position: "", national_id_number: "", phone: "", email: "", is_authorised_signatory: true });
  const [err, setErr] = useState("");
  async function add(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try { await post("/me/representatives/", r); setR({ ...r, full_name: "", position: "", national_id_number: "", phone: "", email: "" }); await reps.reload(); onChange(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Failed"); }
  }
  return (
    <section className="card" style={{ marginTop: 18 }}>
      <h2>Representatives</h2>
      <p className="muted small" style={{ marginTop: -6 }}>People authorised to act for your company. At least one is required.</p>
      {(reps.data ?? []).map((x) => <div key={x.id} className="row spread" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}><div><b>{x.full_name}</b> <span className="muted">{x.position}</span></div>{x.is_authorised_signatory && <Badge status="VERIFIED" label="Signatory" />}</div>)}
      {editable && (
        <form onSubmit={add} style={{ marginTop: 12 }}>
          {err && <Alert kind="red">{err}</Alert>}
          <div className="grid g2">
            <Field label="Full name" htmlFor="rn"><input id="rn" className="input" required value={r.full_name} onChange={(e) => setR({ ...r, full_name: e.target.value })} /></Field>
            <Field label="Position" htmlFor="rp"><input id="rp" className="input" required value={r.position} onChange={(e) => setR({ ...r, position: e.target.value })} /></Field>
            <Field label="ID number" htmlFor="ri"><input id="ri" className="input" required value={r.national_id_number} onChange={(e) => setR({ ...r, national_id_number: e.target.value })} /></Field>
            <Field label="Phone" htmlFor="rt"><input id="rt" className="input" type="tel" required value={r.phone} onChange={(e) => setR({ ...r, phone: e.target.value })} /></Field>
          </div>
          <button className="btn ghost">Add representative</button>
        </form>
      )}
    </section>
  );
}

export default function Membership() {
  const { member, refresh } = useSession();
  const docs = useApi<MemberDoc[]>("/me/documents/");
  const [form, setForm] = useState<Record<string, string>>(() => {
    const o: Record<string, string> = {};
    if (member) for (const f of fieldsFor(member.category)) o[f.k] = String((member as Record<string, unknown>)[f.k] ?? "");
    return o;
  });
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const [applyErr, setApplyErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [docType, setDocType] = useState(member?.category === "PUBLISHER" ? "BUSINESS_REG" : "ID");

  if (!member) return <Loading />;
  if (member.legacy_import && member.status === "PENDING_PAYMENT") return <><PageHead title="My membership" /><ActivationCard /></>;
  const editable = member.status === "DRAFT" || member.status === "PENDING_PAYMENT";
  const fields = fieldsFor(member.category);

  async function save(e?: React.FormEvent) {
    e?.preventDefault();
    setBusy(true); setErrs({}); setMsg(null);
    try {
      const body: Record<string, unknown> = { ...form };
      if (!body.date_of_birth) delete body.date_of_birth;
      await patch("/me/", body);
      await refresh();
      setMsg({ kind: "green", text: "Saved." });
      return true;
    } catch (err) {
      if (err instanceof ApiError) { setErrs(err.fields); setMsg({ kind: "red", text: err.message }); }
      return false;
    } finally { setBusy(false); }
  }

  async function apply() {
    setApplyErr("");
    if (!(await save())) { setApplyErr("Some details need fixing above before you can continue."); return; }
    try {
      const res = await post<Payment | { submitted: true; status: string }>("/me/submit/");
      if (!("reference" in res)) {
        // the registration fee for this window is already paid: there is nothing to pay, so just show the new state
        await refresh();
        setMsg({ kind: "green", text: "Your application has been submitted. Your registration fee is already paid." });
        return;
      }
      await startPayment(res.reference);
    } catch (err) {
      // shown beside the button: the member is at the bottom of a long page and would never see a message at the top
      setApplyErr(err instanceof Error ? err.message : "Could not submit.");
    }
  }

  async function renew() {
    try {
      const p = await post<Payment>("/me/renew/");
      await startPayment(p.reference);
    } catch (err) { setMsg({ kind: "red", text: err instanceof Error ? err.message : "Could not start renewal." }); }
  }

  async function addDoc(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.set("doc_type", docType);
    fd.set("file", file);
    try { await upload("/me/documents/", fd); await docs.reload(); await refresh(); setMsg({ kind: "green", text: `${file.name} uploaded.` }); }
    catch (err) { setMsg({ kind: "red", text: err instanceof Error ? err.message : "Upload failed." }); }
  }

  const canRenew = member.status === "ACTIVE" || member.status === "LAPSED";
  const issued = member.status === "ACTIVE" || member.status === "LAPSED" || member.status === "SUBMITTED";
  const dl = (path: string, name: string) => download(path, name).catch((e) => setMsg({ kind: "red", text: e.message }));
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>{member.category_label} membership</b></div>
          <div className="fig mn num">{issued ? (member.member_number ?? "Pending approval") : "Not yet a member"}</div>
          <div className="s">{issued ? (member.expires_on ? `Valid until ${date(member.expires_on)}` : "Your number is issued when ZAMCOPS approves you.") : editable ? "Complete your details, add your documents, then pay the registration fee to apply." : ""}</div>
        </div>
        <div className="pf-stats">
          <div><span>Status</span><b><Badge status={member.status} label={member.status_label} /></b></div>
          {issued && member.registered_on && <div><span>Registered</span><b className="num">{date(member.registered_on)}</b></div>}
          {issued && member.expires_on && <div><span>Valid until</span><b className="num">{date(member.expires_on)}</b></div>}
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        {!member.has_signature && <Alert><b>Sign your application.</b> Draw your signature below. Your application form is only issued once it is signed, and it is signed onto your Deed of Assignment too.</Alert>}
        {member.status === "REJECTED" && <Alert kind="red"><b>Application not approved.</b> {member.rejection_reason || "Contact ZAMCOPS for details."}</Alert>}
        {issued && (
          <div className="pf-tools" style={{ marginTop: 16 }}>
            {member.status === "ACTIVE" && <button className="btn copper" disabled={!member.has_photo} title={member.has_photo ? "" : "Add your photo first"} onClick={() => dl("/me/card.pdf", "ZAMCOPS-ID-card.pdf")}>Download ID card</button>}
            {member.status === "ACTIVE" && <button className="btn ghost" onClick={() => dl("/me/certificate.pdf", "ZAMCOPS-certificate.pdf")}>Download certificate</button>}
            <button className="btn ghost" disabled={!member.has_signature} title={member.has_signature ? "" : "Sign first"} onClick={() => dl("/me/application.pdf", "ZAMCOPS-application-form.pdf")}>Application form</button>
            {canRenew && <button className="btn ghost" onClick={renew}>Renew membership</button>}
          </div>
        )}
        {member.status === "SUBMITTED" && <p className="st-empty" style={{ marginTop: 12 }}>Your application and payment are with ZAMCOPS for review. You will be notified when it is decided.</p>}
      </section>

      <section className="phone">
      <section className="card" id="photo" style={{ marginBottom: 18 }}>
        <h2>Your ID card</h2>
        <p className="muted small" style={{ marginTop: -6 }}>{member.has_photo ? "This is how your card will look." : "Add a clear, front-facing photo of yourself. It is printed on your membership ID card."} Your photo is private: only you and ZAMCOPS staff can see it.</p>
        <div className="row" style={{ gap: 18, alignItems: "flex-end", flexWrap: "wrap" }}>
          <MemberCard member={member} />
          <PhotoUpload member={member} onDone={refresh} />
        </div>
      </section>
      <section className="card" id="signature" style={{ marginBottom: 18 }}>
        <h2>Your signature</h2>
        <p className="muted small" style={{ marginTop: -6 }}>Draw it once. It is signed onto your application form and your Deed of Assignment — the agreement that gives ZAMCOPS its mandate. Private to you and ZAMCOPS.</p>
        <SignaturePad has={member.has_signature} onDone={refresh} />
      </section>
      </section>

      <section className="phone">
      <form onSubmit={save} className="card">
        <h2>Your details</h2>
        {member.missing.length > 0 && editable && <Alert>To apply you still need: <b>{member.missing.map(human).join(", ")}</b>.</Alert>}
        <div className="grid g2" style={{ marginTop: 14 }}>
          {fields.map((f) => (
            <Field key={f.k} label={f.label} htmlFor={`f-${f.k}`} hint={f.hint} error={errs[f.k]}>
              {f.options ? (
                <select id={`f-${f.k}`} className="input" disabled={!editable} value={form[f.k] ?? ""} onChange={(e) => setForm({ ...form, [f.k]: e.target.value })}><option value="">Select…</option>{f.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              ) : f.area ? (
                <textarea id={`f-${f.k}`} className="input" disabled={!editable} value={form[f.k] ?? ""} onChange={(e) => setForm({ ...form, [f.k]: e.target.value })} />
              ) : (
                <input id={`f-${f.k}`} className="input" type={f.type ?? "text"} inputMode={f.type === "tel" ? "tel" : undefined} disabled={!editable} value={form[f.k] ?? ""} onChange={(e) => setForm({ ...form, [f.k]: e.target.value })} />
              )}
            </Field>
          ))}
        </div>
        {editable && <button className="btn ghost" disabled={busy}>{busy ? "Saving…" : "Save details"}</button>}
        {!editable && <p className="muted small">Your details are locked while ZAMCOPS reviews them. Contact ZAMCOPS to change anything.</p>}
      </form>

      </section>

      <section className="phone">
      <section className="card">
        <h2>Supporting documents</h2>
        <p className="muted small" style={{ marginTop: -6 }}>PDF, JPG or PNG. Only ZAMCOPS membership staff can open these. They are never public.</p>
        {docs.loading ? <Loading /> : docs.error ? <LoadError message={docs.error} retry={docs.reload} /> : (docs.data ?? []).length === 0 ? <p className="muted">Nothing uploaded yet.</p> : (
          <ul className="feed">{docs.data!.map((d) => <li key={d.id}><span className="dot" /><div><b>{d.doc_type_label}</b><div className="small muted">{date(d.uploaded_at)}</div></div><Badge status={d.review} /></li>)}</ul>
        )}
        {editable && (
          <div className="row" style={{ marginTop: 10 }}>
            <select className="input" style={{ width: "auto" }} aria-label="Document type" value={docType} onChange={(e) => setDocType(e.target.value)}>
              {DOC_TYPES[member.category === "PUBLISHER" ? "PUBLISHER" : "PERSON"].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <label className="btn ghost" style={{ cursor: "pointer" }}>Choose file<input type="file" hidden accept=".pdf,.jpg,.jpeg,.png" onChange={addDoc} /></label>
          </div>
        )}
      </section>

      {member.category === "PUBLISHER" && <Representatives editable={editable} onChange={() => void refresh()} />}

      </section>

      {editable && (
        <section className="phone">
          <h2 className="st-h">Apply</h2>
          <p className="muted">Submitting saves your details and takes you to pay the registration fee. Your application goes to ZAMCOPS once payment is confirmed.</p>
          {applyErr && <Alert kind="red">{applyErr}</Alert>}
          <button className="btn copper" onClick={apply} disabled={busy || member.missing.length > 0}>
            {member.status === "PENDING_PAYMENT" ? "Continue to payment" : "Submit and pay"}
          </button>
          {member.missing.length > 0 && <p className="small muted">Complete the details above first.</p>}
        </section>
      )}
    </div>
  );
}
