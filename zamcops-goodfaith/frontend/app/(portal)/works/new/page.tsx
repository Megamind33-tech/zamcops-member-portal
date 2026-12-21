"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { MemberPicker } from "@/components/MemberPicker";
import { Alert, Field } from "@/components/ui";
import { ApiError, post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Artist, MemberHit, WorkDetail } from "@/lib/types";

const TYPES: [string, string][] = [["SONG", "Song (music and lyrics)"], ["INSTRUMENTAL", "Instrumental"], ["LYRICS", "Lyrics / literary work"], ["ARRANGEMENT", "Arrangement or adaptation"], ["OTHER", "Other"]];

function Form() {
  const { member } = useSession();
  const router = useRouter();
  const [f, setF] = useState({ title: "", work_type: "SONG", language: "", lyrics: "", existing_cwr_reference: "", youtube_url: "" });
  const [onBehalf, setOnBehalf] = useState<MemberHit | null>(null);
  const roster = useApi<Artist[]>(member?.category === "PUBLISHER" ? "/me/artists/" : null);
  const [artistId, setArtistId] = useState(() => (typeof window === "undefined" ? "" : new URLSearchParams(window.location.search).get("artist") ?? ""));
  const [alts, setAlts] = useState<string[]>([]);
  const [art, setArt] = useState<{ front: File | null; back: File | null }>({ front: null, back: null });
  const [preview, setPreview] = useState<{ front: string | null; back: string | null }>({ front: null, back: null });
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState("");
  const [busy, setBusy] = useState(false);

  const pick = (side: "front" | "back") => (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setArt((a) => ({ ...a, [side]: file }));
    setPreview((p) => ({ ...p, [side]: URL.createObjectURL(file) }));
  };

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErrs({}); setGeneral("");
    try {
      const w = await post<WorkDetail>("/works/", { ...f, on_behalf_of_party: artistId ? Number(artistId) : onBehalf?.party_id ?? null, alt_titles: alts.filter((a) => a.trim()) });
      for (const side of ["front", "back"] as const) {
        const file = art[side];
        if (!file) continue;
        const fd = new FormData(); fd.set("file", file); fd.set("side", side);
        try { await upload(`/works/${w.id}/artwork/`, fd); } catch { /* the work exists; the cover can be added on the next screen */ }
      }
      router.replace(`/works/${w.id}?step=2`);
    } catch (err) {
      if (err instanceof ApiError) { setErrs(err.fields); if (!Object.keys(err.fields).length) setGeneral(err.message); }
    } finally { setBusy(false); }
  }
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <form onSubmit={submit} noValidate className="phones">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Step 1 of 4 · The work</b></div>
          <div className="fig mn">Register a work</div>
          <div className="s">Name and covers.</div>
        </div>
        <Alert>Releasing an album or EP of up to 10 tracks? <Link href="/albums"><b>Start an album</b></Link> instead: you add the front and back cover and the studio receipt once for all tracks.</Alert>
        {general && <Alert kind="red">{general}</Alert>}
      </section>
      <section className="phone">
        <section className="card" style={{ marginBottom: 14 }}>
          <b>Cover art — front and back</b>
          <p className="muted small" style={{ margin: "2px 0 12px" }}>Your real front and back covers.</p>
          <div className="grid g2">
            {(["front", "back"] as const).map((side) => (
              <div key={side} className="cover-pick">
                <div className="cover" style={{ background: preview[side] ? "transparent" : "var(--paper)", border: preview[side] ? 0 : "1.5px dashed #ffffff30" }}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  {preview[side] ? <img src={preview[side]!} alt={`Chosen ${side} cover`} /> : <span style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", color: "var(--ink-2)", fontSize: 12 }}>No {side} cover</span>}
                </div>
                <div>
                  <b style={{ textTransform: "capitalize" }}>{side} cover</b>
                  <div style={{ marginTop: 8 }}><label className="btn ghost small" style={{ cursor: "pointer" }}>{preview[side] ? "Change picture" : "Choose picture"}<input type="file" hidden accept="image/jpeg,image/png,image/webp" onChange={pick(side)} /></label></div>
                </div>
              </div>
            ))}
          </div>
        </section>
      </section>
      <section className="phone">
        <section className="card">
          <Field label="Title of the work" htmlFor="t" error={errs.title}><input id="t" className="input" value={f.title} onChange={set("title")} required autoFocus /></Field>
          <div className="grid g2">
            <Field label="Type" htmlFor="ty"><select id="ty" className="input" value={f.work_type} onChange={set("work_type")}>{TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
            <Field label="Language" htmlFor="l" hint="e.g. Bemba, Nyanja, English"><input id="l" className="input" value={f.language} onChange={set("language")} /></Field>
          </div>
          {member?.category === "PUBLISHER" && (
            <>
              <Field label="Registering for which artist?" htmlFor="roster" hint={<>Pick from your roster. <Link href="/artists">Manage artists</Link></>}>
                <select id="roster" className="input" value={artistId} onChange={(e) => { setArtistId(e.target.value); if (e.target.value) setOnBehalf(null); }}>
                  <option value="">Not for a roster artist</option>
                  {(roster.data ?? []).map((a) => <option key={a.id} value={a.party_id}>{a.display_name}</option>)}
                </select>
              </Field>
              {!artistId && <MemberPicker label="Or a ZAMCOPS member" hint="Optional. Search for a registered member." value={onBehalf} onChange={setOnBehalf} />}
            </>
          )}
          <Field label="▶ YouTube link" htmlFor="yt" error={errs.youtube_url}><input id="yt" className="input" type="url" inputMode="url" placeholder="Paste link (optional)" value={f.youtube_url} onChange={set("youtube_url")} /></Field>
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
          <button className="btn" disabled={busy || !f.title.trim()} style={{ width: "100%" }}>{busy ? "Saving…" : "Save and add co-writers"}</button>
        </section>
      </section>
    </form>
  );
}

export default function NewWork() {
  return <NeedsActive><Form /></NeedsActive>;
}
