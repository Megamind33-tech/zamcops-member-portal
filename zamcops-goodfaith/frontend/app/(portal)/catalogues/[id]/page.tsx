"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Declaration } from "@/components/Declaration";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Loading, LoadError } from "@/components/ui";
import { download, post, upload } from "@/lib/api";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import type { CatalogueDetail, Payment } from "@/lib/types";

type ImportResult = { created: number; errors: { row: number; title: string; problem: string }[]; catalogue: CatalogueDetail };

function Body({ id }: { id: string }) {
  const { data: c, error, loading, reload, setData } = useApi<CatalogueDetail>(`/catalogues/${id}/`);
  const [declared, setDeclared] = useState(false);
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (loading) return <Loading />;
  if (error || !c) return <LoadError message={error || "Catalogue not found."} retry={reload} />;

  async function addSong(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget; const f = new FormData(form);
    const q = (v: FormDataEntryValue | null) => `"${String(v ?? "").trim().replace(/"/g, '""')}"`;
    const csv = "title,composers,authors,publisher_share_percent,youtube_link\n" +
      ["title", "composers", "authors", "share", "youtube"].map((k) => q(k === "composers" || k === "authors" ? String(f.get(k) ?? "").replace(/[;,]/g, "|") : f.get(k))).join(",") + "\n";
    setBusy(true); setMsg(null);
    try {
      const fd = new FormData(); fd.set("file", new File([csv], "song.csv", { type: "text/csv" }));
      const r = await upload<ImportResult>(`/catalogues/${id}/import/`, fd);
      setData(r.catalogue);
      if (r.errors.length) setMsg({ kind: "red", text: r.errors[0].problem });
      else { setMsg({ kind: "green", text: "Song added." }); form.reset(); }
    } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not add the song." }); } finally { setBusy(false); }
  }
  const pay = async () => {
    try { const p = await post<Payment>(`/catalogues/${id}/pay/`, { declared }); await startPayment(p.reference); } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not start payment." }); }
  };
  const dl = (path: string, name: string) => download(path, name).catch((x) => setMsg({ kind: "red", text: x.message }));
  const outstanding = Number(c.fee_outstanding) > 0;

  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><b>Catalogue</b><Badge status={c.status} label={c.status_label} /></div>
          <h1 className="fig mn">{c.name}</h1>
          <div className="s">{c.song_count} song{c.song_count === 1 ? "" : "s"}</div>
          {outstanding && <Declaration checked={declared} onChange={setDeclared} />}
          {outstanding && <button className="btn" disabled={!declared} onClick={pay}>Pay {kwacha(c.fee_outstanding)} and submit</button>}
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        <div className="stats">
          <div><span>Songs</span><b className="num">{c.song_count}</b></div>
          <div><span>Fee</span><b className="num">{kwacha(c.fee_total)}</b></div>
          <div><span>Paid</span><b className="num">{kwacha(c.paid_total)}</b></div>
          <div><span>To pay</span><b className="num">{kwacha(c.fee_outstanding)}</b></div>
        </div>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Add a song</h2></div>
        <form className="song-form" onSubmit={addSong}>
          <label><span>Song title</span><input className="input" name="title" required maxLength={200} /></label>
          <label><span>Music by</span><input className="input" name="composers" required placeholder="Name, name" /></label>
          <label><span>Words by</span><input className="input" name="authors" placeholder="Name, name" /></label>
          <label><span>Your share %</span><input className="input" name="share" inputMode="decimal" required defaultValue="50" /></label>
          <label className="wide"><span>YouTube link</span><input className="input" name="youtube" type="url" inputMode="url" placeholder="https://youtu.be/…" /></label>
          <button className="btn wide" disabled={busy}>{busy ? "Adding…" : "Add song"}</button>
        </form>
        {c.song_count > 0 && <div className="tools"><button className="btn ghost" onClick={() => dl(`/catalogues/${id}/report.csv`, "catalogue-report.csv")}>Download list</button></div>}
      </section>
      {c.works.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h2>Songs</h2></div>
          {c.works.slice(0, 200).map((w) => (
            <Link key={w.id} href={`/works/${w.id}`} className="entry">
              <span className="thumb coin" aria-hidden>{w.title.charAt(0).toUpperCase()}</span>
              <span><b>{w.title}</b><small className="num">{w.reference}</small></span>
              <Badge status={w.status} label={w.status_label} />
            </Link>
          ))}
          {c.works.length > 200 && <p className="muted">Showing 200 of {c.song_count}. Download the report for the full list.</p>}
        </section>
      )}
    </div>
  );
}
export default function Page() { const { id } = useParams<{ id: string }>(); return <NeedsActive><Body id={id} /></NeedsActive>; }
