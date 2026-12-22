"use client";
import { IconFile } from "@/components/icons";
import { useState } from "react";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { download } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Album, MemberDoc, Payment, Work } from "@/lib/types";
import Link from "next/link";

function Row({ title, sub, children }: { title: string; sub: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="entry">
      <span className="thumb coin" aria-hidden><IconFile /></span>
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
  const albums = useApi<Album[]>(member?.status === "ACTIVE" ? "/albums/" : null);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  if (docs.loading || pays.loading) return <Loading />;
  if (docs.error || pays.error) return <LoadError message={docs.error || pays.error} retry={() => { void docs.reload(); void pays.reload(); }} />;
  const receipts = (pays.data ?? []).filter((p) => p.has_receipt);
  const approved = (works.data ?? []).filter((w) => w.status === "APPROVED");
  const letters = (albums.data ?? []).filter((a) => a.letter);
  const active = member?.status === "ACTIVE";
  const signed = !!member?.has_signature;
  const ready = (signed ? 1 : 0) + (active ? 1 : 0) + (active && signed ? 1 : 0) + letters.length + approved.length + receipts.length;
  const get = (path: string, name: string) => () => download(path, name).catch((e) => setErr(e.message));
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Documents</h1></div>
          <div className="fig num">{ready}</div>
          <div className="s">{ready === 1 ? "document is ready for you." : "documents are ready for you."}</div>
          <button className="btn" onClick={() => download("/me/documents.zip", "ZAMCOPS-my-documents.zip").then((m) => setNote(m ? `Not included yet: ${m}` : "")).catch((e) => setErr(e.message))}>Download all as a zip</button>
        </div>
        {err && <Alert kind="red">{err}</Alert>}
        {note && <Alert>{note}</Alert>}
      </section>

      <section className="panel">
        <div className="panel-head"><h2>Your four documents</h2></div>
        <Row title="Application form" sub={signed ? "Filled in from your details and signed." : <>Sign it first: <Link href="/membership#signature">add your signature</Link>.</>}>
          {signed && <button className="btn small" onClick={get("/me/application.pdf", "ZAMCOPS-application-form.pdf")}>Download</button>}
        </Row>
        <Row title="Membership certificate" sub={active ? "Your certificate of membership." : "Issued once your membership is approved."}>
          {active && <button className="btn small" onClick={get("/me/certificate.pdf", "ZAMCOPS-certificate.pdf")}>Download</button>}
        </Row>
        <Row title="Deed of Assignment" sub={!active ? "Issued once your membership is approved." : !signed ? <>Add your signature first in <Link href="/membership">My Membership</Link>.</> : "Your mandate to ZAMCOPS, with your signature."}>
          {active && signed && <button className="btn small" onClick={get("/me/deed.pdf", "ZAMCOPS-deed-of-assignment.pdf")}>Download</button>}
        </Row>
        <Row title="Clearance letters" sub={approved.length === 0 ? "Appears when a work you registered is approved." : `${approved.length} approved ${approved.length === 1 ? "work" : "works"}`} />
        {letters.map((a) => (
          <Row key={a.reference} title={a.title} sub={<>Whole album, <span className="num">{a.reference}</span></>}>
            <button className="btn small ghost" onClick={get(`/albums/${a.id}/clearance.pdf`, `ZAMCOPS-clearance-${a.reference}.pdf`)}>Download</button>
          </Row>
        ))}
        {approved.map((w) => (
          <Row key={w.id} title={w.title} sub={<span className="num">{w.reference}</span>}>
            <button className="btn small ghost" onClick={get(`/works/${w.id}/clearance.pdf`, `ZAMCOPS-clearance-${w.reference}.pdf`)}>Download</button>
          </Row>
        ))}
      </section>

      <section className="panel">
        <div className="panel-head"><h2>Receipts</h2></div>
        {receipts.length === 0 ? <p className="muted">Receipts appear after a payment is confirmed.</p> : receipts.map((p) => (
          <Row key={p.reference} title={p.purpose_label} sub={<span className="num">{p.reference} · {date(p.verified_at)}</span>}>
            <button className="btn small ghost" onClick={get(`/payments/${p.reference}/receipt.pdf`, `receipt-${p.reference}.pdf`)}>Download</button>
          </Row>
        ))}
        <div className="panel-head"><h2>Supplied documents</h2></div>
        <p className="muted">Stored privately. Opened only by authorised ZAMCOPS staff.</p>
        {(docs.data ?? []).length === 0 ? <p className="muted">Nothing uploaded yet. Add documents from <Link href="/membership">My Membership</Link>.</p> : (
          docs.data!.map((d) => (
            <Row key={d.id} title={d.doc_type_label} sub={`Uploaded ${date(d.uploaded_at)}`}><Badge status={d.review} /></Row>
          ))
        )}
      </section>
    </div>
  );
}
