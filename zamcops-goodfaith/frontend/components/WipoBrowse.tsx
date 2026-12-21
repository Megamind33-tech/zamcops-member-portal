"use client";
import { useState } from "react";
import { KV, Pager, SlideOver } from "@/components/StaffUi";
import { Badge, LoadError } from "@/components/ui";
import { useApi } from "@/lib/hooks";

export const money = (v: string | number) => `K${Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const day = (d: string | null) => (d ? new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");

type Holder = { id: number; full_name: string; ipi: string; type: string; match_label: string; member: { id: number; name: string } | null; lines: number; total: string };
type SLine = { id: number; work_title: string; iswc: string; roles: string; amount: string; state: string; claim: { status_label: string } | null };
type Statement = { holder: Holder; distributions: { id: number; code: string; name: string; closed_date: string | null; total: string; lines: SLine[] }[] };
type DistPage = {
  distribution: { id: number; code: string; name: string; status: string; start_date: string | null; end_date: string | null; closed_date: string | null; total: string; lines: number; holders: number; works: number };
  total: number; page: number; pages: number;
  results: { name_id: number; full_name: string; ipi: string; type: string; member: { id: number; name: string } | null; lines: number; total: string }[];
};

const STATE: Record<string, [string, string]> = { OPEN: ["DRAFT", "Not answered"], RECEIVED: ["VERIFIED", "Received"], CLAIMED: ["PENDING", "Claimed"] };

/** A rights holder's statement from WIPO Connect, per distribution, song by song. */
export function HolderStatement({ nameId, distribution, onClose }: { nameId: number; distribution?: number; onClose: () => void }) {
  const { data, error, loading, reload } = useApi<Statement>(`/staff/wipo/names/${nameId}/statement/${distribution ? `?distribution=${distribution}` : ""}`);
  return (
    <SlideOver title={data?.holder.full_name || "Statement"} eyebrow="WIPO Connect statement" onClose={onClose}>
      {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : (
        <div className="stack">
          <div className="kv-grid">
            <KV k="Type">{data.holder.type}</KV>
            <KV k="IPI">{data.holder.ipi || "—"}</KV>
            <KV k="Portal member">{data.holder.member ? data.holder.member.name : "Not linked"}</KV>
            <KV k="All past statements">{money(data.holder.total)}</KV>
          </div>
          {data.distributions.length === 0 && <p className="muted small">No closed distribution paid this rights holder.</p>}
          {data.distributions.map((g) => (
            <div key={g.id} className="stack" style={{ gap: 8 }}>
              <div className="row spread"><b>{g.name} <small className="muted">· {g.code} · closed {day(g.closed_date)}</small></b><b className="num">{money(g.total)}</b></div>
              {g.lines.map((l) => (
                <div key={l.id} className="rec-row">
                  <span><b>{l.work_title || "Untitled"}</b><small className="muted">{[l.iswc, l.roles].filter(Boolean).join(" · ")}</small></span>
                  <span className="row" style={{ gap: 6 }}><b className="num">{money(l.amount)}</b><Badge status={STATE[l.state]?.[0] ?? "DRAFT"} label={STATE[l.state]?.[1] ?? l.state} /></span>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </SlideOver>
  );
}

/** One distribution, as WIPO Connect closed it: totals, then each rights holder paid in it. */
export function DistributionView({ id, onClose }: { id: number; onClose: () => void }) {
  const [page, setPage] = useState(1); const [q, setQ] = useState(""); const [open, setOpen] = useState<number | null>(null);
  const { data, error, loading, reload } = useApi<DistPage>(`/staff/wipo/distributions/${id}/?page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const d = data?.distribution;
  return (
    <SlideOver title={d ? d.name : "Distribution"} eyebrow={d ? `${d.code} · ${d.status}` : "Distribution"} onClose={onClose}>
      {error && !data ? <LoadError message={error} retry={reload} /> : !d ? <p className="st-empty">One moment…</p> : (
        <div className="stack">
          <div className="kv-grid">
            <KV k="Period">{day(d.start_date)} – {day(d.end_date)}</KV>
            <KV k="Closed">{day(d.closed_date)}</KV>
            <KV k="Distributed">{money(d.total)}</KV>
            <KV k="Rights holders · songs">{d.holders.toLocaleString()} · {d.works.toLocaleString()}</KV>
          </div>
          <input className="input" type="search" placeholder="Search rights holder, IPI or song" aria-label="Search this distribution" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
          {loading ? <p className="st-empty">One moment…</p> : data!.results.length === 0 ? <p className="muted small">Nobody matches.</p> : (
            <>
              {data!.results.map((h) => (
                <button key={h.name_id} className="pf-item" onClick={() => setOpen(h.name_id)}>
                  <span className="pf-thumb coin" aria-hidden>{(h.full_name || "?").charAt(0)}</span>
                  <span><b>{h.full_name || "(no name)"}</b><small>{h.type}{h.ipi ? ` · IPI ${h.ipi}` : ""}{h.member ? ` · ${h.member.name}` : ""}</small><small className="role-line">{h.lines} song(s)</small></span>
                  <b className="num">{money(h.total)}</b>
                </button>
              ))}
              <Pager page={data!.page} pages={data!.pages} onPage={setPage} />
            </>
          )}
        </div>
      )}
      {open !== null && <HolderStatement nameId={open} distribution={id} onClose={() => setOpen(null)} />}
    </SlideOver>
  );
}

/** Everyone ZAMCOPS has in WIPO Connect, searchable; each opens their statement. */
export function WipoRegister() {
  const [page, setPage] = useState(1); const [q, setQ] = useState(""); const [open, setOpen] = useState<number | null>(null);
  const { data, error, loading, reload } = useApi<{ total: number; page: number; pages: number; results: Holder[] }>(`/staff/wipo/names/?match=ALL&page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  return (
    <div className="stack">
      <input className="input" type="search" placeholder="Search name or IPI" aria-label="Search WIPO Connect register" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? <div className="pf-empty"><h2 className="st-h">Nobody matches</h2></div> : (
        <>
          <p className="muted small">{data.total.toLocaleString()} rights holder name(s) in WIPO Connect</p>
          {data.results.map((n) => (
            <button key={n.id} className="pf-item" onClick={() => setOpen(n.id)}>
              <span className="pf-thumb coin" aria-hidden>{(n.full_name || "?").charAt(0)}</span>
              <span><b>{n.full_name || "(no name)"}</b><small>{n.type}{n.ipi ? ` · IPI ${n.ipi}` : ""}{n.member ? ` · ${n.member.name}` : ""}</small><small className="role-line">{n.lines} statement line(s) · {money(n.total)}</small></span>
              <Badge status={n.member ? "VERIFIED" : "DRAFT"} label={n.member ? "Linked" : n.match_label} />
            </button>
          ))}
          <Pager page={data.page} pages={data.pages} onPage={setPage} />
        </>
      )}
      {open !== null && <HolderStatement nameId={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
