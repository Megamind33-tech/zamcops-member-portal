"use client";
import { IconScale } from "@/components/icons";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";
import { CaseFile, caseBadge, Due } from "@/components/CaseFile";
import { NeedsActive } from "@/components/NeedsActive";
import { addProofs, ProofPicker, PROOFS, type ProofItem } from "@/components/Proof";
import { SlideOver } from "@/components/StaffUi";
import { Alert, Badge, Loading, LoadError, Empty } from "@/components/ui";
import { post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Dispute, DisputeDetail } from "@/lib/types";

type Song = { id: number; reference: string; title: string; status: string; claims: { id: number; holder: string; mine: boolean; kind_label: string; percentage: string }[] };
const GROUNDS: [string, string][] = [
  ["TAKEN", "Someone registered my song as theirs"],
  ["LEFT_OUT", "I helped make this song but I am not listed"],
  ["WRONG_SHARE", "The shares are wrong"],
  ["NOT_MINE", "I am listed but I had no part in it"],
  ["OTHER", "Something else"],
];

/** Someone registered your song, or a share is wrong: say which song, what is wrong, and send the proof, all in one go. */
function Raise({ song, onDone }: { song: number | null; onDone: (d: DisputeDetail) => void }) {
  const { data } = useApi<Song[]>("/me/rights/");
  const songs = (data ?? []).filter((w) => w.status !== "DRAFT" && w.claims.length > 0);
  const [whose, setWhose] = useState(song ? "mine" : "other"); const [id, setId] = useState(song ? String(song) : ""); const [ref, setRef] = useState("");
  const [claims, setClaims] = useState<number[]>([]); const [ground, setGround] = useState(song ? "WRONG_SHARE" : ""); const [reason, setReason] = useState(""); const [proofs, setProofs] = useState<ProofItem[]>([]);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const [tried, setTried] = useState(false);
  const mine = whose === "mine"; const picked = songs.find((w) => String(w.id) === id);
  const missing = mine ? (!picked ? "Choose the song." : !claims.length ? "Tick the shares that are wrong." : "") : !ref.trim() ? "Write the song's reference." : "";
  const todo = missing || (!ground ? "Choose what is wrong." : !reason.trim() ? "Tell us what happened." : "");
  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    setTried(true); setErr("");
    if (todo) return;
    if (!proofs.length && !window.confirm("Send this without any proof? You can add proof to the case later, but ZAMCOPS decides on what it has seen.")) return;
    setBusy(true); setErr("");
    const fd = new FormData(); fd.set("ground", ground); fd.set("reason", reason);
    if (mine) { fd.set("work_id", id); claims.forEach((c) => fd.append("claim_ids", String(c))); } else fd.set("work_reference", ref);
    addProofs(fd, proofs);
    try { onDone(await upload<DisputeDetail>("/me/disputes/", fd)); } catch (x) { setErr(x instanceof Error ? x.message : "Could not send."); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={send} className="stack">
      <h3>1. Which song?</h3>
      <div className="role-picks">
        {[["other", "Registered by someone else"], ["mine", "Registered by me"]].map(([v, l]) => <label key={v} className={whose === v ? "on" : ""}><input type="radio" name="whose" checked={whose === v} onChange={() => setWhose(v)} /> {l}</label>)}
      </div>
      {mine ? (
        <>
          <label className="field"><span>Your song</span>
            <select className="input" value={id} onChange={(e) => { setId(e.target.value); setClaims([]); }}><option value="">Choose a song</option>{songs.map((w) => <option key={w.id} value={w.id}>{w.title} ({w.reference})</option>)}</select>
            {data && !songs.length && <small className="muted">You have no songs with ZAMCOPS yet.</small>}
          </label>
          {picked && (
            <div className="field"><span>Which shares are wrong?</span>
              <div className="pick-list">{picked.claims.map((c) => <label key={c.id}><input type="checkbox" checked={claims.includes(c.id)} onChange={(e) => setClaims(e.target.checked ? [...claims, c.id] : claims.filter((x) => x !== c.id))} /> <span>{c.holder}{c.mine && " (you)"} · {c.percentage}% <small className="muted">{c.kind_label}</small></span></label>)}</div>
            </div>
          )}
        </>
      ) : (
        <label className="field"><span>Song reference</span><input className="input num" placeholder="ZW-0000123" value={ref} onChange={(e) => setRef(e.target.value.toUpperCase())} /><small className="muted">It is on the clearance letter. If you do not have it, ask ZAMCOPS to find the song.</small></label>
      )}
      <h3>2. What is wrong?</h3>
      <div className="role-picks one">{GROUNDS.map(([v, l]) => <label key={v} className={ground === v ? "on" : ""}><input type="radio" name="ground" checked={ground === v} onChange={() => setGround(v)} /> {l}</label>)}</div>
      <label className="field"><span>What happened?</span><textarea className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Who wrote it, when, and where it was recorded." /></label>
      <h3>3. Your proof</h3>
      <ProofPicker items={proofs} setItems={setProofs} />
      <p className="small muted">Everyone in this case can see what you send. Do not send ID numbers or bank details. The song stays on hold until ZAMCOPS decides, within 30 days.</p>
      {(err || (tried && todo)) && <Alert kind="red">{(tried && todo) || err}</Alert>}
      <button className="btn" disabled={busy}>{busy ? "Sending…" : "Open a case"}</button>
    </form>
  );
}

