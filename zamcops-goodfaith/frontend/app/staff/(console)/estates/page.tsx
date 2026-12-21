"use client";
import { useEffect, useState } from "react";
import { KV, Pager, SlideOver } from "@/components/StaffUi";
import { Alert, Badge, LoadError } from "@/components/ui";
import { api, openFile, post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useStaff, type Page } from "@/lib/staff";

type Row = { id: number; member: { id: number; name: string; number: string | null; category: string }; date_of_death: string; executor_name: string; rights_passed_at: string | null; heirs_total: string; heir_count: number };
type Heir = { id: number; name: string; relationship: string; share: string; phone: string; email: string; proof: string | null; suggested: string; paid: string };
type Detail = Row & {
  notes: string; executor_phone: string; certificate: string; letters: string | null; heirs: Heir[]; claims_held: number;
  balance: { earned: string; collected: string; requested: string; available: string };
  payouts: { id: number; heir: string; amount: string; method: string; reference: string; at: string }[];
};
type Hit = { id: number; name: string; number: string | null; status_label: string };

const day = (d: string) => new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const METHODS: [string, string][] = [["MTN_MOMO", "MTN Mobile Money"], ["AIRTEL_MONEY", "Airtel Money"], ["ZAMTEL_MONEY", "Zamtel Money"], ["BANK", "Bank transfer"]];

function Record({ onDone }: { onDone: (id: number) => void }) {
  const [q, setQ] = useState(""); const [hits, setHits] = useState<Hit[]>([]); const [who, setWho] = useState<Hit | null>(null);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (who || q.trim().length < 3) return;
    const t = setTimeout(() => { api<Hit[]>(`/staff/estates/?find=${encodeURIComponent(q.trim())}`).then(setHits).catch(() => setHits([])); }, 250);
    return () => clearTimeout(t);
  }, [q, who]);
  const save = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault(); if (!who) return;
    if (!window.confirm(`Record the death of ${who.name}? Their sign-in is closed and waiting payouts are stopped.`)) return;
    setBusy(true); setErr("");
    const fd = new FormData(e.currentTarget); fd.set("member_id", String(who.id));
    try { const r = await upload<Detail>("/staff/estates/", fd); onDone(r.id); } catch (x) { setErr(x instanceof Error ? x.message : "Could not save."); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={save} className="stack">
      {err && <Alert kind="red">{err}</Alert>}
      <div className="field">
        <span>Member</span>
        {who ? <div className="rec-row"><span><b>{who.name}</b><small className="muted">{who.number ?? "No number"} · {who.status_label}</small></span><button type="button" className="btn small ghost" onClick={() => { setWho(null); setQ(""); }}>Change</button></div> : (
          <>
            <input className="input" placeholder="Name or member number" aria-label="Find member" value={q} onChange={(e) => setQ(e.target.value)} />
            {q.trim().length >= 3 && hits.map((h) => <button type="button" key={h.id} className="pf-item" onClick={() => setWho(h)}><span><b>{h.name}</b><small>{h.number ?? "No number"} · {h.status_label}</small></span></button>)}
          </>
        )}
      </div>
      <label className="field"><span>Date of death</span><input type="date" name="date_of_death" className="input" required /></label>
      <label className="field"><span>Death certificate</span><input type="file" name="certificate" className="input" required accept="application/pdf,image/jpeg,image/png" /></label>
      <label className="field"><span>Letters of administration (if issued)</span><input type="file" name="letters" className="input" accept="application/pdf,image/jpeg,image/png" /></label>
      <label className="field"><span>Executor</span><input name="executor_name" className="input" placeholder="Name" /></label>
      <label className="field"><span>Executor phone</span><input name="executor_phone" className="input" inputMode="tel" /></label>
      <label className="field"><span>Notes</span><textarea name="notes" className="input" /></label>
      <button className="btn" disabled={busy || !who}>{busy ? "Saving…" : "Record death"}</button>
    </form>
  );
}

