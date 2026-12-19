"use client";
import { useEffect, useRef, useState } from "react";
import { Alert, Field } from "./ui";
import { api } from "@/lib/api";
import type { MemberHit } from "@/lib/types";

/** Find a registered, active ZAMCOPS member by name or NRC. Reveals only name, category and member number. */
export function MemberPicker({ label, hint, value, onChange }: { label: string; hint?: string; value: MemberHit | null; onChange: (m: MemberHit | null) => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<MemberHit[] | null>(null);
  const [err, setErr] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      if (q.trim().length < 3) { setHits(null); return; }
      try { setErr(""); setHits((await api<{ results: MemberHit[] }>(`/members/search/?q=${encodeURIComponent(q.trim())}`)).results); }
      catch (e) { setErr(e instanceof Error ? e.message : "Search failed."); }
    }, 350);
    return () => { if (timer.current) clearTimeout(timer.current); };
  }, [q]);
  if (value) {
    return (
      <div className="field"><label>{label}</label>
        <div className="pick" aria-pressed="true" style={{ marginTop: 0, cursor: "default" }}>
          <div className="avatar">{value.name.charAt(0).toUpperCase()}</div>
          <div><b>{value.name}</b><div className="small muted">{value.category_label} · {value.member_number}</div></div>
          <button type="button" className="btn small ghost" onClick={() => { onChange(null); setQ(""); }}>Change</button>
        </div>
      </div>
    );
  }
  return (
    <>
      <Field label={label} htmlFor="mp" hint={hint}><input id="mp" className="input" type="search" autoComplete="off" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Full name or NRC number" /></Field>
      {err && <Alert kind="red">{err}</Alert>}
      {hits?.map((h) => (
        <button key={h.party_id} type="button" className="pick" onClick={() => onChange(h)}>
          <div className="avatar">{h.name.charAt(0).toUpperCase()}</div>
          <div><b>{h.name}</b><div className="small muted">{h.category_label} · {h.member_number}</div></div>
          <span className="badge green">Member</span>
        </button>
      ))}
      {hits && hits.length === 0 && <Alert>No registered member found. They must join ZAMCOPS before you can register a work for them.</Alert>}
    </>
  );
}
