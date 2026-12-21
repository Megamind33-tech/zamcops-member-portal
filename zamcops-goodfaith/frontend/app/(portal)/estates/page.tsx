"use client";
import Link from "next/link";
import { useRef, useState } from "react";
import { Section } from "@/components/Record";
import { Alert, Loading, LoadError } from "@/components/ui";
import { upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { DOCS, type Claim } from "@/lib/estateClaims";

type Data = { claims: Claim[]; managed: { claim_id: number; name: string; main_id: string; share: string }[] };


export default function Estates() {
  const { data, error, loading, reload } = useApi<Data>("/me/estates/");
  const form = useRef<HTMLFormElement>(null);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState(""); const [ok, setOk] = useState("");
  async function send(e: React.FormEvent) {
    e.preventDefault(); if (!form.current) return;
    setBusy(true); setErr(""); setOk("");
    try { const c = await upload<Claim>("/me/estates/", new FormData(form.current)); form.current.reset(); setOk(`Your claim to the estate of ${(c.owner?.name ?? "a late artist")} is with ZAMCOPS.`); await reload(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not send the claim."); } finally { setBusy(false); }
  }
  if (loading && !data) return <Loading />;
  if (error || !data) return <LoadError message={error || "Could not load."} retry={reload} />;
  return (
    <div className="desk">
      <div className="desk-head"><div><h1>Late relative&apos;s estate</h1>
        <div className="sub">If a ZAMCOPS member in your family has died, claim their estate here. Once ZAMCOPS approves it, you manage their works and receive their royalties as heir, with your own account.</div></div></div>
      {data.managed.length > 0 && (
        <Section title="Estates I manage">
          <dl className="kv-list">{data.managed.map((m) => (
            <div key={m.claim_id}><dt><b>{m.name}</b> <span className="mono muted small">{m.main_id}</span></dt><dd>Your share {m.share}% · <Link href={`/estates/${m.claim_id}`}>Open their record</Link></dd></div>))}</dl>
        </Section>
      )}
      {data.claims.length > 0 && (
        <Section title="My claims" flush>
          <div className="desk-scroll"><table className="table"><thead><tr><th>Late artist</th><th>Relationship</th><th>Status</th><th /></tr></thead>
            <tbody>{data.claims.map((c) => (
              <tr key={c.id}>
                <td data-label="Late artist"><b>{(c.owner?.name ?? "a late artist")}</b><div className="small muted mono">{c.owner?.main_id}</div></td>
                <td data-label="Relationship">{c.relationship}</td>
                <td data-label="Status"><span className={`dot ${c.status === "APPROVED" ? "ok" : c.status === "REJECTED" ? "bad" : "warn"}`}>{c.status_label}</span>
                  {c.missing.length > 0 && <div className="small muted">Still needed: {c.missing.filter((x) => !x.includes("portal account")).join(", ")}</div>}
                  {c.decision_note && <div className="small muted">{c.decision_note}</div>}</td>
                <td><Link className="btn small ghost" href={`/estates/${c.id}`}>{c.status === "APPROVED" ? "Open record" : c.status === "PENDING" ? "Add documents" : "View"}</Link></td>
              </tr>))}</tbody></table></div>
        </Section>
      )}
      <Section title="Claim an estate" hint="ZAMCOPS checks every claim before anything changes.">
        {err && <Alert kind="red">{err}</Alert>}
        {ok && <Alert kind="green">{ok}</Alert>}
        <form ref={form} onSubmit={send} className="grp-form">
          <label className="field"><span>The late artist&apos;s WIPO ID or IPI number</span><input className="input" name="code" required placeholder="e.g. 133-11267-N" /></label>
          <label className="field"><span>How you are related</span><input className="input" name="relationship" required maxLength={60} placeholder="e.g. Wife, Son, Daughter" /></label>
          <label className="field"><span>Date of death</span><input className="input" type="date" name="date_of_death" /></label>
          {DOCS.map(([k, l]) => <label key={k} className="field"><span>{l}</span><input type="file" name={k} accept=".pdf,image/*" /></label>)}
          <label className="field" style={{ gridColumn: "1 / -1" }}><span>Anything ZAMCOPS should know (optional)</span><input className="input" name="note" maxLength={1000} placeholder="e.g. other children are also heirs" /></label>
          <div className="row"><button className="btn" disabled={busy}>{busy ? "Sending…" : "Send my claim"}</button>
            <span className="small muted">You can send the documents now or add them later. All three are needed before ZAMCOPS can approve.</span></div>
        </form>
      </Section>
    </div>
  );
}
