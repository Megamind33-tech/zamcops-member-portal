"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { Cover } from "@/components/Cover";
import { Alert, Badge, Field, Loading, LoadError } from "@/components/ui";
import { api, patch } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { ArtistDetail } from "@/lib/types";

function Body() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: a, error, loading, reload } = useApi<ArtistDetail>(`/me/artists/${id}/`);
  const [edit, setEdit] = useState<{ stage_name: string; phone: string; notes: string } | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  if (loading) return <Loading />;
  if (error || !a) return <LoadError message={error || "Artist not found."} retry={reload} />;
  async function save(e: React.FormEvent) {
    e.preventDefault();
    try { await patch(`/me/artists/${id}/`, edit); setEdit(null); setMsg("Saved."); await reload(); } catch (x) { setErr(x instanceof Error ? x.message : "Could not save."); }
  }
  async function remove() {
    if (!confirm(`Remove ${a!.display_name} from your roster? Their works stay registered.`)) return;
    try { await api(`/me/artists/${id}/`, { method: "DELETE" }); router.replace("/artists"); } catch (x) { setErr(x instanceof Error ? x.message : "Could not remove."); }
  }
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Artist</b></div>
          <div className="fig mn">{a.display_name}</div>
          <div className="s">{a.is_member ? `ZAMCOPS member ${a.member_number}` : "Not a ZAMCOPS member"}{a.name !== a.display_name ? ` · ${a.name}` : ""} · on your roster since {date(a.added)}</div>
          <div className="pf-tools" style={{ marginTop: 12 }}>
            <Link className="st-card-btn" style={{ marginTop: 0 }} href={`/works/new?artist=${a.party_id}`}>Register a work for them</Link>
            <Link className="btn small" href="/artists">← All artists</Link>
          </div>
        </div>
        {msg && <Alert kind="green">{msg}</Alert>}
        {err && <Alert kind="red">{err}</Alert>}
        <div className="pf-stats">
          {([["Works", a.works], ["Approved", a.approved], ["In review", a.pending], ["Drafts", a.draft]] as const).map(([l, v]) => <div key={l}><span>{l}</span><b className="num">{v}</b></div>)}
        </div>
      </section>
      <section className="phone">
        <div className="pf-head"><h2>Their works</h2></div>
        {a.recent_works.length === 0 ? <p className="st-empty">No works yet. Register the first one on their behalf.</p> : a.recent_works.map((w) => (
          <Link key={w.id} href={`/works/${w.id}`} className="pf-item">
            <span className="pf-thumb"><Cover workId={w.id} title={w.title} has={w.has_artwork} /></span>
            <span><b>{w.title}</b><small className="num">{w.reference}</small></span>
            <Badge status={w.status} label={w.status_label} />
          </Link>
        ))}
      </section>
      <section className="phone">
        <div className="pf-head"><h2>Details</h2></div>
        {edit ? (
          <form onSubmit={save}>
            <Field label="Stage name" htmlFor="es"><input id="es" className="input" value={edit.stage_name} onChange={(e) => setEdit({ ...edit, stage_name: e.target.value })} /></Field>
            <Field label="Mobile number" htmlFor="ep"><input id="ep" className="input" value={edit.phone} onChange={(e) => setEdit({ ...edit, phone: e.target.value })} /></Field>
            <Field label="Notes" htmlFor="en"><input id="en" className="input" value={edit.notes} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} /></Field>
            <div className="pf-tools"><button className="btn">Save</button><button type="button" className="btn ghost" onClick={() => setEdit(null)}>Cancel</button></div>
          </form>
        ) : (
          <>
            <dl style={{ margin: 0, display: "grid", gap: 12 }}>
              <div><dt className="eyebrow">Legal name</dt><dd style={{ margin: 0 }}>{a.name}</dd></div>
              <div><dt className="eyebrow">Mobile</dt><dd style={{ margin: 0 }}>{a.phone || "Not given"}</dd></div>
              {!a.is_member && <div><dt className="eyebrow">Email</dt><dd style={{ margin: 0 }}>{a.email || "Not given"}</dd></div>}
              <div><dt className="eyebrow">Notes</dt><dd style={{ margin: 0 }}>{a.notes || "None"}</dd></div>
            </dl>
            <div className="pf-tools" style={{ marginTop: 16 }}>
              <button className="btn ghost small" onClick={() => setEdit({ stage_name: a.stage_name, phone: a.phone, notes: a.notes })}>Edit</button>
              <button className="btn danger small" onClick={() => void remove()}>Remove from roster</button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
export default function Page() { return <Body />; }
