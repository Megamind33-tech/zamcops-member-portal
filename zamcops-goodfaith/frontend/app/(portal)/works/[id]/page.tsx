"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Field, Loading, LoadError, PageHead } from "@/components/ui";
import { api, ApiError, post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { WorkDetail } from "@/lib/types";

const ROLES: [string, string][] = [["COMPOSER", "Composer (music)"], ["AUTHOR", "Author (lyrics)"], ["COMPOSER_AUTHOR", "Composer and author"], ["ARRANGER", "Arranger"], ["ADAPTER", "Adapter / translator"]];
const KINDS: [string, string][] = [["COPYRIGHT_OWNERSHIP", "Copyright ownership"], ["PUBLISHER_OWNERSHIP", "Publisher ownership"], ["ADMIN_MANDATE", "Publishing administration mandate"]];
const RIGHTS: [string, string][] = [["PERFORMING", "Performing right"], ["MECHANICAL", "Mechanical right"], ["SYNCHRONISATION", "Synchronisation right"], ["PRINT", "Print right"]];
const DOCS: [string, string][] = [["LYRICS", "Lyric sheet"], ["SCORE", "Score / lead sheet"], ["AGREEMENT", "Agreement / assignment"], ["SPLIT_SHEET", "Split sheet"], ["OTHER", "Other"]];

function Editor({ id }: { id: string }) {
  const { data: w, error, loading, setData, reload } = useApi<WorkDetail>(`/works/${id}/`);
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const [c, setC] = useState({ name: "", ipi: "", role: "COMPOSER" });
  const [k, setK] = useState({ holder: "", kind: "COPYRIGHT_OWNERSHIP", rights_category: "PERFORMING", percentage: "", territory: "WORLD" });
  const [docType, setDocType] = useState("LYRICS");
  const [iswc, setIswc] = useState("");

  if (loading) return <Loading />;
  if (error || !w) return <LoadError message={error || "Work not found."} retry={reload} />;

  async function run<T>(fn: () => Promise<T>, ok?: string) {
    setMsg(null);
    try { const r = await fn(); if (ok) setMsg({ kind: "green", text: ok }); return r; }
    catch (e) { setMsg({ kind: "red", text: e instanceof ApiError || e instanceof Error ? e.message : "Something went wrong." }); }
  }
  const take = (p: Promise<WorkDetail | undefined>) => p.then((r) => r && setData(r));

  const edit = w.editable;
  const own = w.ownership;
  const steps = [w.contributions.length > 0, own.status === "complete", w.documents.length + w.recordings.length > 0, w.status !== "DRAFT" && w.status !== "REJECTED"];
  const done = steps.filter(Boolean).length;
  const upFile = (path: string, extra: Record<string, string>) => async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]; e.target.value = "";
    if (!f) return;
    const fd = new FormData(); Object.entries(extra).forEach(([a, b]) => fd.set(a, b)); fd.set("file", f);
    await take(run(() => upload<WorkDetail>(path, fd).then(() => api<WorkDetail>(`/works/${id}/`)), `${f.name} uploaded.`));
  };

  return (
    <>
      <PageHead eyebrow={w.reference} title={w.title} lead={[w.work_type.toLowerCase(), w.language].filter(Boolean).join(" · ")} actions={<Badge status={w.status} label={w.status_label} />} />
      {edit && <div className="steps" aria-label={`${done} of 4 sections complete`}>{[0, 1, 2, 3].map((i) => <i key={i} className={i < done + 1 ? "on" : ""} />)}</div>}
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {w.status === "REJECTED" && <Alert kind="red"><b>Changes needed.</b> {w.rejection_reason || "ZAMCOPS asked for changes."} Edit below and submit again.</Alert>}
      {w.duplicate_flag && <Alert>This title looks similar to another registered work. ZAMCOPS will check before approving.</Alert>}

      <section className="card" style={{ marginBottom: 16 }}>
        <h2>Writers and contributors</h2>
        {w.contributions.length === 0 ? <p className="muted">No one added yet.</p> : (
          <table className="table"><thead><tr><th>Name</th><th>Role</th><th>IPI</th><th /></tr></thead><tbody>
            {w.contributions.map((x) => <tr key={x.id}><td data-label="Name"><b>{x.name}</b></td><td data-label="Role">{x.role_label}</td><td data-label="IPI" className="num">{x.ipi || "—"}</td><td>{x.is_member && <Badge status="VERIFIED" label="ZAMCOPS member" />}</td></tr>)}
          </tbody></table>
        )}
        {edit && (
          <form style={{ marginTop: 14 }} onSubmit={(e) => { e.preventDefault(); void take(run(() => post<WorkDetail>(`/works/${id}/contributions/`, c).then(() => api<WorkDetail>(`/works/${id}/`)))).then(() => setC({ ...c, name: "", ipi: "" })); }}>
            <div className="grid g3">
              <Field label="Name" htmlFor="cn"><input id="cn" className="input" required value={c.name} onChange={(e) => setC({ ...c, name: e.target.value })} /></Field>
              <Field label="Role" htmlFor="cr"><select id="cr" className="input" value={c.role} onChange={(e) => setC({ ...c, role: e.target.value })}>{ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
              <Field label="IPI number" htmlFor="ci" hint="Optional"><input id="ci" className="input" inputMode="numeric" value={c.ipi} onChange={(e) => setC({ ...c, ipi: e.target.value })} /></Field>
            </div>
            <button className="btn ghost">Add contributor</button>
          </form>
        )}
      </section>

      <section className="card" style={{ marginBottom: 16 }}>
        <div className="row spread"><h2 style={{ margin: 0 }}>Ownership</h2><Badge status={own.status} label={own.status} /></div>
        <p className="muted small">Who owns the copyright, who publishes, and who administers — per right and territory. Each must add up to 100%.</p>
        {own.issues.length > 0 && <Alert kind={own.status === "complete" ? "green" : ""}><ul style={{ margin: 0, paddingLeft: 18 }}>{own.issues.map((i) => <li key={i}>{i}</li>)}</ul></Alert>}
        {w.claims.filter((x) => x.current).length > 0 && (
          <table className="table" style={{ marginTop: 10 }}><thead><tr><th>Holder</th><th>Kind</th><th>Right</th><th>Territory</th><th>Share</th><th>Status</th>{edit && <th />}</tr></thead><tbody>
            {w.claims.filter((x) => x.current).map((x) => (
              <tr key={x.id}>
                <td data-label="Holder"><b>{x.holder}</b></td><td data-label="Kind">{x.kind_label}</td><td data-label="Right">{x.rights_category.toLowerCase()}</td><td data-label="Territory">{x.territory}</td>
                <td data-label="Share" className="num">{x.percentage}%</td>
                <td data-label="Status"><Badge status={x.conflict ? "conflict" : x.verification} label={x.conflict ? "Conflict" : x.verification} /></td>
                {edit && <td>{x.verification !== "VERIFIED" && <button className="btn small danger" onClick={() => take(run(() => api<WorkDetail>(`/works/${id}/claims/${x.id}/`, { method: "DELETE" })))}>Remove</button>}</td>}
              </tr>
            ))}
          </tbody></table>
        )}
        {edit && (
          <form style={{ marginTop: 14 }} onSubmit={(e) => { e.preventDefault(); void take(run(() => post<WorkDetail>(`/works/${id}/claims/`, { ...k, percentage: k.percentage }).then(() => api<WorkDetail>(`/works/${id}/`)))).then(() => setK({ ...k, holder: "", percentage: "" })); }}>
            <div className="grid g3">
              <Field label="Holder" htmlFor="kh"><input id="kh" className="input" list="holders" required value={k.holder} onChange={(e) => setK({ ...k, holder: e.target.value })} /><datalist id="holders">{w.contributions.map((x) => <option key={x.id} value={x.name} />)}</datalist></Field>
              <Field label="Kind" htmlFor="kk"><select id="kk" className="input" value={k.kind} onChange={(e) => setK({ ...k, kind: e.target.value })}>{KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
              <Field label="Right" htmlFor="kr"><select id="kr" className="input" value={k.rights_category} onChange={(e) => setK({ ...k, rights_category: e.target.value })}>{RIGHTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
              <Field label="Share (%)" htmlFor="kp"><input id="kp" className="input" inputMode="decimal" required value={k.percentage} onChange={(e) => setK({ ...k, percentage: e.target.value })} /></Field>
              <Field label="Territory" htmlFor="kt" hint="WORLD or a country"><input id="kt" className="input" value={k.territory} onChange={(e) => setK({ ...k, territory: e.target.value })} /></Field>
            </div>
            <button className="btn ghost">Add ownership claim</button>
          </form>
        )}
      </section>

      <section className="card" style={{ marginBottom: 16 }}>
        <h2>Files</h2>
        {[...w.documents.map((d) => `${d.doc_type.replace("_", " ").toLowerCase()}${d.description ? ` — ${d.description}` : ""}`), ...w.recordings.map((r) => `recording (${r.format})`)].map((t, i) => <div key={i} style={{ padding: "6px 0", borderTop: i ? "1px solid var(--line)" : 0 }}>{t}</div>)}
        {w.documents.length + w.recordings.length === 0 && <p className="muted">No files attached. Lyric sheets, scores, split sheets, agreements and a reference recording help ZAMCOPS approve faster.</p>}
        {edit && (
          <div className="row" style={{ marginTop: 10 }}>
            <select className="input" style={{ width: "auto" }} aria-label="Document type" value={docType} onChange={(e) => setDocType(e.target.value)}>{DOCS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            <label className="btn ghost" style={{ cursor: "pointer" }}>Attach document<input type="file" hidden accept=".pdf,.jpg,.jpeg,.png,.doc,.docx" onChange={upFile(`/works/${id}/documents/`, { doc_type: docType })} /></label>
            <label className="btn ghost" style={{ cursor: "pointer" }}>Attach recording<input type="file" hidden accept="audio/*,.mp3,.wav,.m4a" onChange={upFile(`/works/${id}/recordings/`, {})} /></label>
          </div>
        )}
      </section>

      {w.status === "APPROVED" && (
        <section className="card" style={{ marginBottom: 16 }}>
          <h2>ISWC</h2>
          {w.iswc?.iswc ? <p className="serif num" style={{ fontSize: 26, margin: 0 }}>{w.iswc.iswc}</p> : <p className="muted">{w.iswc ? w.iswc.state_label : "No ISWC recorded for this work."}</p>}
          {!w.iswc?.iswc && (
            <div className="row" style={{ marginTop: 10 }}>
              <input className="input" style={{ maxWidth: 260 }} placeholder="T-034.524.680-1" aria-label="Existing ISWC" value={iswc} onChange={(e) => setIswc(e.target.value)} />
              <button className="btn ghost" onClick={() => take(run(() => post<WorkDetail>(`/works/${id}/iswc/`, { action: "declare", iswc }), "ISWC recorded."))}>I already have an ISWC</button>
              {w.iswc?.state !== "PENDING" && <button className="btn ghost" onClick={() => take(run(() => post<WorkDetail>(`/works/${id}/iswc/`, { action: "request" }), "ISWC request sent to ZAMCOPS."))}>Request one</button>}
            </div>
          )}
          <p className="muted small">ZAMCOPS never invents an ISWC. A number appears here only when you enter an existing one or it has been assigned.</p>
        </section>
      )}

      {edit && (
        <section className="card">
          <h2>Submit for review</h2>
          {own.status !== "complete" && <Alert>Ownership is not complete yet. You can still submit — ZAMCOPS may ask you to finish it.</Alert>}
          <button className="btn copper" disabled={w.contributions.length === 0} onClick={() => take(run(() => post<WorkDetail>(`/works/${id}/submit/`), "Submitted. ZAMCOPS will review this work."))}>Submit work</button>
          {w.contributions.length === 0 && <p className="small muted">Add at least one writer first.</p>}
        </section>
      )}
    </>
  );
}

export default function WorkPage() {
  const { id } = useParams<{ id: string }>();
  return <NeedsActive><Editor id={id} /></NeedsActive>;
}
