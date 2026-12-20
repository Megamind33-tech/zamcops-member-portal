"use client";
import { useState } from "react";
import { Alert, Badge, Empty, Loading, LoadError, PageHead } from "@/components/ui";
import { download } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { MemberDoc, Payment, Work } from "@/lib/types";
import Link from "next/link";

export default function Documents() {
  const { member } = useSession();
  const docs = useApi<MemberDoc[]>("/me/documents/");
  const pays = useApi<Payment[]>("/payments/");
  const works = useApi<Work[]>(member?.status === "ACTIVE" ? "/works/" : null);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  if (docs.loading || pays.loading) return <Loading />;
  if (docs.error || pays.error) return <LoadError message={docs.error || pays.error} retry={() => { void docs.reload(); void pays.reload(); }} />;
  const receipts = (pays.data ?? []).filter((p) => p.has_receipt);
  return (
    <>
      <PageHead title="Documents" lead="Your four ZAMCOPS documents, filled in for you, and the receipts and files you have supplied." />
      {err && <Alert kind="red">{err}</Alert>}
      {note && <Alert>{note}</Alert>}
      <div className="row" style={{ marginBottom: 14 }}>
        <button className="btn copper" onClick={() => download("/me/documents.zip", "ZAMCOPS-my-documents.zip").then((m) => setNote(m ? `Not included yet: ${m}` : "")).catch((e) => setErr(e.message))}>Download all my documents</button>
        <span className="small muted">One zip with every document that is ready for you.</span>
      </div>
      <div className="grid g2" style={{ alignItems: "start" }}>
        <section className="card">
          <h2>1 · Application form</h2>
          <p className="muted small" style={{ marginTop: -6 }}>The society&apos;s own form, filled in from your details{member?.has_signature ? " and signed" : ""}.</p>
          {member?.has_signature
            ? <button className="btn copper" onClick={() => download("/me/application.pdf", "ZAMCOPS-application-form.pdf").catch((e) => setErr(e.message))}>Download application form</button>
            : <p className="muted" style={{ marginBottom: 0 }}>Sign it first: <Link href="/membership#signature"><b>add your signature</b></Link>. The form is only issued signed.</p>}
        </section>
        <section className="card">
          <h2>2 · Membership certificate</h2>
          {member?.status === "ACTIVE" ? <button className="btn copper" onClick={() => download("/me/certificate.pdf", "ZAMCOPS-certificate.pdf").catch((e) => setErr(e.message))}>Download membership certificate</button> : <p className="muted">Issued once your membership is approved.</p>}
        </section>
        <section className="card">
          <h2>3 · Deed of Assignment</h2>
          <p className="muted small" style={{ marginTop: -6 }}>Your mandate to ZAMCOPS, on the society&apos;s own deed, with your signature.</p>
          {member?.status !== "ACTIVE" ? <p className="muted">Issued once your membership is approved.</p> : !member.has_signature ? <p className="muted">Add your signature first in <Link href="/membership"><b>My Membership</b></Link>.</p> :
            <button className="btn copper" onClick={() => download("/me/deed.pdf", "ZAMCOPS-deed-of-assignment.pdf").catch((e) => setErr(e.message))}>Download Deed of Assignment</button>}
        </section>
        <section className="card">
          <h2>4 · Clearance letters</h2>
          <p className="muted small" style={{ marginTop: -6 }}>One for each work ZAMCOPS has approved.</p>
          {(works.data ?? []).filter((w) => w.status === "APPROVED").length === 0 ? <p className="muted">Appears when a work you registered is approved.</p> :
            (works.data ?? []).filter((w) => w.status === "APPROVED").map((w) => (
              <div key={w.id} className="row spread" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}>
                <div><b>{w.title}</b><div className="small muted num">{w.reference}</div></div>
                <button className="btn small ghost" onClick={() => download(`/works/${w.id}/clearance.pdf`, `ZAMCOPS-clearance-${w.reference}.pdf`).catch((e) => setErr(e.message))}>Download</button>
              </div>))}
        </section>
        <section className="card">
          <h2>Receipts</h2>
          {receipts.length === 0 ? <p className="muted">Receipts appear after a payment is confirmed.</p> : receipts.map((p) => (
            <div key={p.reference} className="row spread" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}>
              <div><b>{p.purpose_label}</b><div className="small muted num">{p.reference} · {date(p.verified_at)}</div></div>
              <button className="btn small ghost" onClick={() => download(`/payments/${p.reference}/receipt.pdf`, `receipt-${p.reference}.pdf`).catch((e) => setErr(e.message))}>Download</button>
            </div>
          ))}
        </section>
      </div>
      <section className="card" style={{ marginTop: 16 }}>
        <h2>Supplied documents</h2>
        <p className="muted small" style={{ marginTop: -6 }}>Stored privately. Opened only by authorised ZAMCOPS staff.</p>
        {(docs.data ?? []).length === 0 ? <Empty title="Nothing uploaded">Add documents from My Membership.</Empty> : (
          <ul className="feed">{docs.data!.map((d) => <li key={d.id}><span className="dot" /><div><b>{d.doc_type_label}</b><div className="small muted">Uploaded {date(d.uploaded_at)}</div></div><Badge status={d.review} /></li>)}</ul>
        )}
      </section>
    </>
  );
}
