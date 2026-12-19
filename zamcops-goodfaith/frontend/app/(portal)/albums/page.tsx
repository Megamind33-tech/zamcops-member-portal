"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Empty, Field, Loading, LoadError, PageHead } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Album, AlbumDetail } from "@/lib/types";

function Body() {
  const router = useRouter();
  const { data, error, loading, reload } = useApi<Album[]>("/albums/");
  const [title, setTitle] = useState(""); const [err, setErr] = useState("");
  async function create(e: React.FormEvent) {
    e.preventDefault();
    try { const a = await post<AlbumDetail>("/albums/", { title }); router.push(`/albums/${a.id}`); } catch (x) { setErr(x instanceof Error ? x.message : "Failed"); }
  }
  return (
    <>
      <PageHead title="Albums" lead="An album or EP holds up to 10 tracks. You add the front cover, back cover and studio receipt once, for all of them." />
      {err && <Alert kind="red">{err}</Alert>}
      <form onSubmit={create} className="card row" style={{ alignItems: "end", marginBottom: 16 }}>
        <div style={{ flex: 1, minWidth: 200 }}><Field label="New album title" htmlFor="at"><input id="at" className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Kopala Nights" /></Field></div>
        <button className="btn copper" style={{ marginBottom: 14 }} disabled={!title.trim()}>Start album</button>
      </form>
      {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? <Empty title="No albums yet">Single works are registered from My Works. Start an album when you are releasing several tracks together.</Empty> : (
        <table className="table card" style={{ padding: 8 }}>
          <thead><tr><th>Album</th><th>Tracks</th><th>Covers</th><th>Receipt</th><th>Status</th></tr></thead>
          <tbody>{data.map((a) => (
            <tr key={a.id}><td data-label="Album"><Link className="rowlink" href={`/albums/${a.id}`}>{a.title}</Link><div className="small muted num">{a.reference}</div></td>
              <td data-label="Tracks" className="num">{a.track_count} / {a.max_tracks}</td><td data-label="Covers">{a.has_artwork && a.has_artwork_back ? "Front + back" : a.has_artwork || a.has_artwork_back ? "One missing" : "None"}</td>
              <td data-label="Receipt">{a.has_receipt ? "Attached" : "Missing"}</td><td data-label="Status"><Badge status={a.status} label={a.status_label} /></td></tr>))}</tbody>
        </table>
      )}
    </>
  );
}
export default function Page() { return <NeedsActive><Body /></NeedsActive>; }
