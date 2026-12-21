"use client";
import { useState } from "react";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { download } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { MemberDoc, Payment, Work } from "@/lib/types";
import Link from "next/link";

function Row({ mark, title, sub, children }: { mark: string; title: string; sub: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="pf-item">
      <span className="pf-thumb coin" aria-hidden>{mark}</span>
      <span><b>{title}</b><small>{sub}</small></span>
      {children}
    </div>
  );
}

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
  const approved = (works.data ?? []).filter((w) => w.status === "APPROVED");
  const active = member?.status === "ACTIVE";
  const signed = !!member?.has_signature;
  const ready = (signed ? 1 : 0) + (active ? 1 : 0) + (active && signed ? 1 : 0) + approved.length + receipts.length;
  const get = (path: string, name: string) => () => download(path, name).catch((e) => setErr(e.message));
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Documents</b></div>
          <div className="fig num">{ready}</div>
          <div className="s">{ready === 1 ? "document is ready for you." : "documents are ready for you."} Filled in from your details, plus your receipts and files.</div>
          <button className="st-card-btn" style={{ border: 0, cursor: "pointer" }} onClick={() => download("/me/documents.zip", "ZAMCOPS-my-documents.zip").then((m) => setNote(m ? `Not included yet: ${m}` : "")).catch((e) => setErr(e.message))}>Download all as a zip</button>
        </div>
        {err && <Alert kind="red">{err}</Alert>}
        {note && <Alert>{note}</Alert>}
      </section>

      <section className="phone">
        <div className="pf-head"><h2>Your four documents</h2></div>
        <Row mark="1" title="Application form" sub={signed ? "Filled in from your details and signed." : <>Sign it first: <Link href="/membership#signature">add your signature</Link>.</>}>
          {signed && <button className="pf-buy" onClick={get("/me/application.pdf", "ZAMCOPS-application-form.pdf")}>Download</button>}
        </Row>
        <Row mark="2" title="Membership certificate" sub={active ? "Your certificate of membership." : "Issued once your membership is approved."}>
          {active && <button className="pf-buy" onClick={get("/me/certificate.pdf", "ZAMCOPS-certificate.pdf")}>Download</button>}
        </Row>
        <Row mark="3" title="Deed of Assignment" sub={!active ? "Issued once your membership is approved." : !signed ? <>Add your signature first in <Link href="/membership">My Membership</Link>.</> : "Your mandate to ZAMCOPS, with your signature."}>
          {active && signed && <button className="pf-buy" onClick={get("/me/deed.pdf", "ZAMCOPS-deed-of-assignment.pdf")}>Download</button>}
        </Row>
        <Row mark="4" title="Clearance letters" sub={approved.length === 0 ? "Appears when a work you registered is approved." : `${approved.length} approved ${approved.length === 1 ? "work" : "works"}`} />
        {approved.map((w) => (
          <Row key={w.id} mark="·" title={w.title} sub={<span className="num">{w.reference}</span>}>
            <button className="pf-buy mute" onClick={get(`/works/${w.id}/clearance.pdf`, `ZAMCOPS-clearance-${w.reference}.pdf`)}>Download</button>
          </Row>
        ))}
      </section>

      <section className="phone">
        <div className="pf-head"><h2>Receipts</h2></div>
        {receipts.length === 0 ? <p className="st-empty">Receipts appear after a payment is confirmed.</p> : receipts.map((p) => (
          <Row key={p.reference} mark="K" title={p.purpose_label} sub={<span className="num">{p.reference} · {date(p.verified_at)}</span>}>
            <button className="pf-buy mute" onClick={get(`/payments/${p.reference}/receipt.pdf`, `receipt-${p.reference}.pdf`)}>Download</button>
          </Row>
        ))}
        <div className="pf-head"><h2>Supplied documents</h2></div>
        <p className="st-empty">Stored privately. Opened only by authorised ZAMCOPS staff.</p>
        {(docs.data ?? []).length === 0 ? <p className="st-empty">Nothing uploaded yet. Add documents from <Link href="/membership">My Membership</Link>.</p> : (
          docs.data!.map((d) => (
            <Row key={d.id} mark="↑" title={d.doc_type_label} sub={`Uploaded ${date(d.uploaded_at)}`}><Badge status={d.review} /></Row>
          ))
        )}
      </section>
    </div>
  );
}
