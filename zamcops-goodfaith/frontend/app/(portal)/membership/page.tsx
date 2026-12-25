"use client";
import { useState } from "react";
import { MemberCard, PhotoUpload } from "@/components/MemberCard";
import { YearsPicker } from "@/components/YearsPicker";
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
  { k: "nationality", label: "Nationality" },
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
];
const fieldsFor = (c: string) => [...COMMON, ...(c === "PUBLISHER" ? PUBLISHER : c === "AUTHOR" ? [...PERSON, ...AUTHOR] : PERSON)];

const DOC_TYPES: Record<string, [string, string][]> = {
  PUBLISHER: [["BUSINESS_REG", "Business registration"], ["PUBLISHING_AGREEMENT", "Publishing agreement"], ["MANDATE", "Rights administration mandate"], ["OTHER", "Other"]],
  PERSON: [["ID", "Passport or other ID"], ["ADDRESS", "Proof of address"], ["OTHER", "Other"]],
};

const NRC_TYPES: [string, string][] = [["ID", "NRC, front"], ["ID_BACK", "NRC, back"], ["ADDRESS", "Proof of address"], ["OTHER", "Other"]];

const NEEDED_DOCS: [string, string][] = [["ID", "NRC front, or passport"], ["ID_BACK", "NRC, back"], ["BUSINESS_REG", "Business registration"]];
const DOC_KEYS: Record<string, string> = { ID: "id_document", ID_BACK: "id_back_document", BUSINESS_REG: "business_registration_document" };

