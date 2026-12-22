"use client";
import { IconCoin } from "@/components/icons";
import { useEffect, useState } from "react";
import { KV, Pager, SlideOver, Tabs } from "@/components/StaffUi";
import { Alert, Badge, LoadError, Loading, Empty } from "@/components/ui";
import { api, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useStaff, type Page } from "@/lib/staff";
import { DistributionView, HolderStatement } from "@/components/WipoBrowse";
import { CorrectionsQueue } from "@/components/WipoMembers";

type Run = { started_at: string; finished_at: string | null; ok: boolean; names: number; distributions: number; lines: number; suggested: number; members: number; works: number; error: string } | null;
type Status = { configured: boolean; last_run: Run; names: number; matches: Record<string, number>; linked_members: number; lines: number; claims_open: number;
  distributions: { id: number; code: string; name: string; closed_date: string | null; lines: number; total: string; linked: string }[] };
type Name = { id: number; party_id: number; type: string; full_name: string; ipi: string; match: string; match_label: string;
  member: { id: number; name: string; number: string | null; ipi: string } | null; lines: number; total: string };
type Claim = { id: number; status: string; status_label: string; note: string; created_at: string; decision_note: string;
  member: { id: number; name: string; number: string | null }; distribution: { code: string; name: string; closed_date: string | null };
  line: { work_title: string; iswc: string; roles: string; amount: string; wipo_name: string } };
type Hit = { id: number; name: string; number: string | null; ipi: string };

