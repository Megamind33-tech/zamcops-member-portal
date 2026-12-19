"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert, Field, Loading, LoadError, PageHead } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";

type N = { id: number; title: string; body: string; created_at: string; read: boolean };

export default function Account() {
  const { member, logout } = useSession();
  const router = useRouter();
  const notes = useApi<N[]>("/me/notifications/");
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
