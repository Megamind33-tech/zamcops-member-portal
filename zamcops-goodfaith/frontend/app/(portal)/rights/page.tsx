"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Cover } from "@/components/Cover";
import { post } from "@/lib/api";
import type { CreditRequest, PerformerNotice } from "@/lib/types";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type R = { id: number; reference: string; title: string; status: string; status_label: string; ownership: string; claims: { id: number; holder: string; mine: boolean; kind_label: string; rights_category: string; territory: string; percentage: string; verification: string; conflict: boolean }[] };

function Credits() {
  const { data, reload } = useApi<CreditRequest[]>("/me/collaborations/");
  const router = useRouter();
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [disputing, setDisputing] = useState<number | null>(null);
  const [note, setNote] = useState("");
  // "Not me" on a name match only hides it on this device; nothing is changed on the work.
  const [hidden, setHidden] = useState<number[]>(() => (typeof window === "undefined" ? [] : JSON.parse(localStorage.getItem("zam_hidden_credits") ?? "[]")));
  const hide = (id: number) => { const n = [...hidden, id]; setHidden(n); localStorage.setItem("zam_hidden_credits", JSON.stringify(n)); };
  const shown = (data ?? []).filter((c) => !hidden.includes(c.id));
  if (shown.length === 0) return null;
  const respond = async (id: number, action: "confirm" | "dispute") => {
    try { const r = await post<{ case: number | null }>(`/me/collaborations/${id}/respond/`, { action, note }); if (action === "dispute" && r.case) return router.push(`/disputes?case=${r.case}`); setDisputing(null); setNote(""); await reload(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); }
  };
  const waiting = shown.filter((c) => c.confirmation === "PENDING" && !c.needs_match);
  const confirmAll = async () => {
    setBusy(true); setErr("");
    try { for (const c of waiting) await post(`/me/collaborations/${c.id}/respond/`, { action: "confirm" }); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); }
    await reload(); setBusy(false);
  };
  return (
    <section className="panel" aria-label="Credits to confirm">
      <div className="panel-head"><h2>Works that list you</h2>{waiting.length > 1 && <button className="btn small ghost" disabled={busy} onClick={confirmAll}>{busy ? "Confirming…" : `Confirm all ${waiting.length}`}</button>}</div>
      <p className="muted">Other members named you as a writer. Confirm what is true, or dispute it. You do not need to send any document to confirm.</p>
      {shown.some((c) => c.confirmation === "PENDING") && <Alert><b>What you lose if you do nothing.</b> ZAMCOPS goes ahead with the share the other person gave. Your royalties are then paid by that share, even if it should be bigger. To change it later you must open a dispute and bring proof.</Alert>}
      {err && <Alert kind="red">{err}</Alert>}
      <div className="grid g2">
        {shown.map((c) => (
          <div key={c.id} className="card credit">
            <Cover workId={c.work_id} title={c.title} has={c.has_artwork} />
            <div>
              <b>{c.title}</b>
              <div className="small muted">Listed by {c.listed_by} · {c.role_label}</div>
              <div className="serif">{Number(c.share)}%</div>
              {c.confirmation === "PENDING" && c.until && c.work_status === "SUBMITTED" && <div className="small"><b>Answer by {date(c.until)}</b></div>}
              {c.needs_match && <div className="small muted">Listed as “{c.listed_as}”. Is this you?</div>}
              {c.confirmation === "PENDING" ? (
                disputing === c.id ? (
                  <div>
                    <textarea className="input" aria-label="What is wrong" placeholder="What is wrong? e.g. I did not write this." value={note} onChange={(e) => setNote(e.target.value)} />
                    <p className="small muted">Next you can add proof, such as a split sheet or a recording.</p><div className="row above"><button className="btn small danger" disabled={!note.trim()} onClick={() => respond(c.id, "dispute")}>Send dispute</button><button className="btn small ghost" onClick={() => setDisputing(null)}>Cancel</button></div>
                  </div>
                ) : (
                  <div className="row above"><button className="btn small copper" onClick={() => respond(c.id, "confirm")}>{c.needs_match ? "Yes, that is me" : "Confirm"}</button>{c.needs_match ? <button className="btn small ghost" onClick={() => hide(c.id)}>Not me</button> : <button className="btn small ghost" onClick={() => setDisputing(c.id)}>Dispute</button>}</div>
                )
              ) : <Badge status={c.confirmation === "CONFIRMED" ? "VERIFIED" : "REJECTED"} label={c.confirmation_label} />}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function Performed() {
  const { data, reload } = useApi<PerformerNotice[]>("/me/performer-notices/");
  const router = useRouter();
  const [err, setErr] = useState(""); const [wrote, setWrote] = useState<number | null>(null); const [busy, setBusy] = useState(false); const [note, setNote] = useState("");
  if (!data?.length) return null;
  const agreeAll = async () => {
    setBusy(true); setErr("");
    try { for (const n of data) await post(`/me/performer-notices/${n.id}/`, { wrote: false }); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); }
    await reload(); setBusy(false);
  };
  const answer = async (id: number, yes: boolean) => {
    try { const r = await post<{ case: number | null }>(`/me/performer-notices/${id}/`, { wrote: yes, note }); if (r.case) return router.push(`/disputes?case=${r.case}`); setErr(""); await reload(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); }
  };
  return (
    <section className="panel" aria-label="Songs you helped to make">
      <div className="panel-head"><h2>Did you help to write these?</h2>{data.length > 1 && <button className="btn small ghost" disabled={busy} onClick={agreeAll}>{busy ? "Saving…" : "I wrote none of them"}</button>}</div>
      <p className="muted">Other members say you helped to make these songs but have no share in them as a writer.</p>
      <Alert><b>What you lose if you do nothing.</b> ZAMCOPS goes ahead without you as a writer. The writers&apos; royalties go to the others and none come to you. To change it later you must open a dispute and bring proof.</Alert>
      {err && <Alert kind="red">{err}</Alert>}
      <div className="people">
        {data.map((n) => (
          <div key={n.id}>
            <span><b>{n.title}</b><small>Sent by {n.listed_by}. Answer by {date(n.until)}</small></span>
            {wrote !== n.id && <span className="row tight"><button className="btn small ghost" onClick={() => answer(n.id, false)}>That is right</button><button className="btn small" onClick={() => { setNote(""); setWrote(n.id); }}>I wrote part of it</button></span>}
            {wrote === n.id && (
              <form className="stack span-all" onSubmit={(e) => { e.preventDefault(); void answer(n.id, true); }}>
                <textarea className="input" aria-label="What you wrote" placeholder="What did you write? e.g. the second verse" value={note} onChange={(e) => setNote(e.target.value)} />
                <div className="row"><button className="btn small" disabled={!note.trim()}>Open a dispute</button><button type="button" className="btn small ghost" onClick={() => setWrote(null)}>Cancel</button></div>
              </form>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

function Body() {
  const { data, error, loading, reload } = useApi<R[]>("/me/rights/");
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const mine = data.flatMap((w) => w.claims.filter((c) => c.mine));
  const verified = mine.filter((c) => c.verification === "VERIFIED").length;
  const attention = data.filter((w) => w.ownership !== "complete").length;
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>My Rights</h1></div>
          <div className="fig num">{data.length}</div>
          <div className="s">{data.length === 0 ? "Nothing yet." : `${data.length === 1 ? "work" : "works"} with rights, as declared and as verified by ZAMCOPS.`}</div>
          {data.length === 0 && <Link href="/works/new" className="btn">Register your music</Link>}
        </div>
        {data.length > 0 && (
          <div className="stats">
            <div><span>Verified claims of yours</span><b className="num">{verified}</b></div>
            <div><span>Need attention</span><b className={`num ${attention ? "bad" : ""}`}>{attention}</b></div>
          </div>
        )}
      </section>
      <Credits />
      <Performed />
      {data.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h2>By work</h2></div>
          {data.map((w) => (
            <section key={w.id} className="card">
              <div className="row spread"><h2><Link href={`/works/${w.id}`}>{w.title}</Link></h2><span className="row"><Badge status={w.ownership} label={`Ownership ${w.ownership}`} /><Badge status={w.status} label={w.status_label} /></span></div>
              {w.claims.length === 0 ? <p className="muted">No ownership declared yet.</p> : (
                <table className="table"><thead><tr><th>Holder</th><th>Kind</th><th>Right</th><th>Territory</th><th>Share</th><th>Status</th></tr></thead><tbody>
                  {w.claims.map((c) => <tr key={c.id}><td data-label="Holder"><b>{c.holder}</b>{c.mine && " (you)"}</td><td data-label="Kind">{c.kind_label}</td><td data-label="Right">{c.rights_category}</td><td data-label="Territory">{c.territory}</td><td data-label="Share" className="num">{c.percentage}%</td><td data-label="Status"><Badge status={c.conflict ? "conflict" : c.verification} label={c.conflict ? "Conflict" : c.verification} /></td></tr>)}
                </tbody></table>
              )}
            </section>
          ))}
        </section>
      )}
    </div>
  );
}
export default function RightsPage() { return <NeedsActive><Body /></NeedsActive>; }
