"use client";
import { useState } from "react";
import { Alert, Badge, Empty, Loading, LoadError, PageHead } from "@/components/ui";
import { download } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { MemberDoc, Payment } from "@/lib/types";

export default function Documents() {
  const { member } = useSession();
  const docs = useApi<MemberDoc[]>("/me/documents/");
  const pays = useApi<Payment[]>("/payments/");
  const [err, setErr] = useState("");
  if (docs.loading || pays.loading) return <Loading />;
  if (docs.error || pays.error) return <LoadError message={docs.error || pays.error} retry={() => { void docs.reload(); void pays.reload(); }} />;
  const receipts = (pays.data ?? []).filter((p) => p.has_receipt);
  return (
    <>
      <PageHead title="Documents" lead="Your certificate, receipts and the documents you have supplied." />
      {err && <Alert kind="red">{err}</Alert>}
      <div className="grid g2" style={{ alignItems: "start" }}>
        <section className="card">
          <h2>Certificate</h2>
          {member?.status === "ACTIVE" ? <button className="btn copper" onClick={() => download("/me/certificate.pdf", "ZAMCOPS-certificate.pdf").catch((e) => setErr(e.message))}>Download membership certificate</button> : <p className="muted">Issued once your membership is approved.</p>}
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
