"use client";
import Link from "next/link";
import { useState } from "react";
import { MemberPicker } from "@/components/MemberPicker";
import { Alert, Field, LoadError } from "@/components/ui";
import { ApiError, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Artist, MemberHit } from "@/lib/types";

const blank = { name: "", stage_name: "", phone: "", email: "", notes: "" };

function AddArtist({ done }: { done: () => void }) {
  const [f, setF] = useState(blank);
  const [link, setLink] = useState<MemberHit | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      await post("/me/artists/", link ? { party_id: link.party_id, stage_name: f.stage_name, phone: f.phone, notes: f.notes } : f);
      setF(blank); setLink(null); done();
    } catch (x) { setErr(x instanceof ApiError ? x.message : "Could not add the artist."); } finally { setBusy(false); }
  }
  const set = (k: keyof typeof blank) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <form onSubmit={submit} className="card" noValidate>
      <div className="pf-head" style={{ marginTop: 0 }}><h2>Add an artist</h2></div>
      <p className="muted small" style={{ marginTop: -6 }}>Anyone you publish or administer works for. They do not need to be a ZAMCOPS member. Adding them here does not make them one.</p>
      {err && <Alert kind="red">{err}</Alert>}
      <MemberPicker label="Already a ZAMCOPS member?" hint="Search by name to link their member record. Leave empty for someone who is not a member." value={link} onChange={setLink} />
      <div className="grid g2">
        {!link && <Field label="Legal name" htmlFor="an"><input id="an" className="input" value={f.name} onChange={set("name")} /></Field>}
        <Field label="Stage name" htmlFor="as" hint="Shown on your roster. Optional."><input id="as" className="input" value={f.stage_name} onChange={set("stage_name")} /></Field>
        <Field label="Mobile number" htmlFor="ap" hint="Optional"><input id="ap" className="input" type="tel" inputMode="tel" value={f.phone} onChange={set("phone")} /></Field>
        {!link && <Field label="Email" htmlFor="ae" hint="Optional"><input id="ae" className="input" type="email" value={f.email} onChange={set("email")} /></Field>}
      </div>
      <button className="btn" disabled={busy || (!link && f.name.trim().length < 2)}>{busy ? "Adding…" : "Add to my roster"}</button>
    </form>
  );
}

function Body() {
  const { member } = useSession();
  const { data, error, loading, reload } = useApi<Artist[]>(member?.category === "PUBLISHER" ? "/me/artists/" : null);
  if (member?.category !== "PUBLISHER") {
    return (
      <div className="phones" data-theme="dark">
        <section className="phone">
          <div className="st-card"><div className="row"><b>My Artists</b></div><div className="fig mn">Artists are for publishers</div><div className="s">Composers and authors register their own works.</div></div>
        </section>
      </div>
    );
  }
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>My Artists</b></div>
          <div className="fig num">{data?.length ?? 0}</div>
          <div className="s">The artists you represent. Register their works on their behalf, and see how each artist&apos;s catalogue is going.</div>
        </div>
        {member.status !== "ACTIVE" && <Alert>You can build your roster now. Registering works for them opens once your membership is approved.</Alert>}
      </section>
      <section className="phone">
        <div className="pf-head"><h2>Your roster</h2></div>
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No artists on your roster yet</h2><p className="st-empty">Add your first artist below. Then choose them when you register a work.</p></div>
        ) : data.map((a) => (
          <Link key={a.id} href={`/artists/${a.id}`} className="pf-item">
            <span className="pf-thumb coin" aria-hidden>{a.display_name.charAt(0).toUpperCase()}</span>
            <span><b>{a.display_name}</b><small>{a.stage_name && a.stage_name !== a.name ? `${a.name} · ` : ""}{a.is_member ? `Member ${a.member_number}` : "Not a ZAMCOPS member"}</small><small className="num">{a.works} works · {a.approved} approved · {a.pending} in review</small></span>
            <span className="pf-amt num">{a.works}</span>
          </Link>
        ))}
      </section>
      <section className="phone">
        <AddArtist done={() => void reload()} />
      </section>
    </div>
  );
}
export default function Page() { return <Body />; }
