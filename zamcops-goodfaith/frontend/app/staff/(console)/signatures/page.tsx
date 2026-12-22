"use client";
import { useRef, useState } from "react";
import { Alert, LoadError, Loading } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type Row = { office: string; office_label: string; officer_name: string; officer_title: string; updated_at: string; updated_by: string };

export default function Signatures() {
  const list = useApi<Row[]>("/staff/official-signatures/");
  const file = useRef<HTMLInputElement>(null);
  const [f, setF] = useState({ office: "BOARD_SECRETARY", officer_name: "", officer_title: "" });
  const [msg, setMsg] = useState<{ kind: "red" | "green"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const onFile = (list.data ?? []).filter((r) => r.office === "BOARD_SECRETARY");
  async function save(e: React.FormEvent) {
    e.preventDefault(); const img = file.current?.files?.[0]; if (!img) return setMsg({ kind: "red", text: "Choose the signature image (a transparent PNG)." });
    setBusy(true); setMsg(null);
    try {
      const data = await new Promise<string>((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = no; r.readAsDataURL(img); });
      await post("/staff/official-signatures/", { ...f, image: data }); await list.reload(); setMsg({ kind: "green", text: "Saved. New documents carry this signature." });
    } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not save." }); } finally { setBusy(false); }
  }
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Board Secretary&apos;s signature</h1></div>
          <div className="fig">{!list.data ? "—" : onFile.length ? "On file" : "Not added yet"}</div>
          <div className="s">Signed onto letters of clearance, membership certificates and deeds.</div>
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      </section>
      <section className="panel">
        <div className="panel-head"><h2>On file</h2></div>
        {list.loading ? <Loading /> : list.error || !list.data ? <LoadError message={list.error} retry={list.reload} /> : onFile.length === 0 ? <p className="muted">No signature yet. Letters and certificates show an empty line for the Board Secretary.</p> :
          onFile.map((r) => <div key={r.office} className="row spread lined"><div><b>{r.office_label}</b> — {r.officer_name}{r.officer_title && ` (${r.officer_title})`}</div><span className="small muted">{dateTime(r.updated_at)} · {r.updated_by}</span></div>)}
      </section>
      <section className="panel">
        <form onSubmit={save}>
          <div className="panel-head"><h2>Add or replace</h2></div>
          <div className="grid g2">
            <label className="field"><span className="label">Name printed under the signature</span><input className="input" required value={f.officer_name} onChange={(e) => setF({ ...f, officer_name: e.target.value })} /></label>
            <label className="field"><span className="label">Title</span><input className="input" placeholder="Board Secretary" value={f.officer_title} onChange={(e) => setF({ ...f, officer_title: e.target.value })} /></label>
            <label className="field"><span className="label">Signature image (transparent PNG)</span><input ref={file} type="file" accept="image/png" /></label>
          </div>
          <button className="btn" disabled={busy || !f.officer_name}>{busy ? "Saving…" : "Save signature"}</button>
        </form>
      </section>
    </div>
  );
}
