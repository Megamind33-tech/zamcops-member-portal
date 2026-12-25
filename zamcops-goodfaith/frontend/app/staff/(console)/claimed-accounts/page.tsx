"use client";
import Link from "next/link";
import { useState } from "react";
import { Pager, Tabs } from "@/components/StaffUi";
import { Alert, Badge, Empty, LoadError, Loading } from "@/components/ui";
import { download, post } from "@/lib/api";
import { date } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Stage = "paid" | "unpaid" | "active" | "unclaimed";
type Row = { id: number | string; name: string; number: string | null; category_label: string; phone: string; email: string; claimed_on: string | null; paid_on: string | null; why: string; text: string; who: string; link: string };
type Resp = Page<Row> & { counts: Record<Stage, number>; reasons: { why: string; text: string; count: number }[] };

const ABOUT: Record<Stage, string> = {
  paid: "Members are activated as soon as their payment is confirmed. Anyone listed here paid but still needs one step.",
  unpaid: "They claimed their account but the fee is not in. Each row says where they stopped, so you know what to help with.",
  active: "They claimed their account, paid, and are active.",
  unclaimed: "They are on the ZAMCOPS register but have not opened their portal account.",
};

/** Members from the ZAMCOPS register: who has claimed their portal account, who has not, and what holds each one up. */
export default function ClaimedAccounts() {
  const [stage, setStage] = useState<Stage>("paid"); const [why, setWhy] = useState(""); const [q, setQ] = useState(""); const [page, setPage] = useState(1);
  const [note, setNote] = useState(""); const [err, setErr] = useState(""); const [acting, setActing] = useState<Row["id"] | null>(null);
  const filters = `stage=${stage}&why=${why}${q ? `&q=${encodeURIComponent(q)}` : ""}`;
  const { data, error, loading, reload } = useApi<Resp>(`/staff/members/claimed/?${filters}&page=${page}`);
  const c = data?.counts;
  const tab = (k: Stage, label: string): [string, string] => [k, c ? `${label} (${c[k].toLocaleString()})` : label];
  async function activate(r: Row) {
    setActing(r.id); setErr(""); setNote("");
    try { const o = await post<{ member_number: string }>(`/staff/members/${r.id}/activate/`); setNote(`${r.name} is active. Member number ${o.member_number}.`); await reload(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not activate. Try again."); } finally { setActing(null); }
  }
  return (
    <div className="page">
      <section className="panel stack">
        <div className="top">
          <div className="row"><h1>Claimed accounts</h1></div>
          <div className="fig num">{c ? (c.paid + c.unpaid + c.active).toLocaleString() : "—"}</div>
          <div className="s">people from the ZAMCOPS register have claimed their account{c ? `. ${c.unclaimed.toLocaleString()} have not` : ""}.</div>
          <button className="btn" onClick={() => download(`/staff/members/claimed.csv?${filters}`, "zamcops-claimed-accounts.csv").catch((x) => setErr(x.message))}>Download this list (CSV)</button>
        </div>
        <Tabs value={stage} onChange={(v) => { setStage(v as Stage); setWhy(""); setPage(1); }} items={[tab("paid", "Paid, one step left"), tab("unpaid", "Claimed, not paid"), tab("active", "Active"), tab("unclaimed", "Not claimed")]} />
        <div className="search"><input className="input" type="search" placeholder="Name, number, email, phone" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        <select className="input" aria-label="What is holding them up" value={why} onChange={(e) => { setWhy(e.target.value); setPage(1); }}>
          <option value="">Every reason</option>{data?.reasons.map((r) => <option key={r.why} value={r.why}>{r.text} ({r.count.toLocaleString()})</option>)}
        </select>
        <p className="muted small">{ABOUT[stage]}</p>
        {note && <Alert kind="green">{note}</Alert>}
        {err && <Alert kind="red">{err}</Alert>}
      </section>
      <section className="panel">
        {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <Empty title="No one here">{q || why ? "Nobody matches. Clear the search or choose every reason." : "Nobody is at this step right now."}</Empty>
        ) : (
          <>
            <table className="table">
              <thead><tr><th>Name</th><th>Contact</th><th>{stage === "unclaimed" ? "Category" : "Claimed"}</th><th>Where they are</th><th></th></tr></thead>
              <tbody>{data.results.map((r) => (
                <tr key={r.id}>
                  <td data-label="Name"><Link className="rowlink" href={r.link}>{r.name}</Link><div className="small muted mono">{r.number || "—"}</div></td>
                  <td data-label="Contact" className="small wrap-anywhere">{r.phone && <>{r.phone}<br /></>}{r.email || (r.phone ? "" : "—")}</td>
                  <td data-label={stage === "unclaimed" ? "Category" : "Claimed"} className="small">{stage === "unclaimed" ? r.category_label : <>{date(r.claimed_on)}{r.paid_on && <><br /><span className="muted">Paid {date(r.paid_on)}</span></>}</>}</td>
                  <td data-label="Where they are">{r.text}{r.who && <div><Badge status={r.who === "ZAMCOPS" ? "PENDING" : "DRAFT"} label={r.who === "ZAMCOPS" ? "ZAMCOPS to act" : "Waiting for them"} /></div>}</td>
                  <td>{r.why === "activate" && <button className="btn small" disabled={acting === r.id} onClick={() => activate(r)}>{acting === r.id ? "Activating…" : "Activate"}</button>}</td>
                </tr>))}</tbody>
            </table>
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
    </div>
  );
}
