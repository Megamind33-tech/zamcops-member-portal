"use client";
import Link from "next/link";
import { NeedsActive } from "@/components/NeedsActive";
import { Badge, Empty, LinkBtn, Loading, LoadError, PageHead } from "@/components/ui";
import { useApi } from "@/lib/hooks";

type R = { id: number; reference: string; title: string; status: string; status_label: string; ownership: string; claims: { id: number; holder: string; mine: boolean; kind_label: string; rights_category: string; territory: string; percentage: string; verification: string; conflict: boolean }[] };

function Body() {
  const { data, error, loading, reload } = useApi<R[]>("/me/rights/");
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const mine = data.flatMap((w) => w.claims.filter((c) => c.mine));
  return (
    <>
      <PageHead title="My Rights" lead="Your share in each work, as declared and as verified by ZAMCOPS." />
      {data.length === 0 ? <Empty title="No rights recorded yet" action={<LinkBtn href="/works/new" kind="copper">Register a work</LinkBtn>}>Declare ownership when you register a work and it will be listed here.</Empty> : (
        <>
          <div className="grid g3" style={{ marginBottom: 16 }}>
            <div className="card stat"><div className="v num">{data.length}</div><div className="l">Works with rights</div></div>
            <div className="card stat"><div className="v num">{mine.filter((c) => c.verification === "VERIFIED").length}</div><div className="l">Verified claims of yours</div></div>
            <div className="card stat"><div className="v num">{data.filter((w) => w.ownership !== "complete").length}</div><div className="l">Works needing attention</div></div>
          </div>
          {data.map((w) => (
            <section key={w.id} className="card" style={{ marginBottom: 12 }}>
              <div className="row spread"><h2 style={{ margin: 0 }}><Link href={`/works/${w.id}`}>{w.title}</Link></h2><span className="row"><Badge status={w.ownership} label={`Ownership ${w.ownership}`} /><Badge status={w.status} label={w.status_label} /></span></div>
              {w.claims.length === 0 ? <p className="muted">No ownership declared yet.</p> : (
                <table className="table"><thead><tr><th>Holder</th><th>Kind</th><th>Right</th><th>Territory</th><th>Share</th><th>Status</th></tr></thead><tbody>
                  {w.claims.map((c) => <tr key={c.id}><td data-label="Holder"><b>{c.holder}</b>{c.mine && " (you)"}</td><td data-label="Kind">{c.kind_label}</td><td data-label="Right">{c.rights_category}</td><td data-label="Territory">{c.territory}</td><td data-label="Share" className="num">{c.percentage}%</td><td data-label="Status"><Badge status={c.conflict ? "conflict" : c.verification} label={c.conflict ? "Conflict" : c.verification} /></td></tr>)}
                </tbody></table>
              )}
            </section>
          ))}
        </>
      )}
    </>
  );
}
export default function RightsPage() { return <NeedsActive><Body /></NeedsActive>; }
