"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import Link from "next/link";
import { MemberTwoFactor } from "@/components/TwoFactor";
import { Alert, Badge, Field, Loading, LoadError } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";

type N = { id: number; title: string; body: string; created_at: string; read: boolean };

export default function Account() {
  const { member, logout, refresh } = useSession();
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
  const idDoc = (docs.data ?? []).find((d) => d.doc_type === "ID");
  const kycLabel = !member.national_id_number ? "Not provided" : idDoc ? (idDoc.review === "VERIFIED" ? "Verified" : idDoc.review === "REJECTED" ? "Rejected" : "Under review") : "Document missing";
  const adding = (member.still_needed ?? []).length > 0;
  const locked = !adding && member.status !== "DRAFT" && member.status !== "PENDING_PAYMENT" && member.status !== "REJECTED";
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><b>{member.category_label}</b></div>
          <h1 className="fig mn">{member.legal_name || member.email}</h1>
          <div className="s">{member.email}</div>
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      </section>

      <section className="panel">
        <div className="panel-head"><h2>Identity verification</h2><Badge status={idDoc?.review ?? "PENDING"} label={kycLabel} /></div>
        <p className="muted">Checked once, when you join.</p>
        <div className="stats">
          <div><span>{member.national_id_type || "ID"} number</span><b className="num">{member.national_id_number ? `••••••${member.national_id_number.slice(-4)}` : "—"}</b></div>
          <div><span>ID document</span><b>{idDoc ? "Uploaded" : "Not uploaded"}</b></div>
        </div>
        {!locked && <p><Link className="btn small ghost" href="/membership">Add or update in My Membership</Link></p>}
        {locked && <p className="muted">To correct your name, NRC or ID document, contact ZAMCOPS.</p>}
      </section>

      <section className="panel">
        <div className="panel-head"><h2>Sign-in</h2></div>
        <form onSubmit={change}>
          <Field label="Current password" htmlFor="op"><input id="op" className="input" type="password" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
          <Field label="New password" htmlFor="np" hint="At least 10 characters"><input id="np" className="input" type="password" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
          <div className="tools">
            <button className="btn" disabled={!pw.current_password || pw.new_password.length < 10}>Change password</button>
            <button type="button" className="btn danger" onClick={async () => { await logout(); router.replace("/login"); }}>Sign out</button>
          </div>
        </form>
      </section>

      <section className="panel" id="two-factor">
        <div className="panel-head"><h2>Two-factor sign-in</h2><Badge status={member.two_factor ? "VERIFIED" : "PENDING"} label={member.two_factor ? "On" : "Recommended"} /></div>
        <MemberTwoFactor on={member.two_factor} refresh={refresh} />
      </section>

      <section className="panel">
        <div className="panel-head"><h2>Notifications</h2></div>
        {notes.loading ? <Loading /> : notes.error ? <LoadError message={notes.error} retry={notes.reload} /> : (notes.data ?? []).length === 0 ? <p className="muted">Nothing new.</p> : (
          <ul className="feed">{notes.data!.map((n) => <li key={n.id}><span className="dot" /><div><b>{n.title}</b><div className="small muted">{n.body}</div></div><span className="small muted">{dateTime(n.created_at)}</span></li>)}</ul>
        )}
      </section>
    </div>
  );
}
