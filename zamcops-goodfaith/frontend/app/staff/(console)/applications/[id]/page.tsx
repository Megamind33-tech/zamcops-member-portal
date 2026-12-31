"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Alert, Badge, Field, Loading, LoadError } from "@/components/ui";
import { KV, ReasonButton } from "@/components/StaffUi";
import { openFile, post } from "@/lib/api";
import { date, kwacha } from "@/lib/format";
import { MemberWorks } from "@/components/WorkEdit";
import { useApi } from "@/lib/hooks";
import { useStaff } from "@/lib/staff";

type D = {
  needs_id_back: boolean; sources: { rows: { label: string; wipo: string; wipo_keeps: boolean; kyc: string; now: string; differ: boolean }[]; wipo: boolean; kyc: boolean; has_kyc: boolean; kyc_on: string | null } | null; still_needed: string[]; fee_paid: boolean; can_activate: boolean; works_to_review: { id: number; title: string; reference: string }[];
  id: number; name: string; category: string; category_label: string; status: string; status_label: string; member_number: string | null; email: string; phone: string; physical_address: string;
  postal_address: string; nationality: string; date_of_birth: string | null; national_id_type: string; national_id_number: string; ipi_number: string; can_issue_ipi: boolean; biography: string; author_category: string;
  registration_number: string; contact_person: string; stage_name: string; rejection_reason: string; missing: string[]; works_waiting: number; joined_on: string | null; joined_wrong: string | null; registered_on: string | null; expires_on: string | null;
  has_photo: boolean; has_signature: boolean; documents: { id: number; type_label: string; review: string; uploaded_at: string }[]; representatives: { name: string; position: string; phone: string }[];
  payments: { reference: string; purpose: string; amount: string; status: string; status_label: string }[]; possible_duplicates: { id: number; name: string; member_number: string | null; status: string }[];
  works_count?: number; wipo?: { linked: boolean; works: number; names: string[]; lines: number; total: string; open: number; claimed: number };
};

/** ZAMCOPS issues IPI numbers; members never type their own. Replacing an issued number needs a reason. */
function IssueIpi({ id, current, onDone, onError }: { id: number; current: string; onDone: (t: string) => void; onError: (t: string) => void }) {
  const [v, setV] = useState(""); const [reason, setReason] = useState(""); const [open, setOpen] = useState(!current);
  if (!open) return <div className="row spread"><span><b className="num">{current}</b> <span className="muted">issued</span></span><button className="btn small ghost" onClick={() => setOpen(true)}>Replace</button></div>;
  return (
    <div className="stack">
      <div className="row tight">
        <input className="input num max-w-50" aria-label="IPI number to issue" placeholder="00012345624" value={v} onChange={(e) => setV(e.target.value)} />
        <button className="btn small" disabled={!v.trim() || (!!current && !reason.trim())} onClick={() => post(`/staff/members/${id}/ipi/`, { ipi_number: v, reason }).then(() => { setOpen(false); setV(""); onDone("IPI number issued. The member has been told."); }).catch((x) => onError(x.message))}>{current ? "Replace IPI" : "Issue IPI"}</button>
        {current && <button className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button>}
      </div>
      {current && <input className="input" aria-label="Reason for replacing" placeholder="Why is it being replaced?" value={reason} onChange={(e) => setReason(e.target.value)} />}
    </div>
  );
}

