"use client";
import { useEffect, useRef, useState } from "react";
import { Alert, Field } from "./ui";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { AlbumDetail, MemberHit, ReleaseWriter } from "@/lib/types";

export const MB = 1024 * 1024;
export const PICTURE = "image/jpeg,image/png,image/webp";
export const SOUND = "audio/*,.mp3,.wav,.m4a,.aac,.ogg,.flac";
export const WROTE: [string, string][] = [["COMPOSER_AUTHOR", "Music and words"], ["COMPOSER", "Music only"], ["AUTHOR", "Words only"], ["ARRANGER", "Arrangement"], ["ADAPTER", "Translation or adaptation"]];
export const message = (x: unknown) => (x instanceof Error ? x.message : "That did not work. Try again.");
export const count = (n: number, one = "song") => `${n} ${one}${n === 1 ? "" : "s"}`;
/** "Yo Maps, Chef 187" typed or pasted one on each line, with or without numbers in front. */
export const titles = (text: string) => text.split("\n").map((t) => t.replace(/^\s*\d{1,3}\s*[.)-]\s+/, "").trim()).filter(Boolean);

export function Stepper({ at }: { at: number }) {
  return (
    <ol className="stepper" aria-label="Progress">
      {["Songs", "Writers", "Check", "Pay"].map((t, i) => <li key={t} className={i + 1 < at ? "done" : i + 1 === at ? "now" : ""} aria-current={i + 1 === at ? "step" : undefined}><b>{i + 1}</b><span>{t}</span></li>)}
    </ol>
  );
}

export type Row = { party_id?: number; register_id?: number; name: string; role: string; share: string; me?: boolean; is_member?: boolean; on_register?: boolean };
export const meRow = (me: AlbumDetail["me"]): Row => ({ party_id: me.party_id, name: me.name, role: "COMPOSER_AUTHOR", share: "", me: true });
export const toRows = (w: ReleaseWriter[]): Row[] => w.map((x) => ({ ...x, share: String(Number(x.share)) }));
const same = (r: Row[]) => r.length > 0 && Math.max(...r.map((x) => Number(x.share))) - Math.min(...r.map((x) => Number(x.share))) < 0.05;
const sum = (r: Row[]) => Math.round(r.reduce((t, x) => t + (Number(x.share) || 0), 0) * 100) / 100;

export type Writers = { rows: Row[]; equal: boolean };
export const startWriters = (rows: Row[]): Writers => ({ rows, equal: rows.every((r) => !r.share) || same(rows) });
/** What is still wrong, or "". */
export const writersTodo = ({ rows, equal }: Writers) => (!rows.length ? "Add who wrote it." : !equal && sum(rows) !== 100 ? `The shares add up to ${sum(rows)}%. They must add up to 100%.` : "");
export const writersBody = ({ rows, equal }: Writers) => rows.map((r) => ({ ...(r.party_id ? { party_id: r.party_id } : r.register_id ? { register_id: r.register_id } : { name: r.name }), role: r.role, share: equal ? null : r.share }));

export type Person = Omit<Row, "role" | "share">;

/** Find one person: a member, someone on the ZAMCOPS register, or a typed name. */
export function PersonSearch({ id, label, start = "", onPick, onTyping }: { id: string; label: string; start?: string; onPick: (p: Person) => void; onTyping?: (typing: boolean) => void }) {
  const [q, setQ] = useState(start);
  const [hits, setHits] = useState<MemberHit[] | null>(null);
  const [err, setErr] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      if (q.trim().length < 3) { setHits(null); return; }
      try { setErr(""); setHits((await api<{ results: MemberHit[] }>(`/members/search/?register=1&q=${encodeURIComponent(q.trim())}`)).results); } catch (x) { setHits([]); setErr(message(x)); }
    }, 350);
    return () => { if (timer.current) clearTimeout(timer.current); };
  }, [q]);
  const type = (v: string) => { setQ(v); onTyping?.(!!v); };
  const pick = (p: Person) => { onPick(p); type(""); setHits(null); };
  const typed = q.trim().replace(/\s+/g, " ");
  return (
    <>
      <Field label={label} htmlFor={id}><input id={id} className="input" type="search" autoComplete="off" placeholder="Stage name, full name or NRC" value={q} onChange={(e) => type(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }} /></Field>
      {err && <Alert kind="red">{err}</Alert>}
      {hits && (
        <div>
          {hits.map((h) => (
            <button key={h.register_id ?? h.party_id} type="button" className="pick" onClick={() => pick(h.register_id ? { register_id: h.register_id, name: h.name, on_register: true } : { party_id: h.party_id, name: h.name, is_member: true })}>
              <span className="avatar" aria-hidden>{h.name.charAt(0).toUpperCase()}</span><span><b>{h.stage_name || h.name}</b><small className="muted block">{[h.stage_name && h.name, h.category_label, h.member_number].filter(Boolean).join(", ")}</small></span>{!h.register_id && <span className="badge green">Member</span>}
            </button>
          ))}
          {!/\d{3}/.test(typed) && <button type="button" className="btn ghost above" onClick={() => pick({ name: typed })}>{hits.length ? `None of these. Add ${typed}` : `Add ${typed}`}</button>}
          {!hits.length && /\d{3}/.test(typed) && <p className="small muted">No member has that number. Type their full name to add them.</p>}
        </div>
      )}
    </>
  );
}