function Case({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const { data: d, error, loading, reload, setData } = useApi<DisputeDetail>(`/me/disputes/${id}/`);
  const [err, setErr] = useState("");
  const withdraw = async () => {
    if (!window.confirm("Withdraw this case? The song goes back to normal review.")) return;
    try { setData(await post<DisputeDetail>(`/me/disputes/${id}/withdraw/`)); onChanged(); } catch (x) { setErr(x instanceof Error ? x.message : "Could not withdraw."); }
  };
  return (
    <SlideOver title={d?.reference ?? "Case"} eyebrow="Dispute" onClose={onClose}
      footer={d && (d.status === "OPEN" || d.status === "UNDER_REVIEW") && d.mine ? <button className="btn ghost danger" onClick={withdraw}>Withdraw case</button> : undefined}>
      {loading ? <Loading /> : error || !d ? <LoadError message={error} retry={reload} /> : (
        <>
          {err && <Alert kind="red">{err}</Alert>}
          <CaseFile d={d} postTo={`/me/disputes/${id}/`} onChange={(x) => { setData(x); onChanged(); }} addLabel="Your side" />
        </>
      )}
    </SlideOver>
  );
}

function Body() {
  const params = useSearchParams(); const router = useRouter();
  const { data, error, loading, reload } = useApi<Dispute[]>("/me/disputes/");
  const song = Number(params.get("song")) || null;
  const [raising, setRaising] = useState(!!song);
  const open = Number(params.get("case")) || null;
  const show = (id: number | null) => router.replace(id ? `/disputes?case=${id}` : "/disputes", { scroll: false });
  const closeRaise = useCallback(() => { setRaising(false); router.replace("/disputes", { scroll: false }); }, [router]);
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const live = data.filter((d) => d.status === "OPEN" || d.status === "UNDER_REVIEW");
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Disputes</h1></div>
          <div className="fig num">{live.length}</div>
          <div className="s">{live.length === 1 ? "open case" : "open cases"}{data.length > live.length ? ` · ${data.length - live.length} closed` : ""}</div>
          <button className="btn" onClick={() => setRaising(true)}>Open a case</button>
        </div>
        <ol className="stepper"><li className="now"><b>1</b>You say what is wrong and send proof</li><li><b>2</b>The other side answers</li><li><b>3</b>An officer reviews both sides</li><li><b>4</b>You get a written decision</li></ol>
        <details><summary>What counts as proof?</summary><div className="proofs">{PROOFS.slice(0, -1).map(([v, l, hint]) => <div key={v}><b>{l}</b><small className="muted">{hint}</small></div>)}</div></details>
      </section>
      <section className="panel">
        {data.length === 0 ? (
          <Empty title="No disputes">If a credit or share is wrong, open a case.</Empty>
        ) : data.map((d) => (
          <button key={d.id} className="entry" onClick={() => show(d.id)}>
            <span className="thumb coin" aria-hidden><IconScale /></span>
            <span><b>{d.work.title}</b><small>{d.reference} · <Due d={d} />{d.status === "OPEN" || d.status === "UNDER_REVIEW" ? (d.evidence ? "" : " · No proof yet") : d.outcome_label || d.status_label}</small></span>
            <Badge status={caseBadge(d.status)} label={d.status_label} />
          </button>
        ))}
      </section>
      {raising && <SlideOver title="Open a case" eyebrow="Disputes" onClose={closeRaise}><Raise song={song} onDone={(d) => { setRaising(false); reload(); show(d.id); }} /></SlideOver>}
      {open && <Case id={open} onClose={() => show(null)} onChanged={reload} />}
    </div>
  );
}

export default function DisputesPage() {
  return <NeedsActive><Suspense fallback={<Loading />}><Body /></Suspense></NeedsActive>;
}
