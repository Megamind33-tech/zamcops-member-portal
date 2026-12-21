"use client";
import { useState } from "react";
import { Section } from "@/components/Record";
import { Alert } from "@/components/ui";
import { day } from "@/components/WipoBrowse";
import { post } from "@/lib/api";

export type Group = { id: number; name: string; joined_on: string | null; status: string; status_label: string; source: string; note: string };

const STATUS: [string, string][] = [["ACTIVE", "Active"], ["DISBANDED", "Disbanded"], ["LEFT", "Has left"], ["UNKNOWN", "Not confirmed"]];
const TONE: Record<string, string> = { ACTIVE: "ok", DISBANDED: "", LEFT: "", UNKNOWN: "warn" };

/** Chips for a record's header: each group and whether it is still going. */
export function GroupChips({ groups }: { groups: Group[] }) {
  if (!groups.length) return null;
  return <>{groups.map((g) => (
    <span key={g.id} className="chip" title={`${g.status_label}${g.joined_on ? ` · joined ${day(g.joined_on)}` : ""}`}>
      <span className={`dot ${TONE[g.status] ?? ""}`}>{g.name}</span>{g.status !== "ACTIVE" && <span className="muted small"> · {g.status_label.toLowerCase()}</span>}
    </span>))}</>;
}

/** The groups list with add / change / remove. `base` is the API path the groups are saved under. */
export function GroupsSection({ groups, base, canEdit, mine, onChanged }: { groups: Group[]; base: string; canEdit: boolean; mine?: boolean; onChanged: (g: Group[]) => void }) {
  const [edit, setEdit] = useState<number | "new" | null>(null);
  const [f, setF] = useState({ name: "", joined_on: "", status: "ACTIVE", note: "" });
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  function open(g?: Group) {
    setErr(""); setEdit(g ? g.id : "new");
    setF(g ? { name: g.name, joined_on: g.joined_on ?? "", status: g.status, note: g.note } : { name: "", joined_on: "", status: "ACTIVE", note: "" });
  }
  async function send(body: object, id?: number) {
    setBusy(true); setErr("");
    try { const r = await post<{ groups: Group[] }>(id ? `${base}${id}/` : base, body); onChanged(r.groups); setEdit(null); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not save."); } finally { setBusy(false); }
  }
  const form = (id?: number) => (
    <form className="grp-form" onSubmit={(e) => { e.preventDefault(); send(f, id); }}>
      <label className="field"><span>Group name</span><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required maxLength={200} /></label>
      <label className="field"><span>Joined on</span><input className="input" type="date" value={f.joined_on} onChange={(e) => setF({ ...f, joined_on: e.target.value })} /></label>
      <label className="field"><span>The group today</span>
        <select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>{STATUS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      <label className="field"><span>Note (optional)</span><input className="input" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} maxLength={200} placeholder="e.g. lead vocals; disbanded in 2015" /></label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn small" disabled={busy}>{busy ? "Saving…" : "Save group"}</button>
        <button type="button" className="btn small ghost" onClick={() => setEdit(null)}>Cancel</button>
        {id && <button type="button" className="btn small ghost" disabled={busy} onClick={() => { if (confirm(`Remove ${f.name} from this record?`)) send({ delete: true }, id); }}>Remove</button>}
      </div>
    </form>
  );
  return (
    <Section title="Groups" hint={mine ? "Bands, choirs or duos you are part of. ZAMCOPS shows them on your record; it does not administer performers' rights." : "Groups this person belongs to, from the KYC form, staff or the member. For recognition only."}>
      {err && <Alert kind="red">{err}</Alert>}
      {groups.length === 0 && edit !== "new" && <p className="muted small" style={{ padding: "8px 0" }}>No group recorded.</p>}
      <dl className="kv-list">
        {groups.map((g) => edit === g.id ? <div key={g.id} style={{ display: "block" }}>{form(g.id)}</div> : (
          <div key={g.id}>
            <dt><b>{g.name}</b>{g.source === "KYC" && <span className="muted small"> · from KYC</span>}</dt>
            <dd>
              <span className={`dot ${TONE[g.status] ?? ""}`}>{g.status_label}</span>
              <span className="muted small">{g.joined_on ? ` · joined ${day(g.joined_on)}` : " · joining date not given"}{g.note ? ` · ${g.note}` : ""}</span>
              {canEdit && <button className="btn small ghost" style={{ marginLeft: 8 }} onClick={() => open(g)}>{g.status === "UNKNOWN" || !g.joined_on ? "Complete" : "Edit"}</button>}
            </dd>
          </div>))}
      </dl>
      {canEdit && (edit === "new" ? form() : <button className="btn small ghost" style={{ marginTop: 8 }} onClick={() => open()}>Add a group</button>)}
    </Section>
  );
}
