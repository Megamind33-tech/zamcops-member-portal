"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Field, PageHead } from "@/components/ui";
import { ApiError, post } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { WorkDetail } from "@/lib/types";

const TYPES: [string, string][] = [["SONG", "Song (music and lyrics)"], ["INSTRUMENTAL", "Instrumental"], ["LYRICS", "Lyrics / literary work"], ["ARRANGEMENT", "Arrangement or adaptation"], ["OTHER", "Other"]];

function Form() {
  const { member } = useSession();
  const router = useRouter();
  const [f, setF] = useState({ title: "", work_type: "SONG", language: "", lyrics: "", existing_cwr_reference: "", on_behalf_of: "" });
  const [alts, setAlts] = useState<string[]>([]);
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErrs({}); setGeneral("");
    try {
      const w = await post<WorkDetail>("/works/", { ...f, alt_titles: alts.filter((a) => a.trim()) });
      router.replace(`/works/${w.id}`);
    } catch (err) {
      if (err instanceof ApiError) { setErrs(err.fields); if (!Object.keys(err.fields).length) setGeneral(err.message); }
    } finally { setBusy(false); }
  }
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <>
      <PageHead eyebrow="Step 1 of 5" title="Register a work" lead="Start with the basics. Next you will add the writers, who owns what, and any files." />
      <div className="steps" aria-hidden><i className="on" /><i /><i /><i /><i /></div>
      {general && <Alert kind="red">{general}</Alert>}
      <form onSubmit={submit} className="card" noValidate>
        <Field label="Title of the work" htmlFor="t" error={errs.title}><input id="t" className="input" value={f.title} onChange={set("title")} required /></Field>
        <div className="grid g2">
          <Field label="Type" htmlFor="ty"><select id="ty" className="input" value={f.work_type} onChange={set("work_type")}>{TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <Field label="Language" htmlFor="l" hint="e.g. Bemba, Nyanja, English"><input id="l" className="input" value={f.language} onChange={set("language")} /></Field>
        </div>
        <div className="field">
          <label>Other titles</label>
          {alts.map((a, i) => <div key={i} className="row"><input className="input" style={{ flex: 1 }} aria-label={`Other title ${i + 1}`} value={a} onChange={(e) => setAlts(alts.map((x, j) => (j === i ? e.target.value : x)))} /><button type="button" className="btn small danger" onClick={() => setAlts(alts.filter((_, j) => j !== i))}>Remove</button></div>)}
          <div><button type="button" className="btn small ghost" onClick={() => setAlts([...alts, ""])}>Add another title</button></div>
        </div>
        {member?.category === "PUBLISHER" && <Field label="Registering on behalf of" htmlFor="ob" hint="The writer or owner, if you are submitting for someone else"><input id="ob" className="input" value={f.on_behalf_of} onChange={set("on_behalf_of")} /></Field>}
        <Field label="Existing CWR / society reference" htmlFor="cwr" hint="Only if this work is already registered elsewhere" error={errs.existing_cwr_reference}><input id="cwr" className="input" value={f.existing_cwr_reference} onChange={set("existing_cwr_reference")} /></Field>
        <Field label="Lyrics" htmlFor="ly" hint="Optional"><textarea id="ly" className="input" value={f.lyrics} onChange={set("lyrics")} /></Field>
        <button className="btn copper" disabled={busy || !f.title.trim()}>{busy ? "Saving…" : "Save and continue"}</button>
      </form>
    </>
  );
}

export default function NewWork() {
  return <NeedsActive><Form /></NeedsActive>;
}
