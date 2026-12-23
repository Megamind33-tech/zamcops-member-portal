"use client";
import { useState } from "react";

/** What a member can send to back up a dispute, strongest first. The codes are the ones the server keeps. */
export const PROOFS: [string, string, string][] = [
  ["AGREEMENT", "Signed split sheet or agreement", "The paper that says who wrote the song and each person's share."],
  ["CONTRACT", "Contract with a producer, label or publisher", "Every page, with the signatures."],
  ["RECORDING", "First recording or demo", "The earliest audio you have. An old voice note counts."],
  ["LYRICS", "Handwritten lyrics or music notes", "A clear photo. A date on the page helps."],
  ["STUDIO", "Studio receipt or session record", "Shows who was in the studio, and when."],
  ["RELEASE", "Proof of release", "An album cover, or a link to the song online showing the date."],
  ["MESSAGES", "Messages between the people involved", "Screenshots that show the names and dates."],
  ["WITNESS", "Signed letter from a witness", "Someone who was there. Include their phone number."],
  ["OTHER", "Something else", "Anything else that helps ZAMCOPS decide."],
];
const ACCEPT = "application/pdf,image/jpeg,image/png,audio/*,.mp3,.wav,.m4a,.ogg,.opus,.amr,.aac,.doc,.docx";
const MB = 1024 * 1024;

export type ProofItem = { id: number; kind: string; file?: File; link?: string };
const label = (kind: string) => PROOFS.find((p) => p[0] === kind)?.[1] ?? "Proof";

/** Put the evidence into the form the server reads. */
export function addProofs(fd: FormData, items: ProofItem[]) {
  for (const i of items) {
    if (i.file) { fd.append("evidence", i.file); fd.append("evidence_kind", i.kind); } else if (i.link) { fd.append("link", i.link); fd.append("link_kind", i.kind); }
  }
}

/** Collects several pieces of evidence, each with what it is: choose the kind, then add a file or a link. */
export function ProofPicker({ items, setItems }: { items: ProofItem[]; setItems: (i: ProofItem[]) => void }) {
  const [kind, setKind] = useState(PROOFS[0][0]);
  const [link, setLink] = useState("");
  const [err, setErr] = useState("");
  const add = (more: Omit<ProofItem, "id" | "kind">[]) => {
    const next = [...items, ...more.map((m, n) => ({ ...m, kind, id: Date.now() + n }))];
    const big = more.find((m) => m.file && m.file.size > (/^audio\//.test(m.file.type) ? 40 : 10) * MB)?.file;
    if (big) return setErr(`${big.name} is too large. Photos and documents can be 10 MB, recordings 40 MB.`);
    if (next.length > 10) return setErr("Send up to 10 at a time. You can add more to the case afterwards.");
    if (next.reduce((t, i) => t + (i.file?.size ?? 0), 0) > 45 * MB) return setErr("That is too much for one go. Send these first, then add the rest to the case.");
    setErr(""); setItems(next);
  };
  const addLink = () => {
    const url = /^https?:\/\//i.test(link.trim()) ? link.trim() : `https://${link.trim()}`;
    try { if (!new URL(url).hostname.includes(".")) throw new Error(); } catch { return setErr("That link does not look right. Copy it from the page's address bar."); }
    add([{ link: url }]); setLink("");
  };
  return (
    <div className="stack">
      <label className="field"><span>What are you adding?</span>
        <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>{PROOFS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <small className="muted">{PROOFS.find((p) => p[0] === kind)?.[2]}</small>
      </label>
      <label className="upload-drop"><b>Choose a file</b><small className="muted">Photo, PDF, Word or audio</small>
        <input type="file" hidden multiple accept={ACCEPT} onChange={(e) => { add([...(e.target.files ?? [])].map((file) => ({ file }))); e.target.value = ""; }} />
      </label>
      <div className="proof-link">
        <input className="input" inputMode="url" aria-label="Or paste a link" placeholder="Or paste a link" value={link} onChange={(e) => setLink(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (link.trim()) addLink(); } }} />
        <button type="button" className="btn ghost" disabled={!link.trim()} onClick={addLink}>Add link</button>
      </div>
      {err && <p className="small bad" role="alert">{err}</p>}
      {items.length > 0 && (
        <div aria-label="Added so far" role="group">
          {items.map((i) => (
            <div key={i.id} className="rec-row">
              <span><b className="wrap-anywhere">{i.file?.name ?? i.link}</b><small className="muted">{label(i.kind)}</small></span>
              <button type="button" className="btn small ghost" aria-label={`Remove ${i.file?.name ?? i.link}`} onClick={() => setItems(items.filter((x) => x.id !== i.id))}>Remove</button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