/** After approval a member cannot edit their name, so ZAMCOPS corrects it here. It needs a reason, and the member is told. */
function CorrectName({ id, legal, stage, onDone }: { id: number; legal: string; stage: string; onDone: () => void }) {
  const [open, setOpen] = useState(false); const [f, setF] = useState({ legal_name: legal, stage_name: stage, reason: "" });
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  if (!open) return <div className="row"><button className="btn small ghost" onClick={() => setOpen(true)}>Correct the name</button></div>;
  async function save(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try { await post(`/staff/members/${id}/name/`, f); setOpen(false); onDone(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not save. Try again."); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={save}>
      {err && <Alert kind="red">{err}</Alert>}
      <Field label="Legal name" htmlFor="ln" hint="As on their ID. It prints on their card and certificates."><input id="ln" className="input" maxLength={200} value={f.legal_name} onChange={(e) => setF({ ...f, legal_name: e.target.value })} /></Field>
      <Field label="Stage name" htmlFor="sn" hint="Optional"><input id="sn" className="input" maxLength={200} value={f.stage_name} onChange={(e) => setF({ ...f, stage_name: e.target.value })} /></Field>
      <Field label="Why is it being corrected?" htmlFor="nr"><input id="nr" className="input" maxLength={200} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>
      <div className="row"><button className="btn small" disabled={busy || !f.legal_name.trim() || !f.reason.trim()}>{busy ? "Saving…" : "Save name"}</button><button type="button" className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button></div>
    </form>
  );
}

export default function Application() {
  const { me } = useStaff();
  const { id } = useParams<{ id: string }>();
  const { data: d, error, loading, reload } = useApi<D>(`/staff/applications/${id}/`);
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  if (loading) return <Loading />;
  if (error || !d) return <LoadError message={error} retry={reload} />;
  const run = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); setMsg({ kind: "green", text: ok }); await reload(); } catch (e) { setMsg({ kind: "red", text: e instanceof Error ? e.message : "Failed" }); } };
  const person = d.category !== "PUBLISHER";
  const canDecide = d.status === "SUBMITTED" && !!me?.areas.applications;
  const files = [
    ...(d.has_photo ? [{ path: `/staff/files/member-photo/${id}/`, title: "Member photo" }] : []), ...(d.has_signature ? [{ path: `/staff/files/member-signature/${id}/`, title: "Signature" }] : []),
    ...d.documents.map((x) => ({ path: `/staff/files/member-document/${x.id}/`, title: x.type_label })),
  ];
  const unchecked = d.documents.filter((x) => x.review === "PENDING").length;
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          {me?.areas.applications ? <Link className="back" href="/staff/applications">All applications</Link> : <Link className="back" href="/staff/members">All members</Link>}
          <div className="row"><b>Application</b><Badge status={d.status} label={d.status_label} /></div>
          <h1 className="fig mn">{d.name}</h1>
          <div className="s">{d.category_label}{d.member_number ? " · " + d.member_number : ""}</div>
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        {d.possible_duplicates.length > 0 && <Alert kind="red"><b>Possible duplicate.</b> Same name and {person ? "date of birth" : "phone"} as: {d.possible_duplicates.map((x) => `${x.name}${x.member_number ? ` (${x.member_number})` : ""} — ${x.status}`).join("; ")}. Check before approving their works.</Alert>}
        {d.rejection_reason && <Alert><b>Sent back:</b> {d.rejection_reason}</Alert>}
        {d.missing.length > 0 && <Alert>Application incomplete: {d.missing.join(", ")}.</Alert>}
      </section>

      {d.still_needed.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h2>Still needed from this member</h2></div>
          <p>{d.still_needed.join(", ")}.</p>
          <p className="muted small">The portal emails them by itself: the night after it finds something missing, then a week and two weeks later. They can add only what is blank or was refused.</p>
          {d.fee_paid && <div className="row"><button className="btn ghost" onClick={() => run(() => post(`/staff/applications/${id}/ask-details/`), "Asked. They have an email and a notice in the portal.")}>Ask them now</button></div>}
        </section>
      )}
      {d.can_activate && (
        <section className="panel">
          <div className="panel-head"><h2>Activate this member</h2></div>
          <p>They were already on the ZAMCOPS register, and have paid. This normally happens by itself when the payment is confirmed. Activating gives them their member number.</p>
          <div className="row"><button className="btn" onClick={() => run(() => post(`/staff/members/${id}/activate/`), "Active. The member has been told.")}>Activate</button></div>
        </section>
      )}
      {canDecide && (
        <section className="panel">
          <div className="panel-head"><h2>Give membership</h2></div>
          <p>Approve their first work and they become a member straight away, with a number. There is no separate button to press.</p>
          <div className="row spread lined"><span><b>Registration fee</b></span><Badge status={d.fee_paid ? "VERIFIED" : "PENDING"} label={d.fee_paid ? "Paid" : "Not paid"} /></div>
          <div className="row spread lined"><span><b>Documents</b></span><Badge status={unchecked || d.needs_id_back ? "PENDING" : "VERIFIED"} label={unchecked ? `${unchecked} to check` : d.needs_id_back ? "NRC back missing" : "Checked"} /></div>
          {d.works_to_review.map((w) => <div key={w.id} className="row spread lined"><span><b>{w.title}</b> <span className="muted num">{w.reference}</span></span><Link className="btn small" href={`/staff/works/${w.id}`}>Review work</Link></div>)}
          {d.works_to_review.length === 0 && <div className="row spread lined"><span><b>First work</b> <span className="muted">{d.works_waiting > 0 ? "sent in. A repertoire officer needs to review it" : "they have not sent one in yet"}</span></span><Badge status="PENDING" label="Waiting" /></div>}
          <div className="row above">
            <ReasonButton label="Send back" prompt="What must they correct? (the member will see this)" onSubmit={(reason) => run(() => post(`/staff/applications/${id}/reject/`, { reason }), "Sent back. The member was told what to correct.")} />
          </div>
        </section>
      )}
      {d.status === "REJECTED" && d.fee_paid && !!me?.areas.applications && (
        <section className="panel">
          <div className="panel-head"><h2>Sent back to the member</h2></div>
          <p>They can correct it and send it again without paying again. If you sent it back by mistake, open it again here.</p>
          <div className="row"><button className="btn" onClick={() => run(() => post(`/staff/applications/${id}/reopen/`), "Open again. The member has been told.")}>Open it again</button></div>
        </section>
      )}

      <section className="panel">
        <div className="panel-head"><h2>Identity (KYC)</h2></div>
        <div className="grid g3">
          <KV k="Legal name">{d.name}</KV>
          <KV k="Registered with ZAMCOPS">{d.joined_on ? date(d.joined_on) : d.joined_wrong ? <Badge status="PENDING" label={`WIPO Connect says ${date(d.joined_wrong)}, which cannot be right`} /> : <span className="muted">{d.wipo?.linked ? "No date in WIPO Connect" : "Not recorded"}</span>}</KV>
          {d.registered_on && d.registered_on !== d.joined_on && <KV k="On the portal since">{date(d.registered_on)}</KV>}
          {person && <KV k="Date of birth">{date(d.date_of_birth)}</KV>}
          {person && <KV k={`${d.national_id_type || "ID"} number`}>{d.national_id_number && <span className="num">{d.national_id_number}</span>}</KV>}
          {!person && <KV k="Registration number">{d.registration_number}</KV>}
          {!person && <KV k="Contact person">{d.contact_person}</KV>}
          <KV k="Phone">{d.phone}</KV><KV k="Email">{d.email}</KV><KV k="Nationality">{d.nationality}</KV>
          <KV k="Address">{d.physical_address}</KV>{d.postal_address && <KV k="Postal address">{d.postal_address}</KV>}{d.stage_name && <KV k="Stage name">{d.stage_name}</KV>}
          {d.author_category && <KV k="Writes">{d.author_category}</KV>}
        </div>
        <CorrectName key={d.name + d.stage_name} id={Number(id)} legal={d.name} stage={d.stage_name} onDone={() => run(async () => {}, "Name corrected. The member has been told.")} />
      </section>

      {d.sources && d.sources.rows.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h2>Where these details come from</h2></div>
          <p className="muted small">{!d.sources.kyc ? "The portal keeps the KYC form's answer where there is one, and WIPO Connect's where there is not." : d.sources.has_kyc ? `KYC form filled in${d.sources.kyc_on ? ` on ${date(d.sources.kyc_on)}` : ""}. Its answers are used first, and WIPO Connect fills in the rest.` : "No KYC form from this member, so the portal uses what WIPO Connect holds."}</p>
          <table className="table">
            <thead><tr><th>Detail</th>{d.sources.wipo && <th>WIPO Connect</th>}{d.sources.kyc && <th>KYC form</th>}<th>In the portal</th></tr></thead>
            <tbody>{d.sources.rows.map((r) => {
              const show = (v: string) => (v ? <span className="wrap-anywhere">{r.label === "Date of birth" ? date(v) : v}</span> : <span className="muted">—</span>);
              return (
                <tr key={r.label}>
                  <td data-label="Detail"><b>{r.label}</b>{r.differ && <> <Badge status="PENDING" label="Different" /></>}</td>
                  {d.sources!.wipo && <td data-label="WIPO Connect">{!r.wipo && !r.wipo_keeps ? <span className="muted">Not kept there</span> : show(r.wipo)}</td>}
                  {d.sources!.kyc && <td data-label="KYC form">{show(r.kyc)}</td>}
                  <td data-label="In the portal">{show(r.now)}</td>
                </tr>);
            })}</tbody>
          </table>
        </section>
      )}

      <section className="panel">
        <div className="panel-head"><h2>IPI number</h2></div>
        {d.can_issue_ipi ? <IssueIpi key={d.ipi_number} id={Number(id)} current={d.ipi_number} onDone={(t) => run(async () => {}, t)} onError={(t) => setMsg({ kind: "red", text: t })} />
          : <p className="muted">Not issued yet. You can issue it once this member has an approved single or album.</p>}
      </section>

      {d.wipo && (
        <section className="panel">
          <div className="panel-head"><h2>WIPO Connect</h2></div>
          {d.wipo.linked ? (
            <div className="stack">
              <p className="small">Linked as {d.wipo.names.join(", ")}.</p>
              <p className="small muted">{d.wipo.lines} past statement line(s) · K{d.wipo.total}{d.wipo.open ? ` · ${d.wipo.open} not answered` : ""}{d.wipo.claimed ? ` · ${d.wipo.claimed} claimed` : ""}</p>
            </div>
          ) : <p className="small muted">Not linked yet. Link this member under <Link href="/staff/wipo">WIPO Connect</Link> so they see their past statements.</p>}
        </section>
      )}

      <MemberWorks id={id} />

      <section className="panel">
        <div className="panel-head"><h2>Documents</h2></div>
        <div className="row spread lined"><span><b>Member photo</b> <span className="muted">{d.has_photo ? "printed on the ID card" : "not added yet"}</span></span>{d.has_photo && <button className="btn small ghost" onClick={() => openFile(`/staff/files/member-photo/${id}/`, undefined, files)}>View</button>}</div>
        <div className="row spread lined"><span><b>Signature</b> <span className="muted">{d.has_signature ? "drawn by the member for the application and deed" : "not drawn yet"}</span></span>{d.has_signature && <button className="btn small ghost" onClick={() => openFile(`/staff/files/member-signature/${id}/`, undefined, files)}>View</button>}</div>
        {d.needs_id_back && d.documents.length > 0 && <div className="row spread lined"><span><b>NRC back</b> <span className="muted">not sent by the member</span></span>{!!me?.areas.applications && ["SUBMITTED", "ACTIVE"].includes(d.status) && <button className="btn small ghost" onClick={() => run(() => post(`/staff/applications/${id}/ask-id-back/`), "The member has been asked to add the back of their NRC.")}>Ask for it</button>}</div>}
        {d.documents.length === 0 ? <Alert kind="red">No documents uploaded.</Alert> : d.documents.map((x) => (
          <div key={x.id} className="row spread lined">
            <div><b>{x.type_label}</b><div className="small muted">Uploaded {date(x.uploaded_at)}</div></div>
            <div className="row tight">
              <Badge status={x.review} />
              <button className="btn small ghost" onClick={() => openFile(`/staff/files/member-document/${x.id}/`, undefined, files)}>View</button>
              {(canDecide || (x.review === "PENDING" && !!me?.areas.applications)) && <><button className="btn small ghost" onClick={() => run(() => post(`/staff/documents/${x.id}/review/`, { review: "VERIFIED" }), "Marked verified.")}>Verify</button><button className="btn small danger" onClick={() => run(() => post(`/staff/documents/${x.id}/review/`, { review: "REJECTED" }), "Marked rejected.")}>Reject</button></>}
              {x.review !== "VERIFIED" && !!me?.areas.applications && <button className="btn small ghost" onClick={() => { if (window.confirm(`Delete ${x.type_label}? The file is removed for good and the member is asked for a new one.`)) void run(() => post(`/staff/documents/${x.id}/delete/`), "Deleted. The member has been told to add a new one."); }}>Delete</button>}
            </div>
          </div>))}
      </section>

      {d.representatives.length > 0 && <section className="panel"><div className="panel-head"><h2>Representatives</h2></div>{d.representatives.map((r, i) => <div key={i}><b>{r.name}</b> <span className="muted">{r.position} · {r.phone}</span></div>)}</section>}

      <section className="panel">
        <div className="panel-head"><h2>Payments</h2></div>
        {d.payments.length === 0 ? <p className="muted">None.</p> : d.payments.map((p) => <div key={p.reference} className="row spread lined"><span><b>{p.purpose}</b> <span className="muted num">{p.reference}</span></span><span className="row"><span className="num">{kwacha(p.amount)}</span><Badge status={p.status} label={p.status_label} /></span></div>)}
      </section>
    </div>
  );
}
