"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Field, PageHead } from "@/components/ui";
import { ApiError, post, upload } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { WorkDetail } from "@/lib/types";

const TYPES: [string, string][] = [["SONG", "Song (music and lyrics)"], ["INSTRUMENTAL", "Instrumental"], ["LYRICS", "Lyrics / literary work"], ["ARRANGEMENT", "Arrangement or adaptation"], ["OTHER", "Other"]];

function Form() {
  const { member } = useSession();
  const router = useRouter();
  const [f, setF] = useState({ title: "", work_type: "SONG", language: "", lyrics: "", existing_cwr_reference: "", on_behalf_of: "" });
  const [alts, setAlts] = useState<string[]>([]);
  const [art, setArt] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState("");
  const [busy, setBusy] = useState(false);

  function pick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setArt(file);
    setPreview(URL.createObjectURL(file));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErrs({}); setGeneral("");
    try {
      const w = await post<WorkDetail>("/works/", { ...f, alt_titles: alts.filter((a) => a.trim()) });
      if (art) {
        const fd = new FormData(); fd.set("file", art);
        try { await upload(`/works/${w.id}/artwork/`, fd); } catch { /* the work exists; the cover can be added on the next screen */ }
      }
      router.replace(`/works/${w.id}?step=2`);
    } catch (err) {
      if (err instanceof ApiError) { setErrs(err.fields); if (!Object.keys(err.fields).length) setGeneral(err.message); }
    } finally { setBusy(false); }
  }
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <>
      <PageHead eyebrow="Step 1 of 4 · The work" title="Register a work" lead="Name it and add its cover. Next you will say who worked on it." />
      {general && <Alert kind="red">{general}</Alert>}
      <form onSubmit={submit} noValidate>
        <section className="card" style={{ marginBottom: 14 }}>
          <div className="cover-pick">
            <div className="cover" style={{ background: preview ? "transparent" : "var(--paper)", border: preview ? 0 : "1.5px dashed #c9c2b0" }}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {preview ? <img src={preview} alt="Chosen cover" /> : <span style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", color: "var(--ink-2)", fontSize: 12 }}>No cover</span>}
            </div>
            <div>
              <b>Cover art</b>
              <p className="muted small" style={{ margin: "2px 0 10px" }}>Optional. A JPG, PNG or WebP picture of the single or album cover. Only you and ZAMCOPS staff can see it.</p>
              <label className="btn ghost small" style={{ cursor: "pointer" }}>{preview ? "Change picture" : "Choose picture"}<input type="file" hidden accept="image/jpeg,image/png,image/webp" onChange={pick} /></label>
            </div>
          </div>
        </section>
        <section className="card">
          <Field label="Title of the work" htmlFor="t" error={errs.title}><input id="t" className="input" value={f.title} onChange={set("title")} required autoFocus /></Field>
          <div className="grid g2">
            <Field label="Type" htmlFor="ty"><select id="ty" className="input" value={f.work_type} onChange={set("work_type")}>{TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
            <Field label="Language" htmlFor="l" hint="e.g. Bemba, Nyanja, English"><input id="l" className="input" value={f.language} onChange={set("language")} /></Field>
          </div>
          {member?.category === "PUBLISHER" && <Field label="Registering on behalf of" htmlFor="ob" hint="The writer or owner, if you are submitting for someone else"><input id="ob" className="input" value={f.on_behalf_of} onChange={set("on_behalf_of")} /></Field>}
          <details style={{ marginBottom: 14 }}>
            <summary style={{ cursor: "pointer", fontWeight: 600, padding: "6px 0" }}>More details (optional)</summary>
            <div style={{ marginTop: 10 }}>
              <div className="field">
                <label>Other titles</label>
                {alts.map((a, i) => <div key={i} className="row"><input className="input" style={{ flex: 1 }} aria-label={`Other title ${i + 1}`} value={a} onChange={(e) => setAlts(alts.map((x, j) => (j === i ? e.target.value : x)))} /><button type="button" className="btn small danger" onClick={() => setAlts(alts.filter((_, j) => j !== i))}>Remove</button></div>)}
                <div><button type="button" className="btn small ghost" onClick={() => setAlts([...alts, ""])}>Add another title</button></div>
              </div>
              <Field label="Existing society reference" htmlFor="cwr" hint="Only if already registered elsewhere" error={errs.existing_cwr_reference}><input id="cwr" className="input" value={f.existing_cwr_reference} onChange={set("existing_cwr_reference")} /></Field>
              <Field label="Lyrics" htmlFor="ly"><textarea id="ly" className="input" value={f.lyrics} onChange={set("lyrics")} /></Field>
            </div>
          </details>
          <button className="btn copper" disabled={busy || !f.title.trim()} style={{ width: "100%" }}>{busy ? "Saving…" : "Save and add co-writers"}</button>
        </section>
      </form>
    </>
  );
}

export default function NewWork() {
  return <NeedsActive><Form /></NeedsActive>;
}