function AddHeir({ id, left, onDone }: { id: number; left: number; onDone: (d: Detail) => void }) {
  const [err, setErr] = useState("");
  const save = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault(); setErr("");
    const form = e.currentTarget;
    try { onDone(await upload<Detail>(`/staff/estates/${id}/add_heir/`, new FormData(form))); form.reset(); } catch (x) { setErr(x instanceof Error ? x.message : "Could not add."); }
  };
  return (
    <form onSubmit={save} className="stack card" style={{ padding: 14 }}>
      <h3 style={{ margin: 0 }}>Add heir <small className="muted">· {left}% left</small></h3>
      {err && <Alert kind="red">{err}</Alert>}
      <label className="field"><span>Full name</span><input name="name" className="input" required /></label>
      <div className="row" style={{ gap: 10 }}>
        <label className="field" style={{ flex: 2 }}><span>Relationship</span><input name="relationship" className="input" required placeholder="Wife, son…" /></label>
        <label className="field" style={{ flex: 1 }}><span>Share %</span><input name="share" className="input" required inputMode="decimal" defaultValue={left || ""} /></label>
      </div>
      <label className="field"><span>Phone</span><input name="phone" className="input" inputMode="tel" /></label>
      <label className="field"><span>NRC number</span><input name="national_id_number" className="input" /></label>
      <label className="field"><span>Proof (will, court order or affidavit)</span><input type="file" name="proof" className="input" accept="application/pdf,image/jpeg,image/png" /></label>
      <button className="btn">Add heir</button>
    </form>
  );
}

function Pay({ id, heir, onDone }: { id: number; heir: Heir; onDone: (d: Detail) => void }) {
  const [f, setF] = useState({ amount: heir.suggested, method: "MTN_MOMO", account_name: heir.name, account_number: heir.phone, bank_name: "", reference: "" });
  const [err, setErr] = useState("");
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="stack card" style={{ padding: 14 }}>
      <h3 style={{ margin: 0 }}>Record payment to {heir.name}</h3>
      {err && <Alert kind="red">{err}</Alert>}
      <div className="row" style={{ gap: 10 }}>
        <label className="field" style={{ flex: 1 }}><span>Amount (K)</span><input className="input num" inputMode="decimal" value={f.amount} onChange={set("amount")} /></label>
        <label className="field" style={{ flex: 1 }}><span>Sent by</span><select className="input" value={f.method} onChange={set("method")}>{METHODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      </div>
      <label className="field"><span>Account name</span><input className="input" value={f.account_name} onChange={set("account_name")} /></label>
      <label className="field"><span>{f.method === "BANK" ? "Account number" : "Mobile number"}</span><input className="input num" value={f.account_number} onChange={set("account_number")} /></label>
      {f.method === "BANK" && <label className="field"><span>Bank</span><input className="input" value={f.bank_name} onChange={set("bank_name")} /></label>}
      <label className="field"><span>Payment reference</span><input className="input num" value={f.reference} onChange={set("reference")} /></label>
      <button className="btn" disabled={!f.reference.trim()} onClick={() => post<Detail>(`/staff/estates/${id}/pay_heir/`, { heir_id: heir.id, ...f }).then(onDone).catch((x) => setErr(x.message))}>Record payment</button>
    </div>
  );
}

