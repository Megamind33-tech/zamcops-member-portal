"use client";
import { useState } from "react";
import { Alert, Field, LoadError, Loading } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";

type Rule = { min_songs: number | string; percent: string };

function Rules({ saved, done }: { saved: Rule[]; done: () => Promise<unknown> }) {
  const [rows, setRows] = useState<Rule[]>(saved);
  const [msg, setMsg] = useState<{ kind: "red" | "green"; text: string } | null>(null); const [busy, setBusy] = useState(false);
  const set = (i: number, more: Partial<Rule>) => { setMsg(null); setRows(rows.map((r, j) => (j === i ? { ...r, ...more } : r))); };
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true);
    try { await post("/staff/song-discounts/", { rules: rows }); await done(); setMsg({ kind: "green", text: rows.length ? "Saved. Artists see the new price from now on." : "Saved. No discount is given." }); } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "That did not work. Try again." }); } finally { setBusy(false); }
  };
  return (
    <form className="panel" onSubmit={save}>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {rows.length === 0 && <p className="muted">No discount is given. Artists pay the normal price for every 10 songs.</p>}
      {rows.map((r, i) => (
        <div key={i} className="row lined">
          <Field label="From this many songs" htmlFor={`n${i}`}><input id={`n${i}`} className="input max-w-30" inputMode="numeric" value={r.min_songs} onChange={(e) => set(i, { min_songs: e.target.value.replace(/\D/g, "") })} /></Field>
          <Field label="Percent off" htmlFor={`p${i}`}><input id={`p${i}`} className="input max-w-30" inputMode="decimal" value={r.percent} onChange={(e) => set(i, { percent: e.target.value.replace(",", ".") })} /></Field>
          <button type="button" className="btn small ghost" aria-label={`Remove discount ${i + 1}`} onClick={() => { setMsg(null); setRows(rows.filter((_, j) => j !== i)); }}>Remove</button>
        </div>
      ))}
      <div className="row"><button type="button" className="btn ghost" disabled={rows.length >= 5} onClick={() => setRows([...rows, { min_songs: "", percent: "" }])}>Add a discount</button><button className="btn" disabled={busy || rows.some((r) => !r.min_songs || !r.percent)}>{busy ? "Saving…" : "Save discounts"}</button></div>
    </form>
  );
}

export default function Discounts() {
  const { data, error, loading, reload } = useApi<Rule[]>("/staff/song-discounts/");
  return (
    <div className="page">
      <section className="panel"><div className="top"><div className="row"><h1>Song discounts</h1></div><div className="s">For artists who register many songs of their online profile at once. Only the highest one they reach is used.</div></div></section>
      {loading && !data ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : <Rules saved={data} done={reload} />}
    </div>
  );
}