const day = (d: string | null) => (d ? new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—");
const money = (v: string) => `K${Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const tone = (m: string) => (m === "CONFIRMED" ? "VERIFIED" : m === "SUGGESTED" ? "PENDING" : m === "REJECTED" ? "REJECTED" : "DRAFT");

function Match({ n, onDone }: { n: Name; onDone: (x: Name) => void }) {
  const [stmt, setStmt] = useState(false);
  const [q, setQ] = useState(""); const [hits, setHits] = useState<Hit[]>([]); const [err, setErr] = useState("");
  useEffect(() => {
    if (q.trim().length < 3) return;
    const t = setTimeout(() => { api<Hit[]>(`/staff/wipo/names/?find_member=${encodeURIComponent(q.trim())}`).then(setHits).catch(() => setHits([])); }, 250);
    return () => clearTimeout(t);
  }, [q]);
  const act = (a: string, body?: object) => post<Name>(`/staff/wipo/names/${n.id}/${a}/`, body).then(onDone).catch((x) => setErr(x.message));
  return (
    <div className="stack">
      {err && <Alert kind="red">{err}</Alert>}
      <div className="kv-grid">
        <KV k="WIPO Connect">{n.type} · party {n.party_id}</KV>
        <KV k="IPI">{n.ipi || "—"}</KV>
        <KV k="Past statements">{n.lines} line(s) · {money(n.total)}</KV>
        <KV k="Status">{n.match_label}</KV>
      </div>
      {n.lines > 0 && <button className="btn small ghost" onClick={() => setStmt(true)}>See statement</button>}
      {stmt && <HolderStatement nameId={n.id} onClose={() => setStmt(false)} />}
      {n.member && (
        <div className="rec-row"><span><b>{n.member.name}</b><small className="muted">{n.member.number ?? "No number"} · IPI {n.member.ipi || "—"}</small></span>
          {n.match !== "CONFIRMED" && <button className="btn small" onClick={() => act("confirm")}>Confirm</button>}</div>
      )}
      <div className="field">
        <span>{n.member ? "Or link a different member" : "Link to a member"}</span>
        <input className="input" placeholder="Name, member number or IPI" aria-label="Find member" value={q} onChange={(e) => setQ(e.target.value)} />
        {q.trim().length >= 3 && hits.map((h) => <button type="button" key={h.id} className="entry" onClick={() => act("confirm", { member_id: h.id })}><span><b>{h.name}</b><small>{h.number ?? "No number"} · IPI {h.ipi || "—"}</small></span></button>)}
      </div>
      {n.match !== "REJECTED" && <button className="btn ghost danger" onClick={() => window.confirm("Mark this record as not one of our members?") && act("reject")}>Not one of our members</button>}
      <p className="small muted">Confirming links every name of this WIPO Connect party. The member then sees their past statements.</p>
    </div>
  );
}

function Names() {
  const [tab, setTab] = useState("SUGGESTED"); const [page, setPage] = useState(1); const [q, setQ] = useState(""); const [open, setOpen] = useState<Name | null>(null);
  const { data, error, loading, reload } = useApi<Page<Name>>(`/staff/wipo/names/?match=${tab}&page=${page}&q=${encodeURIComponent(q)}`);
  return (
    <div className="stack">
      <Tabs value={tab} onChange={(t) => { setTab(t); setPage(1); }} items={[["SUGGESTED", "Suggested"], ["WITH_MONEY", "Unmatched with money"], ["CONFIRMED", "Linked"], ["ALL", "All"]]} />
      <input className="input" placeholder="Search name or IPI" aria-label="Search WIPO Connect names" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? <Empty title="Nothing here">No name fits this list or search.</Empty> : (
        <>
          {data.results.map((n) => (
            <button key={n.id} className="entry" onClick={() => setOpen(n)}>
              <span className="thumb coin" aria-hidden>{(n.full_name || "?").charAt(0)}</span>
              <span><b>{n.full_name || "(no name)"}</b><small>{n.type} · IPI {n.ipi || "—"}{n.member ? `, linked to ${n.member.name}` : ""}</small><small className="role-line">{n.lines} line(s) · {money(n.total)}</small></span>
              <Badge status={tone(n.match)} label={n.match_label} />
            </button>
          ))}
          <Pager page={data.page} pages={data.pages} onPage={setPage} />
        </>
      )}
      {open && <SlideOver title={open.full_name || "WIPO Connect name"} eyebrow="Match a member" onClose={() => setOpen(null)}><Match n={open} onDone={(x) => { setOpen(x); reload(); }} /></SlideOver>}
    </div>
  );
}

function Claims() {
  const [tab, setTab] = useState("OPEN"); const [page, setPage] = useState(1); const [open, setOpen] = useState<Claim | null>(null);
  const [note, setNote] = useState(""); const [err, setErr] = useState("");
  const { data, error, loading, reload } = useApi<Page<Claim>>(`/staff/wipo/claims/?status=${tab}&page=${page}`);
  const decide = (a: string) => post<Claim>(`/staff/wipo/claims/${open!.id}/${a}/`, { note }).then((x) => { setOpen(x); setNote(""); reload(); }).catch((x) => setErr(x.message));
  return (
    <div className="stack">
      <Tabs value={tab} onChange={(t) => { setTab(t); setPage(1); }} items={[["OPEN", "Waiting"], ["ACCEPTED", "Credited"], ["DECLINED", "Declined"]]} />
      {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? <Empty title="No claims">Payments that members say they never received appear here.</Empty> : (
        <>
          {data.results.map((c) => (
            <button key={c.id} className="entry" onClick={() => { setOpen(c); setErr(""); }}>
              <span className="thumb coin" aria-hidden><IconCoin /></span>
              <span><b>{c.member.name}</b><small>{c.line.work_title || "Untitled"} · {c.distribution.code}</small><small className="role-line">{money(c.line.amount)} · {day(c.created_at)}</small></span>
              <Badge status={c.status === "OPEN" ? "PENDING" : c.status === "ACCEPTED" ? "VERIFIED" : "REJECTED"} label={c.status_label} />
            </button>
          ))}
          <Pager page={data.page} pages={data.pages} onPage={setPage} />
        </>
      )}
      {open && (
        <SlideOver title={`${money(open.line.amount)} · ${open.member.name}`} eyebrow="Statement claim" onClose={() => setOpen(null)}>
          <div className="stack">
            {err && <Alert kind="red">{err}</Alert>}
            <div className="kv-grid">
              <KV k="Distribution">{open.distribution.name} ({open.distribution.code})</KV>
              <KV k="Closed">{day(open.distribution.closed_date)}</KV>
              <KV k="Song">{open.line.work_title || "—"}{open.line.iswc ? ` · ${open.line.iswc}` : ""}</KV>
              <KV k="WIPO Connect name">{open.line.wipo_name} · {open.line.roles}</KV>
            </div>
            {open.note && <p className="small"><b>Member says:</b> {open.note}</p>}
            {open.status === "OPEN" ? (
              <>
                <p className="small muted">Check the payment records for this distribution. Crediting adds the amount to the member&apos;s royalty balance.</p>
                <label className="field"><span>Note (required to decline)</span><textarea className="input" value={note} onChange={(e) => setNote(e.target.value)} /></label>
                <div className="row"><button className="btn" onClick={() => decide("accept")}>Credit {money(open.line.amount)}</button><button className="btn ghost danger" onClick={() => decide("decline")}>Decline</button></div>
              </>
            ) : <Alert kind={open.status === "ACCEPTED" ? "green" : "red"}>{open.status_label}{open.decision_note ? `: ${open.decision_note}` : ""}</Alert>}
          </div>
        </SlideOver>
      )}
    </div>
  );
}

export default function Wipo() {
  const { me } = useStaff();
  const { data: s, error, loading, reload } = useApi<Status>("/staff/wipo/");
  const [busy, setBusy] = useState(false); const [msg, setMsg] = useState<{ kind: "red" | "green"; text: string } | null>(null);
  const [view, setView] = useState<"names" | "claims" | "corrections">(me?.areas.wipo_names ? "names" : "claims");
  const [dist, setDist] = useState<number | null>(null);
  const syncNow = async () => {
    setBusy(true); setMsg(null);
    try { await post("/staff/wipo/"); setMsg({ kind: "green", text: "Copied the latest from WIPO Connect." }); reload(); } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Sync failed." }); } finally { setBusy(false); }
  };
  return (
    <div className="page">
      <section className="panel stack">
        {loading ? <Loading /> : error || !s ? <LoadError message={error} retry={reload} /> : (
          <>
            <div className="top">
              <div className="row"><h1>WIPO Connect</h1></div>
              <div className="fig num">{s.linked_members}</div>
              <div className="s">members linked · {s.matches.SUGGESTED ?? 0} suggested · {s.claims_open} claim(s) waiting</div>
              {s.configured && <button className="btn" disabled={busy} onClick={syncNow}>{busy ? "Copying…" : "Copy from WIPO Connect now"}</button>}
            </div>
            {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
            {!s.configured && <Alert kind="red">The link to WIPO Connect is not set up on this server yet.</Alert>}
            <p className="muted small">Last copy: {s.last_run ? `${day(s.last_run.started_at)} · ${s.last_run.ok ? `${s.last_run.members.toLocaleString()} members, ${s.last_run.works.toLocaleString()} works, ${s.last_run.names.toLocaleString()} names, ${s.last_run.lines.toLocaleString()} statement lines` : `failed: ${s.last_run.error}`}` : "never"}. Read-only: nothing is written into WIPO Connect.</p>
          </>
        )}
      </section>
      {s && (
        <section className="panel">
          <h2>Closed distributions</h2>
          {s.distributions.length === 0 ? <p className="muted small">None copied yet.</p> : s.distributions.map((d) => (
            <button key={d.id} className="entry" onClick={() => setDist(d.id)}>
              <span className="thumb coin" aria-hidden><IconCoin /></span>
              <span><b>{d.name || d.code}</b><small>{d.code} · closed {day(d.closed_date)}</small><small className="role-line">{d.lines.toLocaleString()} statement lines · {money(d.linked)} to linked members</small></span>
              <b className="num">{money(d.total)}</b>
            </button>
          ))}
        </section>
      )}
      {dist !== null && <DistributionView id={dist} onClose={() => setDist(null)} />}
      <section className="panel stack">
        <Tabs value={view} onChange={(v) => setView(v as "names" | "claims" | "corrections")} items={[
          ...(me?.areas.wipo_names ? [["names", "Match members"]] as [string, string][] : []),
          ...(me?.areas.wipo_claims ? [["claims", "Claims"]] as [string, string][] : []),
          ["corrections", "Corrections"]]} />
        {view === "corrections" ? <CorrectionsQueue /> : view === "names" && me?.areas.wipo_names ? <Names /> : me?.areas.wipo_claims ? <Claims /> : null}
      </section>
    </div>
  );
}