/** The people who wrote a song and their shares. Everyone gets the same share unless the member sets them. */
export function WriterEditor({ value, onChange, me }: { value: Writers; onChange: (w: Writers) => void; me: AlbumDetail["me"] }) {
  const { rows, equal } = value;
  const past = useApi<{ party_id: number; name: string; is_member: boolean; on_register: boolean }[]>("/me/writers/");
  const [typing, setTyping] = useState(false);
  const has = (r: Pick<Row, "party_id" | "register_id" | "name">) => rows.some((x) => (r.party_id && x.party_id === r.party_id) || (r.register_id && x.register_id === r.register_id) || x.name.toLowerCase() === r.name.toLowerCase());
  const set = (next: Row[], eq = equal) => onChange({ rows: next, equal: eq });
  const add = (r: Person) => { if (!has(r)) set([...rows, { role: "COMPOSER_AUTHOR", share: "", ...r }]); };
  const edit = (i: number, more: Partial<Row>) => set(rows.map((r, j) => (j === i ? { ...r, ...more } : r)));
  const known = (past.data ?? []).filter((p) => !has(p));
  const each = rows.length ? Math.round(10000 / rows.length) / 100 : 0;
  return (
    <div className="stack">
      <div className="writers">
        {rows.map((r, i) => (
          <div key={r.party_id ?? r.register_id ?? r.name}>
            <span><b>{r.name}{r.me ? " (you)" : ""}</b><small>{r.me || r.is_member ? "Member" : r.on_register ? "On the ZAMCOPS register" : "Not a member yet"}</small></span>
            <button type="button" className="btn small ghost" aria-label={`Remove ${r.name}`} onClick={() => set(rows.filter((_, j) => j !== i))}>Remove</button>
            <select className="input" aria-label={`What ${r.name} wrote`} value={r.role} onChange={(e) => edit(i, { role: e.target.value })}>{WROTE.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            {equal ? <span className="num share">{each}%</span> : <label className="share"><input className="input num" inputMode="decimal" aria-label={`Share of ${r.name} in percent`} value={r.share} onChange={(e) => edit(i, { share: e.target.value.replace(",", ".") })} />%</label>}
          </div>
        ))}
      </div>
      {rows.length > 1 && (
        <div className="row spread">
          <span className={!equal && sum(rows) !== 100 ? "small bad" : "small muted"} role="status">{equal ? "Everyone has the same share." : `Together: ${sum(rows)}% of 100%`}</span>
          <button type="button" className="btn small ghost" onClick={() => set(rows.map((r) => ({ ...r, share: equal ? String(each) : "" })), !equal)}>{equal ? "Set the shares myself" : "Give everyone the same"}</button>
        </div>
      )}
      <div className="stack">
        <PersonSearch id="ws" label={rows.length ? "Add another person" : "Add a person"} onPick={add} onTyping={setTyping} />
        {!typing && (known.length > 0 || (!me.publisher && !has(me))) && (
          <div>
            <p className="small muted">Tap to add</p>
            <div className="row tight above">
              {!me.publisher && !has(me) && <button type="button" className="btn small ghost" onClick={() => add({ ...me, me: true })}>Myself</button>}
              {known.map((p) => <button key={p.party_id} type="button" className="btn small ghost" onClick={() => add(p)}>{p.name}</button>)}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