function Panel({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const { me } = useStaff();
  const finance = !!me?.areas.royalties;
  const manage = !!me?.areas.applications;
  const { data: d, error, loading, reload, setData } = useApi<Detail>(`/staff/estates/${id}/`);
  const [msg, setMsg] = useState<{ kind: "red" | "green"; text: string } | null>(null);
  const [paying, setPaying] = useState<Heir | null>(null);
  const set = (x: Detail, text = "Saved.") => { setData(x); setMsg({ kind: "green", text }); setPaying(null); onChanged(); };
  const fail = (x: unknown) => setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not save." });
  const view = (path: string) => openFile(path).catch(fail);
  const left = d ? Math.max(0, 100 - Number(d.heirs_total)) : 0;
  return (
    <SlideOver title={d ? d.member.name : "Estate"} eyebrow="Estate" onClose={onClose}>
      {loading ? <p className="st-empty">One moment…</p> : error || !d ? <LoadError message={error} retry={reload} /> : (
        <div className="stack">
          {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
          <div className="kv-grid">
            <KV k="Member">{d.member.number ?? "—"} · {d.member.category}</KV>
            <KV k="Died">{day(d.date_of_death)}</KV>
            <KV k="Executor">{d.executor_name}{d.executor_phone ? ` · ${d.executor_phone}` : ""}</KV>
            <KV k="Royalties to pay">K{d.balance.available}</KV>
          </div>
          <div className="row">
            <button className="btn small ghost" onClick={() => view(d.certificate)}>📎 Death certificate</button>
            {d.letters && <button className="btn small ghost" onClick={() => view(d.letters!)}>📎 Letters of administration</button>}
          </div>
          {d.notes && <p className="small muted">{d.notes}</p>}

          <h3>Heirs <small className="muted">· {d.heirs_total}% of 100%</small></h3>
          {d.heirs.length === 0 && <p className="muted small">No heirs yet.</p>}
          {d.heirs.map((h) => (
            <div key={h.id} className="rec-row">
              <span><b>{h.name}</b><small className="muted">{h.relationship}{h.phone ? ` · ${h.phone}` : ""} · paid K{h.paid}</small></span>
              <span className="row" style={{ gap: 6 }}>
                <b className="num">{h.share}%</b>
                {h.proof && <button className="btn small ghost" aria-label={`Proof for ${h.name}`} onClick={() => view(h.proof!)}>📎</button>}
                {finance && Number(d.balance.available) > 0 && <button className="btn small" onClick={() => setPaying(h)}>Pay</button>}
                {manage && !d.rights_passed_at && <button className="btn small ghost danger" aria-label={`Remove ${h.name}`} onClick={() => window.confirm(`Remove ${h.name}?`) && post<Detail>(`/staff/estates/${id}/remove_heir/`, { heir_id: h.id }).then((x) => set(x)).catch(fail)}>✕</button>}
              </span>
            </div>
          ))}
          {paying && <Pay id={id} heir={paying} onDone={(x) => set(x, `Payment to ${paying.name} recorded.`)} />}

          {manage && !d.rights_passed_at && left > 0 && <AddHeir id={id} left={left} onDone={(x) => set(x, "Heir added.")} />}
          {manage && (d.rights_passed_at ? <Alert kind="green">Rights passed to the heirs on {day(d.rights_passed_at)}.</Alert> : (
            <div className="card" style={{ padding: 14 }}>
              <b>Pass the rights</b>
              <p className="small muted">{d.claims_held} ownership claim(s) are split among the heirs by share. The old claims stay as history.</p>
              <button className="btn" disabled={left !== 0} onClick={() => window.confirm("Pass all of this member's rights to the heirs now?") && post<Detail>(`/staff/estates/${id}/pass_rights/`).then((x) => set(x, "Rights passed to the heirs.")).catch(fail)}>Pass rights to heirs</button>
            </div>
          ))}

          {d.payouts.length > 0 && (
            <>
              <h3>Payments</h3>
              <ul className="hist">{d.payouts.map((p) => <li key={p.id}><b>K{p.amount} to {p.heir}</b><small className="muted">{p.method} · {p.reference} · {new Date(p.at).toLocaleDateString()}</small></li>)}</ul>
            </>
          )}
        </div>
      )}
    </SlideOver>
  );
}

export default function Estates() {
  const { me } = useStaff();
  const [page, setPage] = useState(1); const [open, setOpen] = useState<number | null>(null); const [adding, setAdding] = useState(false);
  const { data, error, loading, reload } = useApi<Page<Row>>(`/staff/estates/?page=${page}`);
  return (
    <div className="phones">
      <section className="phone">
        <div className="st-card">
          <div className="row"><h1>Estates</h1></div>
          <div className="fig num">{data ? data.total : "—"}</div>
          <div className="s">deceased members whose rights pass to heirs</div>
          {me?.areas.applications && <button className="st-card-btn" onClick={() => setAdding(true)}>＋ Record a death</button>}
        </div>
        <p className="muted small">Death certificate first. Then heirs, then pass the rights.</p>
        <p className="small"><a href="/staff/estate-claims">Successor claims from KYC and the portal →</a></p>
      </section>
      <section className="phone">
        {loading ? <p className="st-empty">One moment…</p> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <div className="pf-empty"><h2 className="st-h">No estates</h2></div>
        ) : (
          <>
            {data.results.map((e) => (
              <button key={e.id} className="pf-item" onClick={() => setOpen(e.id)}>
                <span className="pf-thumb coin" aria-hidden>{e.member.name.charAt(0)}</span>
                <span><b>{e.member.name}</b><small>{e.member.number ?? "—"} · died {day(e.date_of_death)}</small><small className="role-line">{e.heir_count} heir(s) · {e.heirs_total}%</small></span>
                {e.rights_passed_at ? <Badge status="VERIFIED" label="Rights passed" /> : <Badge status="PENDING" label="In progress" />}
              </button>
            ))}
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
      {adding && <SlideOver title="Record a death" eyebrow="Estates" onClose={() => setAdding(false)}><Record onDone={(id) => { setAdding(false); reload(); setOpen(id); }} /></SlideOver>}
      {open !== null && <Panel id={open} onClose={() => setOpen(null)} onChanged={reload} />}
    </div>
  );
}
