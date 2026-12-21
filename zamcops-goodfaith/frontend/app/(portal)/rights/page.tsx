"use client";
import Link from "next/link";
import { useState } from "react";
import { Cover } from "@/components/Cover";
import { post } from "@/lib/api";
import type { CreditRequest } from "@/lib/types";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";

type R = { id: number; reference: string; title: string; status: string; status_label: string; ownership: string; claims: { id: number; holder: string; mine: boolean; kind_label: string; rights_category: string; territory: string; percentage: string; verification: string; conflict: boolean }[] };

function Credits() {
  const { data, reload } = useApi<CreditRequest[]>("/me/collaborations/");
  const [err, setErr] = useState("");
  const [disputing, setDisputing] = useState<number | null>(null);
  const [note, setNote] = useState("");
  // "Not me" on a name match only hides it on this device; nothing is changed on the work.
  const [hidden, setHidden] = useState<number[]>(() => (typeof window === "undefined" ? [] : JSON.parse(localStorage.getItem("zam_hidden_credits") ?? "[]")));
  const hide = (id: number) => { const n = [...hidden, id]; setHidden(n); localStorage.setItem("zam_hidden_credits", JSON.stringify(n)); };
  const shown = (data ?? []).filter((c) => !hidden.includes(c.id));
  if (shown.length === 0) return null;
  const respond = async (id: number, action: "confirm" | "dispute") => {
    try { await post(`/me/collaborations/${id}/respond/`, { action, note }); setDisputing(null); setNote(""); await reload(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); }
  };
  return (
    <section className="phone" aria-label="Credits to confirm">
      <div className="pf-head"><h2>Works that list you</h2></div>
      <p className="muted" style={{ marginTop: -4 }}>Other members named you as a co-writer. Confirm what is true; you do not need to send any document.</p>
      {err && <Alert kind="red">{err}</Alert>}
      <div className="grid g2" style={{ marginTop: 10 }}>
        {shown.map((c) => (
          <div key={c.id} className="card credit">
            <Cover workId={c.work_id} title={c.title} has={c.has_artwork} />
            <div>
              <b>{c.title}</b>
              <div className="small muted">Listed by {c.listed_by} · {c.role_label}</div>
              <div className="serif" style={{ fontSize: 24, margin: "4px 0" }}>{Number(c.share)}%</div>
              {c.needs_match && <div className="small" style={{ color: "var(--copper)" }}>Listed as “{c.listed_as}”. Is this you?</div>}
              {c.confirmation === "PENDING" ? (
                disputing === c.id ? (
                  <div>
                    <textarea className="input" aria-label="What is wrong" placeholder="What is wrong? e.g. I did not write this." value={note} onChange={(e) => setNote(e.target.value)} />
                    <div className="row" style={{ marginTop: 8 }}><button className="btn small danger" disabled={!note.trim()} onClick={() => respond(c.id, "dispute")}>Send dispute</button><button className="btn small ghost" onClick={() => setDisputing(null)}>Cancel</button></div>
                  </div>
                ) : (
                  <div className="row" style={{ marginTop: 8 }}><button className="btn small copper" onClick={() => respond(c.id, "confirm")}>{c.needs_match ? "Yes, that is me" : "Confirm"}</button>{c.needs_match ? <button className="btn small ghost" onClick={() => hide(c.id)}>Not me</button> : <button className="btn small ghost" onClick={() => setDisputing(c.id)}>Dispute</button>}</div>
                )
              ) : <Badge status={c.confirmation === "CONFIRMED" ? "VERIFIED" : "REJECTED"} label={c.confirmation_label} />}
            </div>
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
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>My Rights</b></div>
          <div className="fig num">{data.length}</div>
          <div className="s">{data.length === 0 ? "Declare ownership when you register a work and it will be listed here." : `${data.length === 1 ? "work" : "works"} with rights, as declared and as verified by ZAMCOPS.`}</div>
          {data.length === 0 && <Link href="/works/new" className="st-card-btn">Register a work</Link>}
        </div>
        {data.length > 0 && (
          <div className="pf-stats">
            <div><span>Verified claims of yours</span><b className="num">{verified}</b></div>
            <div><span>Need attention</span><b className={`num ${attention ? "pf-bad" : ""}`}>{attention}</b></div>
          </div>
        )}
      </section>
      <Credits />
      {data.length > 0 && (
        <section className="phone">
          <div className="pf-head"><h2>By work</h2></div>
          {data.map((w) => (
            <section key={w.id} className="card">
              <div className="row spread"><h2 style={{ margin: 0 }}><Link href={`/works/${w.id}`}>{w.title}</Link></h2><span className="row"><Badge status={w.ownership} label={`Ownership ${w.ownership}`} /><Badge status={w.status} label={w.status_label} /></span></div>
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
