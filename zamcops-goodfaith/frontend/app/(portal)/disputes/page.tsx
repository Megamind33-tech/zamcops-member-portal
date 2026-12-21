"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { CaseFile, caseBadge, Due } from "@/components/CaseFile";
import { NeedsActive } from "@/components/NeedsActive";
import { SlideOver } from "@/components/StaffUi";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Dispute, DisputeDetail } from "@/lib/types";

/** Someone registered your song, or a share is wrong: raise a case with the song's reference. */
function Raise({ onDone }: { onDone: (d: DisputeDetail) => void }) {
  const [ref, setRef] = useState(""); const [reason, setReason] = useState(""); const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    const fd = new FormData(); fd.set("work_reference", ref); fd.set("reason", reason); if (file) fd.set("file", file);
    try { onDone(await upload<DisputeDetail>("/me/disputes/", fd)); } catch (x) { setErr(x instanceof Error ? x.message : "Could not send."); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={send} className="stack">
      {err && <Alert kind="red">{err}</Alert>}
      <label className="field"><span>Song reference</span><input className="input num" required placeholder="ZW-0000123" value={ref} onChange={(e) => setRef(e.target.value.toUpperCase())} /></label>
      <label className="field"><span>What is wrong?</span><textarea className="input" required value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. I wrote this song in 2019. It was registered without me." /></label>
      <label className="field"><span>Evidence (optional)</span><input type="file" className="input" accept="application/pdf,image/jpeg,image/png" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      <p className="small muted">The song stays on hold until ZAMCOPS decides, within 30 days.</p>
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
      footer={d && (d.status === "OPEN" || d.status === "UNDER_REVIEW") && !d.raised_by_staff ? <button className="btn ghost danger" onClick={withdraw}>Withdraw case</button> : undefined}>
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
  const [raising, setRaising] = useState(false);
  const open = Number(params.get("case")) || null;
  const show = (id: number | null) => router.replace(id ? `/disputes?case=${id}` : "/disputes", { scroll: false });
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const live = data.filter((d) => d.status === "OPEN" || d.status === "UNDER_REVIEW");
  return (
    <div className="phones">
      <section className="phone">
        <div className="st-card">
          <div className="row"><h1>Disputes</h1></div>
          <div className="fig num">{live.length}</div>
          <div className="s">{live.length === 1 ? "open case" : "open cases"}{data.length > live.length ? ` · ${data.length - live.length} closed` : ""}</div>
          <button className="st-card-btn" onClick={() => setRaising(true)}>＋ Open a case</button>
        </div>
        <p className="muted small">Each case gets a deadline, a case file for both sides, and a written decision.</p>
      </section>
      <section className="phone">
        {data.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No disputes</h2><p className="muted">If a credit or share is wrong, open a case.</p></div>
        ) : data.map((d) => (
          <button key={d.id} className="pf-item" onClick={() => show(d.id)}>
            <span className="pf-thumb coin" aria-hidden>⚖</span>
            <span><b>{d.work.title}</b><small>{d.reference} · <Due d={d} />{!(d.status === "OPEN" || d.status === "UNDER_REVIEW") && (d.outcome_label || d.status_label)}</small></span>
            <Badge status={caseBadge(d.status)} label={d.status_label} />
          </button>
        ))}
      </section>
      {raising && <SlideOver title="Open a case" eyebrow="Disputes" onClose={() => setRaising(false)}><Raise onDone={(d) => { setRaising(false); reload(); show(d.id); }} /></SlideOver>}
      {open && <Case id={open} onClose={() => show(null)} onChanged={reload} />}
    </div>
  );
}

export default function DisputesPage() {
  return <NeedsActive><Suspense fallback={<Loading />}><Body /></Suspense></NeedsActive>;
}