const MISSING: Record<string, string> = {
  privacy_consent_at: "privacy consent", representatives: "at least one representative", business_registration_document: "business registration document",
  id_document: "ID document", id_back_document: "the back of your NRC", legal_name: "legal name", phone: "mobile number", physical_address: "physical address", date_of_birth: "date of birth",
  national_id_type: "ID type", national_id_number: "ID number", nationality: "nationality", registration_number: "registration number", contact_person: "contact person",
  author_category: "what you write", photo: "your photo", signature: "your signature",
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
    <section className="card">
      <h2>Representatives</h2>
      <p className="muted small under">At least one person.</p>
      {(reps.data ?? []).map((x) => <div key={x.id} className="row spread lined"><div><b>{x.full_name}</b> <span className="muted">{x.position}</span></div>{x.is_authorised_signatory && <Badge status="VERIFIED" label="Signatory" />}</div>)}
      {editable && (
        <form onSubmit={add}>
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
  const [years, setYears] = useState(1);
  const [docType, setDocType] = useState(member?.category === "PUBLISHER" ? "BUSINESS_REG" : "ID");

  if (!member) return <Loading />;
  if (member.legacy_import && member.status === "PENDING_PAYMENT") return <><PageHead title="My membership" /><ActivationCard /></>;
  const editable = member.status === "DRAFT" || member.status === "PENDING_PAYMENT" || member.status === "REJECTED";
  const sentBack = member.status === "REJECTED";
  const nrc = member.category !== "PUBLISHER" && !["PASSPORT", "OTHER"].includes(form.national_id_type ?? "");
  const has = (t: string) => (docs.data ?? []).some((x) => x.doc_type === t);
  const needed = member.still_needed ?? [];
  const canFill = member.can_fill ?? [];  // an active member adds what is blank; ZAMCOPS changes the rest
  const open = (k: string) => editable || canFill.includes(k);
  const wanted = NEEDED_DOCS.filter(([v]) => needed.includes(DOC_KEYS[v]));
  const late = member.status === "ACTIVE" && wanted.length > 0;
  const kind = late ? (wanted.some(([v]) => v === docType) ? docType : wanted[0][0]) : docType === "ID_BACK" && !nrc ? "ID" : docType;
  const fields = fieldsFor(member.category);

  async function save(e?: React.FormEvent) {
    e?.preventDefault();
    setBusy(true); setErrs({}); setMsg(null);
    try {
      const body: Record<string, unknown> = Object.fromEntries(Object.entries(form).filter(([k, v]) => editable || (canFill.includes(k) && v.trim())));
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
      const res = await post<Payment | { submitted: true; status: string }>("/me/submit/", { years });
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
      const p = await post<Payment>("/me/renew/", { years });
      await startPayment(p.reference);
    } catch (err) { setMsg({ kind: "red", text: err instanceof Error ? err.message : "Could not start renewal." }); }
  }

  async function addDoc(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.set("doc_type", kind);
    fd.set("file", file);
    try { await upload("/me/documents/", fd); await docs.reload(); await refresh(); setMsg({ kind: "green", text: `${file.name} uploaded.` }); if (kind === "ID" && nrc && !has("ID_BACK")) setDocType("ID_BACK"); }
    catch (err) { setMsg({ kind: "red", text: err instanceof Error ? err.message : "Upload failed." }); }
  }

  const canRenew = member.status === "ACTIVE" || member.status === "LAPSED";
  const issued = member.status === "ACTIVE" || member.status === "LAPSED" || member.status === "SUBMITTED";
  const dl = (path: string, name: string) => download(path, name).catch((e) => setMsg({ kind: "red", text: e.message }));
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>{member.category_label} membership</h1></div>
          <div className="fig mn num">{issued ? (member.member_number ?? "Applicant") : "Not yet a member"}</div>
          <div className="s">{issued ? (member.expires_on ? `Valid until ${date(member.expires_on)}` : "Your number is given when ZAMCOPS approves your first work.") : editable ? "Details, documents, then pay." : ""}</div>
        </div>
        <div className="stats">
          <div><span>Status</span><b><Badge status={member.status} label={member.status_label} /></b></div>
          {member.joined_on && <div><span>Registered with ZAMCOPS</span><b className="num">{date(member.joined_on)}</b></div>}
          {issued && member.registered_on && member.registered_on !== member.joined_on && <div><span>On the portal since</span><b className="num">{date(member.registered_on)}</b></div>}
          {issued && member.expires_on && <div><span>Valid until</span><b className="num">{date(member.expires_on)}</b></div>}
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        {!member.has_signature && <Alert><b>Sign your application.</b> Draw your signature below. Your application form is only issued once it is signed, and it is signed onto your Deed of Assignment too.</Alert>}
        {member.status === "REJECTED" && <Alert kind="red"><b>ZAMCOPS needs you to correct something.</b> {member.rejection_reason || "Contact ZAMCOPS for details."} Then press Send again at the bottom of this page. You do not pay again.</Alert>}
        {issued && (
          <div className="tools above">
            {member.status === "ACTIVE" && <button className="btn" disabled={!member.has_photo} title={member.has_photo ? "" : "Add your photo first"} onClick={() => dl("/me/card.pdf", "ZAMCOPS-ID-card.pdf")}>Download ID card</button>}
            {member.status === "ACTIVE" && <button className="btn ghost" onClick={() => dl("/me/certificate.pdf", "ZAMCOPS-certificate.pdf")}>Download certificate</button>}
            <button className="btn ghost" disabled={!member.has_signature} title={member.has_signature ? "" : "Sign first"} onClick={() => dl("/me/application.pdf", "ZAMCOPS-application-form.pdf")}>Application form</button>
            {canRenew && member.category !== "PUBLISHER" && <button className="btn ghost" onClick={renew}>Renew membership</button>}
          </div>
        )}
        {canRenew && member.category === "PUBLISHER" && (
          <div className="stack above">
            <YearsPicker id="ry" renewal value={years} onChange={setYears} />
            <div><button className="btn ghost" onClick={renew}>Renew membership</button></div>
          </div>
        )}
        {member.full_member_on && member.status_label === "Candidate" && <p className="muted">As a candidate you are a member: you collect your royalties and can attend general meetings. From {date(member.full_member_on)} you are a full member, and can also vote and stand in elections.</p>}
      </section>

      <section className="panel">
      <section className="card ipi-card">
        <div className="kv-k">IPI number</div>
        {member.ipi_number ? <><b className="num">{member.ipi_number}</b><small className="muted">Issued by ZAMCOPS{member.ipi_issued_at ? ` · ${date(member.ipi_issued_at)}` : ""}</small></>
          : <small className="muted">ZAMCOPS gives you your IPI number after your first song is approved. It will show here.</small>}
      </section>
      <section className="card" id="photo">
        <h2>Your ID card</h2>
        <p className="muted small under">{member.has_photo ? "This is how your card will look." : "Add a clear, front-facing photo of yourself. It is printed on your membership ID card."} Your photo is private: only you and ZAMCOPS staff can see it.</p>
        <div className="row gap-4.5 items-end">
          <MemberCard member={member} />
          <PhotoUpload member={member} onDone={refresh} />
        </div>
      </section>
      <section className="card" id="signature">
        <h2>Your signature</h2>
        <p className="muted small under">Draw it once.</p>
        <SignaturePad has={member.has_signature} onDone={refresh} />
      </section>
      </section>

      <section className="panel">
      <form onSubmit={save} className="card" id="details">
        <h2>Your details</h2>
        {member.missing.length > 0 && editable && <Alert>To apply you still need: <b>{member.missing.map(human).join(", ")}</b>.</Alert>}
        {needed.length > 0 && <Alert>ZAMCOPS still needs: <b>{needed.map(human).join(", ")}</b>. Add them on this page.</Alert>}
        <div className="grid g2">
          {fields.map((f) => (
            <Field key={f.k} label={f.label} htmlFor={`f-${f.k}`} hint={f.hint} error={errs[f.k]}>
              {f.options ? (
                <select id={`f-${f.k}`} className="input" disabled={!open(f.k)} value={form[f.k] ?? ""} onChange={(e) => setForm({ ...form, [f.k]: e.target.value })}><option value="">Select…</option>{f.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              ) : f.area ? (
                <textarea id={`f-${f.k}`} className="input" disabled={!open(f.k)} value={form[f.k] ?? ""} onChange={(e) => setForm({ ...form, [f.k]: e.target.value })} />
              ) : (
                <input id={`f-${f.k}`} className="input" type={f.type ?? "text"} inputMode={f.type === "tel" ? "tel" : undefined} disabled={!open(f.k)} value={form[f.k] ?? ""} onChange={(e) => setForm({ ...form, [f.k]: e.target.value })} />
              )}
            </Field>
          ))}
        </div>
        {(editable || canFill.length > 0) && <button className="btn ghost" disabled={busy}>{busy ? "Saving…" : "Save details"}</button>}
        {!editable && <p className="muted small">{canFill.length > 0 ? "Fill in what is blank. To change anything already here, contact ZAMCOPS." : "To change these, contact ZAMCOPS."}</p>}
      </form>

      </section>

      <section className="panel">
      <section className="card">
        <h2>Supporting documents</h2>
        <p className="muted small under">PDF or photo. Private.{nrc ? " Add both sides of your NRC: the front, then the back." : ""}</p>
        {docs.loading ? <Loading /> : docs.error ? <LoadError message={docs.error} retry={docs.reload} /> : (docs.data ?? []).length === 0 ? <p className="muted">Nothing uploaded yet.</p> : (
          <ul className="feed">{docs.data!.map((d) => <li key={d.id}><span className="dot" /><div><b>{d.doc_type_label}</b><div className="small muted">{date(d.uploaded_at)}</div></div><Badge status={d.review} /></li>)}</ul>
        )}
        {(editable || member.status === "SUBMITTED" || late) && (
          <div className="row above">
            <select className="input w-auto" aria-label="Document type" value={kind} onChange={(e) => setDocType(e.target.value)}>
              {(late ? wanted : nrc ? NRC_TYPES : DOC_TYPES[member.category === "PUBLISHER" ? "PUBLISHER" : "PERSON"]).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <label className="btn ghost">Choose file<input type="file" hidden accept=".pdf,.jpg,.jpeg,.png" onChange={addDoc} /></label>
          </div>
        )}
      </section>

      {member.category === "PUBLISHER" && <Representatives editable={editable || needed.includes("representatives")} onChange={() => void refresh()} />}

      </section>

      {editable && (
        <section className="panel">
          <h2 className="panel-title">{sentBack ? "Send it again" : "Apply"}</h2>
          <p className="muted">{sentBack ? "Your fee is already paid. Correct what ZAMCOPS asked for, then send your application again." : "Submitting saves your details and takes you to pay the registration fee. Your application goes to ZAMCOPS once payment is confirmed."}</p>
          {applyErr && <Alert kind="red">{applyErr}</Alert>}
          {member.category === "PUBLISHER" && !member.existing_member && !sentBack && <YearsPicker id="ay" value={years} onChange={setYears} />}
          <button className="btn" onClick={apply} disabled={busy || member.missing.length > 0}>
            {sentBack ? "Send again" : member.status === "PENDING_PAYMENT" ? "Continue to payment" : "Submit and pay"}
          </button>
          {member.missing.length > 0 && <p className="small muted">Complete the details above first.</p>}
        </section>
      )}
    </div>
  );
}
