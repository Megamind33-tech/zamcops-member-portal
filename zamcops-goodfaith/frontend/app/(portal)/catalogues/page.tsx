"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, LoadError } from "@/components/ui";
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
  if (member?.category !== "PUBLISHER") {
    return (
      <div className="phones" data-theme="dark">
        <section className="phone">
          <div className="st-card"><div className="row"><b>My Catalogues</b></div><div className="fig mn">Catalogues are for publishers</div><div className="s">Composers and authors register works one at a time.</div></div>
        </section>
      </div>
    );
  }
  async function create(e: React.FormEvent) {
    e.preventDefault();
    try { const c = await post<CatalogueDetail>("/catalogues/", { name }); router.push(`/catalogues/${c.id}`); } catch (x) { setErr(x instanceof Error ? x.message : "Failed"); }
  }
  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>My Catalogues</b></div>
          <div className="fig num">{data?.length ?? 0}</div>
          <div className="s">{t?.catalogue ? `Upload your works in bulk. The fee is ${kwacha(t.catalogue.amount)} for every ${t.catalogue.block_size} songs or part of ${t.catalogue.block_size}.` : "Upload your works in bulk."}</div>
        </div>
        {err && <Alert kind="red">{err}</Alert>}
        <form onSubmit={create} className="pf-new">
          <input id="cn" aria-label="New catalogue name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="New catalogue name, e.g. 2024 releases" />
          <button className="btn" disabled={!name.trim()}>Create catalogue</button>
        </form>
      </section>
      <section className="phone">
        <div className="pf-head"><h2>Your catalogues</h2></div>
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No catalogues yet</h2><p className="st-empty">Create one, then upload a CSV or Excel list of your works.</p></div>
        ) : data.map((c) => (
          <Link key={c.id} href={`/catalogues/${c.id}`} className="pf-item">
            <span className="pf-thumb coin" aria-hidden>{c.name.charAt(0).toUpperCase()}</span>
            <span><b>{c.name}</b><small className="num">{c.song_count} songs · fee {kwacha(c.fee_total)} · paid {kwacha(c.paid_total)}</small></span>
            <Badge status={c.status} label={c.status_label} />
          </Link>
        ))}
      </section>
    </div>
  );
}
export default function Page() { return <NeedsActive><Body /></NeedsActive>; }
