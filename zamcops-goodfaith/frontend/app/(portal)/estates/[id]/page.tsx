"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useRef, useState } from "react";
import { RecordHeader, Section, initialsOf } from "@/components/Record";
import { Alert, Loading, LoadError } from "@/components/ui";
import { upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { DOCS, type Claim } from "@/lib/estateClaims";

type Work = { id: number; main_id: string; title: string; iswc: string; roles: string[]; shares: Record<string, string> };
type Data = { claim: Claim; status?: "linked"; record?: { main_id: string; type: string; death_date: string | null; names: { full_name: string; main_id: string; ipi: string }[] };
  earned?: string; works?: { total: number; page: number; pages: number; results: Work[] } };

const day = (d: string | null) => (d ? new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");
const money = (v: string) => `K${Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export default function EstateRecord() {
  const { id } = useParams<{ id: string }>();
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<Data>(`/me/estates/${id}/?page=${page}`);
  const form = useRef<HTMLFormElement>(null);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  async function send(e: React.FormEvent) {
    e.preventDefault(); if (!form.current) return;
    setBusy(true); setErr("");
    try { await upload(`/me/estates/${id}/`, new FormData(form.current)); form.current.reset(); await reload(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not upload."); } finally { setBusy(false); }
  }
  if (loading && !data) return <Loading />;
  if (error || !data) return <LoadError message={error || "Could not load."} retry={reload} />;
  const c = data.claim;
  if (!data.record || !data.works) return (
    <div className="desk">
      <div className="desk-head"><div><h1>Estate of {(c.owner?.name ?? "a late artist")}</h1><div className="sub"><Link href="/estates">Back to my estate claims</Link></div></div></div>
      <Section title="Your claim">
        <dl className="kv-list">
          <div><dt>Status</dt><dd>{c.status_label}{c.decision_note ? ` · ${c.decision_note}` : ""}</dd></div>
          <div><dt>Relationship</dt><dd>{c.relationship}</dd></div>
          <div><dt>Date of death</dt><dd>{day(c.date_of_death)}</dd></div>
          {DOCS.map(([k, l]) => <div key={k}><dt>{l}</dt><dd>{c.documents[k] ? <span className="dot ok">Received</span> : <span className="dot warn">Not yet</span>}</dd></div>)}
        </dl>
      </Section>
      {c.status === "PENDING" && (
        <Section title="Add documents">
          {err && <Alert kind="red">{err}</Alert>}
          <form ref={form} onSubmit={send} className="grp-form">
            {!c.date_of_death && <label className="field"><span>Date of death</span><input className="input" type="date" name="date_of_death" /></label>}
            {DOCS.filter(([k]) => !c.documents[k]).map(([k, l]) => <label key={k} className="field"><span>{l}</span><input type="file" name={k} accept=".pdf,image/*" /></label>)}
            <div className="row"><button className="btn" disabled={busy}>{busy ? "Uploading…" : "Upload"}</button></div>
          </form>
        </Section>
      )}
    </div>
  );
  const r = data.record; const main = r.names[0]; const w = data.works;
  return (
    <div className="desk">
      <RecordHeader initials={initialsOf(main?.full_name || "")} eyebrow={<><Link href="/estates">Estates I manage</Link> · <span className="mono">{r.main_id}</span></>}
        title={main?.full_name || (c.owner?.name ?? "a late artist")}
        chips={<><span className="dot">Late member{r.death_date ? ` · died ${day(r.death_date)}` : ""}</span><span className="dot ok">You are heir · {c.share}%</span></>}
        facts={[{ label: "IPI name number", value: main?.ipi, mono: true }, { label: "Works", value: w.total.toLocaleString() }, { label: "Past distributions", value: money(data.earned || "0") }]} />
      <Section title="Their works" flush>
        <div className="desk-scroll"><table className="table"><thead><tr><th>Title</th><th>ISWC</th><th>Their part</th></tr></thead>
          <tbody>{w.results.map((x) => <tr key={x.id}><td data-label="Title"><b>{x.title || "(untitled)"}</b><div className="small muted mono">{x.main_id}</div></td><td data-label="ISWC" className="mono">{x.iswc || "—"}</td>
            <td data-label="Their part">{Object.entries(x.shares).map(([k, v]) => `${k} ${v}%`).join(" · ") || x.roles.join(", ")}</td></tr>)}</tbody></table></div>
        {w.pages > 1 && <div className="row" style={{ justifyContent: "space-between", padding: 12 }}><span className="small muted">Page {w.page} of {w.pages}</span>
          <span className="row" style={{ gap: 6 }}><button className="btn small ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><button className="btn small ghost" disabled={page >= w.pages} onClick={() => setPage(page + 1)}>Next</button></span></div>}
      </Section>
      <p className="small muted">Royalties for this estate are paid to the heirs by ZAMCOPS finance. Contact ZAMCOPS to change heirs or shares.</p>
    </div>
  );
}
