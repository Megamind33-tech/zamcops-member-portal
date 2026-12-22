"use client";
import { useEffect, useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { ReasonButton, SlideOver } from "@/components/StaffUi";
import { Alert, Badge, Loading, LoadError, Empty } from "@/components/ui";
import { api, post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Transfer } from "@/lib/types";

type Song = { id: number; reference: string; title: string; status: string };
type Data = { transfers: Transfer[]; songs: Song[] };
type Pub = { name: string; member_number: string };

const badge = (s: string) => (s === "APPROVED" ? "VERIFIED" : s === "AWAITING_RECEIVER" || s === "AWAITING_STAFF" ? "PENDING" : "REJECTED");

function Move({ songs, onDone }: { songs: Song[]; onDone: () => void }) {
  const [q, setQ] = useState(""); const [hits, setHits] = useState<Pub[]>([]); const [to, setTo] = useState<Pub | null>(null);
  const [picked, setPicked] = useState<number[]>([]); const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [file, setFile] = useState<File | null>(null); const [note, setNote] = useState("");
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (to || q.trim().length < 3) return;
    const t = setTimeout(() => { api<Pub[]>(`/me/transfers/publishers/?q=${encodeURIComponent(q.trim())}`).then(setHits).catch(() => setHits([])); }, 250);
    return () => clearTimeout(t);
  }, [q, to]);
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); if (!to) return; setBusy(true); setErr("");
    const fd = new FormData(); fd.set("to_member_number", to.member_number); picked.forEach((p) => fd.append("work_ids", String(p)));
    fd.set("effective_date", date); fd.set("note", note); if (file) fd.set("agreement", file);
    try { await upload("/me/transfers/", fd); onDone(); } catch (x) { setErr(x instanceof Error ? x.message : "Could not send."); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={send} className="stack">
      {err && <Alert kind="red">{err}</Alert>}
      <div className="field">
        <span>Receiving publisher</span>
        {to ? (
          <div className="rec-row"><span><b>{to.name}</b><small className="muted num">{to.member_number}</small></span><button type="button" className="btn small ghost" onClick={() => { setTo(null); setQ(""); }}>Change</button></div>
        ) : (
          <>
            <input className="input" placeholder="Name or member number" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find publisher" />
            {q.trim().length >= 3 && hits.map((h) => <button type="button" key={h.member_number} className="entry" onClick={() => setTo(h)}><span><b>{h.name}</b><small className="num">{h.member_number}</small></span></button>)}
          </>
        )}
      </div>
      <div className="field">
        <span>Songs ({picked.length} of {songs.length})</span>
        {songs.length === 0 ? <p className="muted small">You hold no publisher shares yet.</p> : (
          <div className="pick-list">
            <label><input type="checkbox" checked={picked.length === songs.length} onChange={(e) => setPicked(e.target.checked ? songs.map((s) => s.id) : [])} /> <b>All songs</b></label>
            {songs.map((s) => <label key={s.id}><input type="checkbox" checked={picked.includes(s.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, s.id] : picked.filter((x) => x !== s.id))} /> {s.title} <small className="muted num">{s.reference}</small></label>)}
          </div>
        )}
      </div>
      <label className="field"><span>From date</span><input type="date" className="input" required value={date} onChange={(e) => setDate(e.target.value)} /></label>
      <label className="field"><span>Signed assignment agreement</span><input type="file" className="input" required accept="application/pdf,image/jpeg,image/png" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      <label className="field"><span>Note (optional)</span><input className="input" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <button className="btn" disabled={busy || !to || picked.length === 0 || !file}>{busy ? "Sending…" : "Send to publisher"}</button>
      <p className="small muted">They accept, then ZAMCOPS approves. Nothing moves before that.</p>
    </form>
  );
}

function Row({ t, reload }: { t: Transfer; reload: () => void }) {
  const [err, setErr] = useState("");
  const act = (a: string, body?: unknown) => post(`/me/transfers/${t.id}/${a}/`, body).then(reload).catch((x) => setErr(x.message));
  const other = t.direction === "out" ? t.to : t.from;
  return (
    <section className="card gap">
      <div className="row spread">
        <span><b>{t.direction === "out" ? "To" : "From"} {other.name}</b><br /><small className="muted num">{t.reference} · from {new Date(t.effective_date).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}</small></span>
        <Badge status={badge(t.status)} label={t.status_label} />
      </div>
      <p className="small">{t.works.map((w) => w.title).join(" · ")}</p>
      {t.decision_note && <p className="small muted">“{t.decision_note}”</p>}
      {err && <Alert kind="red">{err}</Alert>}
      {t.direction === "in" && t.status === "AWAITING_RECEIVER" && (
        <div className="row"><button className="btn small" onClick={() => act("accept")}>Accept songs</button><ReasonButton label="Decline" prompt="Why? (optional)" required={false} onSubmit={(note) => act("decline", { note })} /></div>
      )}
      {t.direction === "out" && (t.status === "AWAITING_RECEIVER" || t.status === "AWAITING_STAFF") && <button className="btn small ghost" onClick={() => window.confirm("Cancel this transfer?") && act("cancel")}>Cancel</button>}
    </section>
  );
}

function Body() {
  const { member } = useSession();
  const isPub = member?.category === "PUBLISHER";
  const { data, error, loading, reload } = useApi<Data>(isPub ? "/me/transfers/" : null);
  const [moving, setMoving] = useState(false);
  if (!isPub) return <div className="page"><section className="panel"><div className="top"><div className="row"><h1>Transfers</h1></div><div className="fig mn">For publishers</div></div></section></div>;
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const waiting = data.transfers.filter((t) => t.direction === "in" && t.status === "AWAITING_RECEIVER").length;
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Transfers</h1></div>
          <div className="fig num">{data.songs.length}</div>
          <div className="s">{data.songs.length === 1 ? "song" : "songs"} you publish{waiting ? ` · ${waiting} offered to you` : ""}</div>
          <button className="btn" disabled={data.songs.length === 0} onClick={() => setMoving(true)}>Move songs</button>
        </div>
        <p className="muted small">Move songs to another publisher with a signed agreement.</p>
      </section>
      <section className="panel">
        {data.transfers.length === 0 ? <Empty title="No transfers yet">Songs you move to another publisher appear here.</Empty> : data.transfers.map((t) => <Row key={t.id} t={t} reload={reload} />)}
      </section>
      {moving && <SlideOver title="Move songs" eyebrow="Transfers" onClose={() => setMoving(false)}><Move songs={data.songs} onDone={() => { setMoving(false); reload(); }} /></SlideOver>}
    </div>
  );
}

export default function TransfersPage() { return <NeedsActive><Body /></NeedsActive>; }
