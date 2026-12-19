"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Loading, LoadError, PageHead } from "@/components/ui";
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
    <>
      <PageHead eyebrow="Catalogue" title={c.name} actions={<Badge status={c.status} label={c.status_label} />} />
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <div className="grid g3" style={{ marginBottom: 16 }}>
        <div className="card stat"><div className="v num">{c.song_count}</div><div className="l">Songs in this catalogue</div></div>
        <div className="card stat"><div className="v num">{kwacha(c.fee_total)}</div><div className="l">{c.calculation}</div></div>
        <div className="card stat"><div className="v num">{kwacha(c.fee_outstanding)}</div><div className="l">Still to pay ({kwacha(c.paid_total)} paid)</div></div>
      </div>
      <section className="card" style={{ marginBottom: 16 }}>
        <h2>Upload songs</h2>
        <p className="muted small" style={{ marginTop: -6 }}>CSV or Excel, up to 5 MB. Rows with problems are skipped and listed so you can fix and re-upload them.</p>
        <div className="row">
          <label className="btn copper" style={{ cursor: "pointer" }}>{busy ? "Importing…" : "Choose file"}<input type="file" hidden disabled={busy} accept=".csv,.xlsx" onChange={onFile} /></label>
          <button className="btn ghost" onClick={() => dl("/catalogues/template.csv", "template.csv")}>Download template</button>
          {(problems.length > 0 || c.has_import_errors) && <button className="btn ghost" onClick={() => dl(`/catalogues/${id}/errors.csv`, "import-problems.csv")}>Download problem rows</button>}
          {c.song_count > 0 && <button className="btn ghost" onClick={() => dl(`/catalogues/${id}/report.csv`, "catalogue-report.csv")}>Download report</button>}
        </div>
        {problems.length > 0 && (
          <table className="table" style={{ marginTop: 14 }}><thead><tr><th>Row</th><th>Title</th><th>Problem</th></tr></thead><tbody>
            {problems.slice(0, 50).map((p, i) => <tr key={i}><td data-label="Row" className="num">{p.row}</td><td data-label="Title">{p.title || "—"}</td><td data-label="Problem">{p.problem}</td></tr>)}
          </tbody></table>
        )}
      </section>
      <section className="card" style={{ marginBottom: 16 }}>
        <h2>Submit</h2>
        {outstanding ? <><p>Paying {kwacha(c.fee_outstanding)} submits these songs to ZAMCOPS. Each work is still reviewed individually.</p><button className="btn copper" onClick={pay}>Pay {kwacha(c.fee_outstanding)} and submit</button></> : <p className="muted">{c.song_count === 0 ? "Upload songs to see the fee." : "Nothing left to pay."}</p>}
      </section>
      {c.works.length > 0 && (
        <section className="card">
          <h2>Songs</h2>
          <table className="table"><thead><tr><th>Title</th><th>Reference</th><th>Status</th></tr></thead><tbody>
            {c.works.slice(0, 200).map((w) => <tr key={w.id}><td data-label="Title"><Link className="rowlink" href={`/works/${w.id}`}>{w.title}</Link></td><td data-label="Reference" className="num">{w.reference}</td><td data-label="Status"><Badge status={w.status} label={w.status_label} /></td></tr>)}
          </tbody></table>
          {c.works.length > 200 && <p className="muted small">Showing 200 of {c.song_count}. Download the report for the full list.</p>}
        </section>
      )}
    </>
  );
}
export default function Page() { const { id } = useParams<{ id: string }>(); return <NeedsActive><Body id={id} /></NeedsActive>; }
