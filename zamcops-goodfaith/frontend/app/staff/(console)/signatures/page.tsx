"use client";
import { useRef, useState } from "react";
import { Alert, LoadError } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type Row = { office: string; office_label: string; officer_name: string; officer_title: string; updated_at: string; updated_by: string };

export default function Signatures() {
  const list = useApi<Row[]>("/staff/official-signatures/");
  const file = useRef<HTMLInputElement>(null);
  const [f, setF] = useState({ office: "GENERAL_MANAGER", officer_name: "", officer_title: "" });
  const [msg, setMsg] = useState<{ kind: "red" | "green"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  async function save(e: React.FormEvent) {
    e.preventDefault(); const img = file.current?.files?.[0]; if (!img) return setMsg({ kind: "red", text: "Choose the signature image (a transparent PNG)." });
    setBusy(true); setMsg(null);
    try {
      const data = await new Promise<string>((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = no; r.readAsDataURL(img); });
      await post("/staff/official-signatures/", { ...f, image: data }); await list.reload(); setMsg({ kind: "green", text: "Saved. New documents carry this signature." });
    } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not save." }); } finally { setBusy(false); }
  }
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Official signatures</b></div>
          <div className="fig num">{list.data ? <>{list.data.length}<span style={{ fontSize: "0.5em", opacity: 0.8 }}> of 2 on file</span></> : "—"}</div>
          <div className="s">The Society&apos;s signatures, applied automatically to documents: the General Manager on membership certificates and clearance letters, the Board Secretary counter-signing Deeds of Assignment. Super administrators only; the images are never shown back.</div>
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      </section>
      <section className="phone">
        <div className="pf-head"><h2>On file</h2></div>
        {list.loading ? <p className="st-empty">One moment…</p> : list.error || !list.data ? <LoadError message={list.error} retry={list.reload} /> : list.data.length === 0 ? <p className="st-empty">No signatures yet. Documents are issued without the Society&apos;s mark until you add one.</p> :
          list.data.map((r) => <div key={r.office} className="row spread" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}><div><b>{r.office_label}</b> — {r.officer_name}{r.officer_title && ` (${r.officer_title})`}</div><span className="small muted">{dateTime(r.updated_at)} · {r.updated_by}</span></div>)}
      </section>
      <section className="phone">
        <form onSubmit={save}>
          <div className="pf-head"><h2>Add or replace</h2></div>
          <div className="grid g2">
            <label className="field"><span className="label">Office</span><select className="input" value={f.office} onChange={(e) => setF({ ...f, office: e.target.value })}><option value="GENERAL_MANAGER">General Manager</option><option value="BOARD_SECRETARY">Board Secretary</option></select></label>
            <label className="field"><span className="label">Name printed under the signature</span><input className="input" required value={f.officer_name} onChange={(e) => setF({ ...f, officer_name: e.target.value })} /></label>
            <label className="field"><span className="label">Title</span><input className="input" value={f.officer_title} onChange={(e) => setF({ ...f, officer_title: e.target.value })} /></label>
            <label className="field"><span className="label">Signature image (transparent PNG)</span><input ref={file} type="file" accept="image/png" /></label>
          </div>
          <button className="btn" disabled={busy || !f.officer_name}>{busy ? "Saving…" : "Save signature"}</button>
        </form>
      </section>
    </div>
  );
}
