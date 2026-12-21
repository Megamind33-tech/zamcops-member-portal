"use client";
import Link from "next/link";
import { useRef, useState } from "react";
import { Tabs } from "@/components/StaffUi";
import { Alert, Badge, LoadError } from "@/components/ui";
import { DeskPager } from "@/components/WipoMembers";
import { day } from "@/components/WipoBrowse";
import { post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";

type Party = { id: number; name: string; main_id: string; birth_date: string | null };
type Change = { where: string; field: string; old: string; new: string };
type Rec = {
  id: number; row: number; submitted_at: string | null; kind: string; name: string; stage_name: string; birth_date: string | null; nationality: string;
  email: string; mobile: string; postal_address: string; town: string; home_address: string; country: string; group_name: string;
  status: string; status_label: string; match_note: string; changes: Change[]; wipo_error: string; applied_at: string | null;
  party: Party | null; candidates: Party[];
  id_number?: string; mobile_money?: string; bank_name?: string; bank_account?: string; bank_branch?: string; kin_name?: string; kin_phone?: string; kin_relationship?: string;
};
type List = { total: number; page: number; pages: number; results: Rec[]; counts: Record<string, number>; problems: number; can_apply: boolean; finance: boolean };
type Imported = { rows: number; new: number; counts: Record<string, number> };

const BADGE: Record<string, string> = { SUCCESSOR: "VERIFIED", APPLIED: "VERIFIED", MATCHED: "PENDING", AMBIGUOUS: "PENDING", UNMATCHED: "REJECTED", SUPERSEDED: "DRAFT" };

export default function Kyc() {
  const file = useRef<HTMLInputElement>(null);
  const [status, setStatus] = useState("MATCHED"); const [q, setQ] = useState(""); const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(""); const [err, setErr] = useState(""); const [note, setNote] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const qs = status === "PROBLEMS" ? "problems=1" : `status=${status}`;
  const { data, error, loading, reload } = useApi<List>(`/staff/wipo/kyc/?${qs}&page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const c = data?.counts ?? {};

  async function send(e: React.FormEvent) {
    e.preventDefault(); const f = file.current?.files?.[0]; if (!f) return;
    setBusy("import"); setErr(""); setNote("");
    try {
      const fd = new FormData(); fd.append("file", f);
      const r = await upload<Imported>("/staff/wipo/kyc/", fd);
      setNote(`${r.rows} responses read, ${r.new} new. ${r.counts.MATCHED ?? 0} matched exactly and ready to apply; ${(r.counts.UNMATCHED ?? 0) + (r.counts.AMBIGUOUS ?? 0)} need someone to choose the owner.`);
      setStatus("MATCHED"); setPage(1); await reload();
    } catch (x) { setErr(x instanceof Error ? x.message : "Import failed."); } finally { setBusy(""); }
  }
  async function applyAll() {
    setBusy("apply"); setErr(""); setNote("");
    let applied = 0, failed = 0;
    try {
      for (;;) {
        const r = await post<{ applied: number; failed: number; left: number }>("/staff/wipo/kyc/apply/");
        applied += r.applied; failed += r.failed;
        setNote(`Applying… ${applied} done, ${r.left} to go.`);
        if (r.left === 0 || r.applied === 0) break;
      }
      setNote(`${applied} member(s) updated.${failed ? ` ${failed} could not be fully written into WIPO Connect — see "WIPO Connect problems".` : ""}`);
      await reload();
    } catch (x) { setErr(x instanceof Error ? x.message : "Could not apply."); } finally { setBusy(""); }
  }

  return (
    <div className="desk">
      <div className="desk-head"><div><h1>KYC updates</h1>
        <div className="sub">Members&apos; KYC form responses. Each is matched to a rights owner by name and date of birth; the newer email, phone and address then go into the portal and WIPO Connect.</div></div></div>

      {data?.can_apply && (
        <section className="sec" style={{ marginBottom: 18 }}>
          <form onSubmit={send} className="row" style={{ gap: 10, flexWrap: "wrap" }}>
            <label htmlFor="kyc-file" className="small muted">KYC responses (.xlsx)</label>
            <input id="kyc-file" ref={file} type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" />
            <button className="btn" disabled={!!busy}>{busy === "import" ? "Importing…" : "Import responses"}</button>
          </form>
        </section>
      )}
      {err && <Alert kind="red">{err}</Alert>}
      {note && <Alert kind="green">{note}</Alert>}

      <div className="row" style={{ gap: 10, margin: "8px 0 14px", flexWrap: "wrap" }}>
        <Tabs value={status} onChange={(v) => { setStatus(v); setPage(1); setOpen(null); }} items={[
          ["MATCHED", `Ready (${c.MATCHED ?? 0})`], ["UNMATCHED", `No match (${c.UNMATCHED ?? 0})`], ["AMBIGUOUS", `Several owners (${c.AMBIGUOUS ?? 0})`],
          ["APPLIED", `Applied (${c.APPLIED ?? 0})`], ["PROBLEMS", `WIPO Connect problems (${data?.problems ?? 0})`], ["SUCCESSOR", `Successors (${c.SUCCESSOR ?? 0})`], ["SUPERSEDED", `Older answers (${c.SUPERSEDED ?? 0})`]]} />
        <input className="input" style={{ maxWidth: 280 }} type="search" placeholder="Name, email, phone or WIPO ID" aria-label="Search KYC responses"
          value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      </div>

      {status === "MATCHED" && data?.can_apply && (c.MATCHED ?? 0) > 0 && (
        <div className="row" style={{ gap: 12, margin: "0 0 14px", alignItems: "center", flexWrap: "wrap" }}>
          <button className="btn" disabled={!!busy} onClick={applyAll}>{busy === "apply" ? "Applying…" : `Apply all ${c.MATCHED} exact matches`}</button>
          <span className="small muted">Updates every member below in the portal and WIPO Connect at once. Members who need checking stay in the other tabs.</span>
        </div>
      )}
      {loading && !data ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
        <div className="pf-empty"><h2 className="st-h">Nothing here</h2><p className="st-empty">{data.total === 0 && !q && status === "MATCHED" ? "Import the KYC responses file to begin." : "No responses match."}</p></div>
      ) : (
        <>
          <div className="desk-scroll">
            <table className="table">
              <thead><tr><th>Person</th><th>Date of birth</th><th>New email &amp; phone</th><th>Rights owner</th><th>Status</th><th></th></tr></thead>
              <tbody>{data.results.map((r) => (
                <KycRow key={r.id} r={r} finance={data.finance} canAct={data.can_apply} open={open === r.id} onToggle={() => setOpen(open === r.id ? null : r.id)}
                  onDone={async (m) => { setNote(m); await reload(); }} onError={setErr} />))}</tbody>
            </table>
          </div>
          {data.pages > 1 && <DeskPager page={data.page} pages={data.pages} total={data.total} size={30} onPage={setPage} />}
        </>
      )}
    </div>
  );
}

function KycRow({ r, finance, canAct, open, onToggle, onDone, onError }: {
  r: Rec; finance: boolean; canAct: boolean; open: boolean; onToggle: () => void; onDone: (m: string) => Promise<void>; onError: (m: string) => void;
}) {
  const [wid, setWid] = useState(""); const [busy, setBusy] = useState(false);
  async function act(party?: string, as?: "successor") {
    setBusy(true); onError("");
    try {
      const x = await post<Rec>(`/staff/wipo/kyc/${r.id}/`, party ? { party, as } : {});
      await onDone(as ? `${r.name} is recorded as successor of ${x.party?.name}. Nothing of the owner's was changed.` : `${r.name}: ${x.changes.length} change(s) made${x.wipo_error ? "; WIPO Connect: " + x.wipo_error : ""}.`);
    }
    catch (e) { onError(e instanceof Error ? e.message : "Could not apply."); } finally { setBusy(false); }
  }
  const choosing = canAct && (r.status === "UNMATCHED" || r.status === "AMBIGUOUS");
  return (
    <>
      <tr>
        <td data-label="Person"><b>{r.name}</b>{r.stage_name && <div className="small muted">“{r.stage_name}”</div>}<div className="small muted">{r.kind} · answered {day(r.submitted_at)}</div></td>
        <td data-label="Date of birth">{day(r.birth_date)}</td>
        <td data-label="New email & phone">{r.email || <span className="muted">no email</span>}<div className="small muted">{r.mobile}</div></td>
        <td data-label="Rights owner">{r.party ? <><Link className="rowlink" href={`/staff/rights-owners/${r.party.id}`}>{r.party.name}</Link><div className="small muted mono">{r.party.main_id}</div></> : <span className="muted">—</span>}</td>
        <td data-label="Status"><Badge status={BADGE[r.status] ?? "DRAFT"} label={r.status_label} /><div className="small muted">{r.match_note}</div>
          {r.wipo_error && <div className="small" style={{ color: "var(--red, #e5484d)" }}>WIPO Connect: {r.wipo_error}</div>}</td>
        <td><button className="btn small ghost" onClick={onToggle} aria-expanded={open}>{open ? "Hide" : "Details"}</button></td>
      </tr>
      {open && (
        <tr><td colSpan={6}>
          <div className="row" style={{ gap: 28, flexWrap: "wrap", alignItems: "flex-start" }}>
            <dl className="small" style={{ margin: 0 }}>
              <dt className="muted">Home address</dt><dd>{[r.home_address, r.town, r.country].filter(Boolean).join(", ") || "—"}</dd>
              <dt className="muted">Postal address</dt><dd>{r.postal_address || "—"}</dd>
              <dt className="muted">Nationality</dt><dd>{r.nationality || "—"}</dd>
              {r.group_name && <><dt className="muted">Group</dt><dd>{r.group_name}</dd></>}
              <dt className="muted">Form row</dt><dd>{r.row}</dd>
            </dl>
            {finance && (
              <dl className="small" style={{ margin: 0 }}>
                <dt className="muted">ID (NRC / passport)</dt><dd>{r.id_number || "—"}</dd>
                <dt className="muted">Mobile money</dt><dd>{r.mobile_money || "—"}</dd>
                <dt className="muted">Bank</dt><dd>{[r.bank_name, r.bank_account, r.bank_branch].filter(Boolean).join(" · ") || "—"}</dd>
                <dt className="muted">Next of kin</dt><dd>{[r.kin_name, r.kin_relationship, r.kin_phone].filter(Boolean).join(" · ") || "—"}</dd>
              </dl>
            )}
            {r.changes.length > 0 && (
              <div className="small"><b>What changed</b>
                <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{r.changes.map((x, i) => <li key={i}>{x.where === "wipo" ? "WIPO Connect" : "Portal"} {x.field}: <span className="muted">{x.old || "(empty)"}</span> → {x.new}</li>)}</ul>
              </div>
            )}
          </div>
          {choosing && (
            <div style={{ marginTop: 12 }}>
              {r.kind.toLowerCase().includes("successor") && <div className="small" style={{ marginBottom: 6 }}>This person answered as a <b>successor</b>. Enter the deceased artist&apos;s WIPO ID and press <b>Successor of this owner</b>: the artist&apos;s own details are kept.</div>}
              {r.candidates.length > 0 && <div className="small muted" style={{ marginBottom: 6 }}>Possible owners — check the date of birth before choosing:</div>}
              <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                {r.candidates.map((p) => (
                  <button key={p.id} className="btn small ghost" disabled={busy} onClick={() => act(String(p.id))}>{p.name} · <span className="mono">{p.main_id}</span> · born {day(p.birth_date)}</button>))}
              </div>
              <div className="row" style={{ gap: 8, marginTop: 8 }}>
                <input className="input" style={{ maxWidth: 220 }} placeholder="WIPO ID, e.g. 133-11920-R" aria-label="WIPO ID of the rights owner" value={wid} onChange={(e) => setWid(e.target.value)} />
                <button className="btn small" disabled={busy || !wid.trim()} onClick={() => act(wid.trim())}>{busy ? "Applying…" : "This is the owner — apply"}</button>
                <button className="btn small ghost" disabled={busy || !wid.trim()} onClick={() => act(wid.trim(), "successor")}>Successor of this owner</button>
              </div>
            </div>
          )}
          {canAct && (r.status === "MATCHED" || (r.status === "APPLIED" && r.wipo_error)) && (
            <button className="btn small" style={{ marginTop: 12 }} disabled={busy} onClick={() => act()}>{busy ? "Applying…" : r.status === "APPLIED" ? "Try WIPO Connect again" : "Apply now"}</button>
          )}
        </td></tr>
      )}
    </>
  );
}
