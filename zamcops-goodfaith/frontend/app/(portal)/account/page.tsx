"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import Link from "next/link";
import { Alert, Badge, Field, Loading, LoadError, PageHead } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";

type N = { id: number; title: string; body: string; created_at: string; read: boolean };

export default function Account() {
  const { member, logout } = useSession();
  const router = useRouter();
  const notes = useApi<N[]>("/me/notifications/");
  const docs = useApi<{ id: number; doc_type: string; doc_type_label: string; review: string }[]>("/me/documents/");
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  if (!member) return <Loading />;
  async function change(e: React.FormEvent) {
    e.preventDefault();
    try { await post("/api/auth/password/", pw); await logout(); router.replace("/login"); }
    catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not change password." }); }
  }
  return (
    <>
      <PageHead title="Account" />
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <section className="card" style={{ marginBottom: 16 }} aria-label="Identity verification">
        <div className="row spread"><h2 style={{ margin: 0 }}>Identity verification (KYC)</h2>{(() => { const id = (docs.data ?? []).find((d) => d.doc_type === "ID"); return <Badge status={id?.review ?? "PENDING"} label={!member.national_id_number ? "Not provided" : id ? (id.review === "VERIFIED" ? "Verified" : id.review === "REJECTED" ? "Rejected" : "Under review") : "Document missing"} />; })()}</div>
        <p className="muted small">Your NRC is checked once, here, when you join. It is never asked for again when you register works.</p>
        <div className="grid g2">
          <div><div className="eyebrow">{member.national_id_type || "ID"} number</div><div className="num" style={{ fontSize: 18 }}>{member.national_id_number ? `••••••${member.national_id_number.slice(-4)}` : "—"}</div></div>
          <div><div className="eyebrow">ID document</div><div style={{ fontSize: 18 }}>{(docs.data ?? []).some((d) => d.doc_type === "ID") ? "Uploaded" : "Not uploaded"}</div></div>
        </div>
        {(member.status === "DRAFT" || member.status === "PENDING_PAYMENT") && <p style={{ marginBottom: 0 }}><Link className="btn small ghost" href="/membership">Add or update in My Membership</Link></p>}
        {member.status !== "DRAFT" && member.status !== "PENDING_PAYMENT" && <p className="muted small" style={{ marginBottom: 0 }}>To change your NRC or ID document, contact ZAMCOPS.</p>}
      </section>
      <div className="grid g2" style={{ alignItems: "start" }}>
        <section className="card">
          <h2>Sign-in</h2>
          <p style={{ margin: "0 0 14px" }}><span className="muted small">Email</span><br />{member.email}</p>
          <form onSubmit={change}>
            <Field label="Current password" htmlFor="op"><input id="op" className="input" type="password" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
            <Field label="New password" htmlFor="np" hint="At least 10 characters"><input id="np" className="input" type="password" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
            <button className="btn ghost" disabled={!pw.current_password || pw.new_password.length < 10}>Change password</button>
          </form>
          <hr style={{ border: 0, borderTop: "1px solid var(--line)", margin: "18px 0" }} />
          <button className="btn danger" onClick={async () => { await logout(); router.replace("/login"); }}>Sign out</button>
        </section>
        <section className="card">
          <h2>Notifications</h2>
          {notes.loading ? <Loading /> : notes.error ? <LoadError message={notes.error} retry={notes.reload} /> : (notes.data ?? []).length === 0 ? <p className="muted">Nothing yet.</p> : (
            <ul className="feed">{notes.data!.map((n) => <li key={n.id}><span className="dot" /><div><b>{n.title}</b><div className="small muted">{n.body}</div></div><span className="small muted">{dateTime(n.created_at)}</span></li>)}</ul>
          )}
        </section>
      </div>
    </>
  );
}
