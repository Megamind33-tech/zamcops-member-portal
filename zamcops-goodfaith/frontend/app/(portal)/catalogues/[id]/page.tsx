"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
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
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const [problems, setProblems] = useState<ImportResult["errors"]>([]);
  const [busy, setBusy] = useState(false);
  if (loading) return <Loading />;
  if (error || !c) return <LoadError message={error || "Catalogue not found."} retry={reload} />;

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0]; e.target.value = "";
    if (!f) return;
    setBusy(true); setMsg(null);
    try {
      const fd = new FormData(); fd.set("file", f);
      const r = await upload<ImportResult>(`/catalogues/${id}/import/`, fd);
      setData(r.catalogue); setProblems(r.errors);
      setMsg({ kind: r.errors.length ? "" : "green", text: `${r.created} song${r.created === 1 ? "" : "s"} added${r.errors.length ? `; ${r.errors.length} row${r.errors.length === 1 ? "" : "s"} need fixing` : ""}.` });
    } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Import failed." }); } finally { setBusy(false); }
  }
  const pay = async () => {
    try { const p = await post<Payment>(`/catalogues/${id}/pay/`); await startPayment(p.reference); } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not start payment." }); }
  };
  const dl = (path: string, name: string) => download(path, name).catch((x) => setMsg({ kind: "red", text: x.message }));
  const outstanding = Number(c.fee_outstanding) > 0;

  return (
    <div className="phones" data-theme="dark">
      <section className="phone">
        <div className="st-card">
          <div className="row"><b>Catalogue</b><Badge status={c.status} label={c.status_label} /></div>
          <div className="fig mn">{c.name}</div>
          <div className="s">{c.song_count} song{c.song_count === 1 ? "" : "s"} · {c.calculation}</div>
          {outstanding && <button className="st-card-btn" onClick={pay}>Pay {kwacha(c.fee_outstanding)} and submit</button>}
        </div>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        <div className="pf-stats">
          <div><span>Songs</span><b className="num">{c.song_count}</b></div>
          <div><span>Fee</span><b className="num">{kwacha(c.fee_total)}</b></div>
          <div><span>Paid</span><b className="num">{kwacha(c.paid_total)}</b></div>
          <div><span>To pay</span><b className="num">{kwacha(c.fee_outstanding)}</b></div>
        </div>
      </section>
      <section className="phone">
        <div className="pf-head"><h2>Upload songs</h2></div>
        <p className="st-empty">CSV or Excel, up to 5 MB. Rows with problems are skipped and listed so you can fix and re-upload them.</p>
        <div className="pf-tools">
          <label className="btn" style={{ cursor: "pointer" }}>{busy ? "Importing…" : "Choose file"}<input type="file" hidden disabled={busy} accept=".csv,.xlsx" onChange={onFile} /></label>
          <button className="btn ghost" onClick={() => dl("/catalogues/template.csv", "template.csv")}>Download template</button>
          {(problems.length > 0 || c.has_import_errors) && <button className="btn ghost" onClick={() => dl(`/catalogues/${id}/errors.csv`, "import-problems.csv")}>Download problem rows</button>}
          {c.song_count > 0 && <button className="btn ghost" onClick={() => dl(`/catalogues/${id}/report.csv`, "catalogue-report.csv")}>Download report</button>}
        </div>
        {problems.length > 0 && (
          <table className="table" style={{ marginTop: 14 }}><thead><tr><th>Row</th><th>Title</th><th>Problem</th></tr></thead><tbody>
            {problems.slice(0, 50).map((p, i) => <tr key={i}><td data-label="Row" className="num">{p.row}</td><td data-label="Title">{p.title || "—"}</td><td data-label="Problem">{p.problem}</td></tr>)}
          </tbody></table>
        )}
        <div className="pf-head"><h2>Submit</h2></div>
        {outstanding ? <><p className="st-empty">Paying {kwacha(c.fee_outstanding)} submits these songs to ZAMCOPS. Each work is still reviewed individually.</p><div className="pf-tools"><button className="btn" onClick={pay}>Pay {kwacha(c.fee_outstanding)} and submit</button></div></> : <p className="st-empty">{c.song_count === 0 ? "Upload songs to see the fee." : "Nothing left to pay."}</p>}
      </section>
      {c.works.length > 0 && (
        <section className="phone">
          <div className="pf-head"><h2>Songs</h2></div>
          {c.works.slice(0, 200).map((w) => (
            <Link key={w.id} href={`/works/${w.id}`} className="pf-item">
              <span className="pf-thumb coin" aria-hidden>{w.title.charAt(0).toUpperCase()}</span>
              <span><b>{w.title}</b><small className="num">{w.reference}</small></span>
              <Badge status={w.status} label={w.status_label} />
            </Link>
          ))}
          {c.works.length > 200 && <p className="st-empty">Showing 200 of {c.song_count}. Download the report for the full list.</p>}
        </section>
      )}
    </div>
  );
}
export default function Page() { const { id } = useParams<{ id: string }>(); return <NeedsActive><Body id={id} /></NeedsActive>; }
