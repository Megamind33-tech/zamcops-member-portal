"use client";
import { useState } from "react";
import { count, message, PersonSearch } from "./Release";
import { Alert, Field } from "./ui";
import { post } from "@/lib/api";
import type { AlbumDetail } from "@/lib/types";

/** The online shops never say who wrote a song, so the member answers for everyone who helped to make it. */
export function Helpers({ a, setA }: { a: AlbumDetail; setA: (a: AlbumDetail) => void }) {
  const h = a.help;
  const [err, setErr] = useState(""); const [adding, setAdding] = useState("");
  const [by, setBy] = useState(h.beat_by ?? ""); const [other, setOther] = useState(h.beat === "OTHER");
  const [used, setUsed] = useState(h.borrowed ?? ""); const [uses, setUses] = useState<boolean | null>(h.borrowed === null || h.borrowed === undefined ? null : !!h.borrowed);
  const save = async (body: Record<string, unknown>) => { setErr(""); try { setA(await post<AlbumDetail>(`/albums/${a.id}/credits/`, body)); setAdding(""); } catch (x) { setErr(message(x)); } };
  const one = a.tracks.filter((t) => t.status === "DRAFT").length === 1;
  const beats: [string, string][] = [...(a.me.publisher ? [] : [["ME", "I made it myself"] as [string, string]]), ["WRITER", "One of the writers above"], ["OTHER", "Someone else"], ["NONE", "There is no beat"]];
  return (
    <section className="panel">
      <div>
        <h2 className="panel-title">Is everyone named?</h2>
        <p className="small muted">Leaving someone out can stop your registration or bring a dispute later. ZAMCOPS tells the members you name, and they can object.</p>
      </div>
      {err && <Alert kind="red">{err}</Alert>}
      {h.performers.map((p) => (
        <fieldset key={p.key} className="stack">
          <legend>Did {p.name} help to write the music or words?</legend>
          <p className="small muted">{p.songs.length === 1 ? `Named on ${p.songs[0].title}.` : `Named on ${count(p.songs.length)}: ${p.songs.slice(0, 4).map((s) => s.title).join(", ")}${p.songs.length > 4 ? " and more" : ""}.`}</p>
          <div className="role-picks">
            <label className={p.answer === "WROTE" || adding === p.key ? "on" : ""}><input type="radio" name={`p${p.key}`} checked={p.answer === "WROTE" || adding === p.key} onChange={() => setAdding(p.key)} />Yes, they are a writer</label>
            <label className={p.answer === "PERFORMED" && adding !== p.key ? "on" : ""}><input type="radio" name={`p${p.key}`} checked={p.answer === "PERFORMED" && adding !== p.key} onChange={() => save({ performer: p.key, wrote: false })} />No, they only performed</label>
          </div>
          {adding === p.key && <PersonSearch id={`ps${p.key}`} label="Choose this person" start={p.name} onPick={(r) => save({ performer: p.key, wrote: true, ...(r.party_id ? { party_id: r.party_id } : r.register_id ? { register_id: r.register_id } : { name: r.name }) })} />}
          {p.answer === "WROTE" && adding !== p.key && <p className="small muted">Added as a writer. Change the shares in the song list above.</p>}
        </fieldset>
      ))}
      <fieldset className="stack">
        <legend>Who made the beat or the music?</legend>
        <div className="role-picks">
          {beats.map(([v, l]) => <label key={v} className={(other ? "OTHER" : h.beat) === v ? "on" : ""}><input type="radio" name="beat" checked={(other ? "OTHER" : h.beat) === v} onChange={() => { setOther(v === "OTHER"); if (v !== "OTHER") void save({ beat: v }); }} />{l}</label>)}
        </div>
        {other && (
          <form className="field" onSubmit={(e) => { e.preventDefault(); void save({ beat: "OTHER", beat_by: by }); }}>
            <label htmlFor="bb">Name of the producer, or producers</label>
            <div className="proof-link"><input id="bb" className="input" value={by} onChange={(e) => setBy(e.target.value)} /><button className="btn ghost" disabled={!by.trim() || (h.beat === "OTHER" && by.trim() === h.beat_by)}>{h.beat === "OTHER" && by.trim() === h.beat_by ? "Saved" : "Save"}</button></div>
            <span className="hint">Paying for a beat does not always mean the producer gave up their share. If they keep one, add them as a writer in the song list above.</span>
          </form>
        )}
      </fieldset>
      <fieldset className="stack">
        <legend>{one ? "Does it use" : "Does any of them use"} part of another song?</legend>
        <p className="small muted">A sample, a borrowed chorus or a new version of an older song.</p>
        <div className="role-picks">
          <label className={uses === false ? "on" : ""}><input type="radio" name="uses" checked={uses === false} onChange={() => { setUses(false); void save({ borrowed: "" }); }} />No</label>
          <label className={uses ? "on" : ""}><input type="radio" name="uses" checked={uses === true} onChange={() => setUses(true)} />Yes</label>
        </div>
        {uses && (
          <form className="stack" onSubmit={(e) => { e.preventDefault(); void save({ borrowed: used }); }}>
            <Field label="Which song, and whose is it?" htmlFor="us"><input id="us" className="input" value={used} onChange={(e) => setUsed(e.target.value)} /></Field>
            <div><button className="btn ghost" disabled={!used.trim() || used.trim() === h.borrowed}>{used.trim() && used.trim() === h.borrowed ? "Saved" : "Save"}</button></div>
          </form>
        )}
      </fieldset>
      <label className="consent"><input type="checkbox" checked={!!h.nobody_left} onChange={(e) => save({ nobody_left: e.target.checked })} /><span>Nobody else wrote any of the music or words. Everyone who did is in the song list above.</span></label>
    </section>
  );
}
