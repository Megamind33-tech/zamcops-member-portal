"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, LoadError, Loading, Empty } from "@/components/ui";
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
      <div className="page">
        <section className="panel">
          <div className="top"><div className="row"><h1>My Catalogues</h1></div><div className="fig mn">Catalogues are for publishers</div><div className="s">For publishers only.</div></div>
        </section>
      </div>
    );
  }
  async function create(e: React.FormEvent) {
    e.preventDefault();
    try { const c = await post<CatalogueDetail>("/catalogues/", { name }); router.push(`/catalogues/${c.id}`); } catch (x) { setErr(x instanceof Error ? x.message : "Failed"); }
  }
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>My Catalogues</h1></div>
          <div className="fig num">{data?.length ?? 0}</div>
          <div className="s">{t?.catalogue ? `${kwacha(t.catalogue.amount)} for every ${t.catalogue.block_size} songs or fewer.` : "Many songs at once."}</div>
        </div>
        {err && <Alert kind="red">{err}</Alert>}
        <form onSubmit={create} className="new-form">
          <input id="cn" aria-label="New catalogue name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="New catalogue name, e.g. 2024 releases" />
          <button className="btn" disabled={!name.trim()}>Create catalogue</button>
        </form>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Your catalogues</h2></div>
        {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.length === 0 ? (
          <Empty title="No catalogues yet">Create one, then upload a CSV or Excel list of your works.</Empty>
        ) : data.map((c) => (
          <Link key={c.id} href={`/catalogues/${c.id}`} className="entry">
            <span className="thumb coin" aria-hidden>{c.name.charAt(0).toUpperCase()}</span>
            <span><b>{c.name}</b><small className="num">{c.song_count} songs · fee {kwacha(c.fee_total)} · paid {kwacha(c.paid_total)}</small></span>
            <Badge status={c.status} label={c.status_label} />
          </Link>
        ))}
      </section>
    </div>
  );
}
export default function Page() { return <NeedsActive><Body /></NeedsActive>; }
