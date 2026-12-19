"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Empty, Field, Loading, LoadError, PageHead } from "@/components/ui";
import { post } from "@/lib/api";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Catalogue, CatalogueDetail, Tariffs } from "@/lib/types";

function Body() {
  const { member } = useSession();
  const router = useRouter();
  const { data, error, loading, reload } = useApi<Catalogue[]>(member?.category === "PUBLISHER" ? "/catalogues/" : null);
  const t = useApi<Tariffs>("/tariffs/").data;
  const [name, setName] = useState("");
  const [err, setErr] = useState("");
  if (member?.category !== "PUBLISHER") return <Empty title="Catalogues are for publishers">Composers and authors register works one at a time.</Empty>;
  async function create(e: React.FormEvent) {
    e.preventDefault();
    try { const c = await post<CatalogueDetail>("/catalogues/", { name }); router.push(`/catalogues/${c.id}`); } catch (x) { setErr(x instanceof Error ? x.message : "Failed"); }
  }
  return (
    <>
      <PageHead title="My Catalogues" lead={t?.catalogue ? `Upload your works in bulk. The fee is ${kwacha(t.catalogue.amount)} for every ${t.catalogue.block_size} songs or part of ${t.catalogue.block_size}.` : "Upload your works in bulk."} />
      {err && <Alert kind="red">{err}</Alert>}
      <form onSubmit={create} className="card row" style={{ alignItems: "end", marginBottom: 16 }}>
        <div style={{ flex: 1, minWidth: 200 }}><Field label="New catalogue name" htmlFor="cn"><input id="cn" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. 2024 releases" /></Field></div>
        <button className="btn copper" style={{ marginBottom: 14 }} disabled={!name.trim()}>Create catalogue</button>
      </form>
      {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? <Empty title="No catalogues yet">Create one, then upload a CSV or Excel list of your works.</Empty> : (
        <table className="table card" style={{ padding: 8 }}>
          <thead><tr><th>Name</th><th>Songs</th><th>Fee</th><th>Paid</th><th>Status</th></tr></thead>
          <tbody>{data.map((c) => <tr key={c.id}><td data-label="Name"><Link className="rowlink" href={`/catalogues/${c.id}`}>{c.name}</Link></td><td data-label="Songs" className="num">{c.song_count}</td><td data-label="Fee" className="num">{kwacha(c.fee_total)}</td><td data-label="Paid" className="num">{kwacha(c.paid_total)}</td><td data-label="Status"><Badge status={c.status} label={c.status_label} /></td></tr>)}</tbody>
        </table>
      )}
    </>
  );
}
export default function Page() { return <NeedsActive><Body /></NeedsActive>; }
