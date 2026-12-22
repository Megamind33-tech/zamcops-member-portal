"use client";
import Link from "next/link";
import { useState } from "react";
import { RecordHeader, Section, initialsOf } from "@/components/Record";
import { GroupChips, GroupsSection, type Group } from "@/components/Groups";
import { Alert, Loading, LoadError } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";

type Name = { full_name: string; name_type: string; main_id: string; ipi: string };
type Work = { id: number; main_id: string; title: string; other_titles: string[]; iswc: string; status: string; registration_date: string | null; roles: string[]; shares: Record<string, string>; problems: string[]; reports: { id: number; text: string; status: string; close_note: string }[] };
type Corr = { id: number; field_label: string; current_value: string; proposed_value: string; status: string; status_label: string; raised_at: string; close_note: string; written?: boolean };
type Rec = {
  main_id: string; type: string; status: string; society: string; member_since: string | null; birth_date: string | null; death_date: string | null; birth_place: string; ipi_base: string;
  names: Name[]; identifiers: { type: string; value: string }[]; contacts: { type: string; value: string }[]; addresses: { type: string; text: string }[];
  affiliations: { society: string; start: string; end: string; share: string; territory: string }[]; synced_at: string;
};
type Data = { status: "none" | "pending" } | {
  status: "linked"; groups: Group[]; record: Rec; earned: string; works: { total: number; page: number; pages: number; results: Work[]; counts: { all: number; problems: number; no_iswc: number } }; corrections: Corr[]; fields: { code: string; label: string }[];
};

const day = (d: string | null) => (d ? new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—");
const money = (v: string) => `K${Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const ROLE: Record<string, string> = { C: "Composer", A: "Author", CA: "Composer & author", E: "Publisher", AR: "Arranger", AD: "Adapter", SE: "Sub-publisher" };

function Connect({ pending, onDone }: { pending: boolean; onDone: () => void }) {
  const [code, setCode] = useState(""); const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState(pending ? "pending" : "");
  const [to, setTo] = useState(""); const [otp, setOtp] = useState("");
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const r = await post<{ status: string; to?: string }>("/me/wipo/connect/", to ? { otp } : { code });
      if (r.status === "linked") onDone(); else if (r.status === "code_sent") setTo(r.to ?? ""); else setMsg("pending");
    } catch (x) { setErr(x instanceof Error ? x.message : "Could not connect."); } finally { setBusy(false); }
  };
  return (
    <div className="desk">
      <section className="rec-hero">
        <div className="rec-hero-id">
          <span className="rec-av" aria-hidden="true">ID</span>
          <div className="rec-hero-txt">
            <div className="rec-eyebrow">WIPO Connect</div>
            <h1>Connect your ZAMCOPS record</h1>
            <p className="muted max-w-160">ZAMCOPS keeps your rights in WIPO Connect. Connect it to this account to see your names, numbers, every work you hold and what each past distribution paid you.</p>
          </div>
        </div>
      </section>
      {msg === "pending" ? (
        <Section title="Waiting for ZAMCOPS">
          <p>We found a record for that code, but ZAMCOPS holds no email for it, so we cannot send you a code. A ZAMCOPS officer will check and confirm it is you. You will get a notification when it is done.</p>
        </Section>
      ) : (
        <div className="rec-cols">
          <Section title="Enter one of your codes" hint="Any one of them is enough">
            {to ? (
              <form onSubmit={send} className="stack pad-y">
                {err && <Alert kind="red">{err}</Alert>}
                <p>We sent a 6-digit code to <b>{to}</b>, the email ZAMCOPS holds on your record. It works for 15 minutes.</p>
                <label className="field"><span>Code from the email</span>
                  <input className="input mono" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))} required /></label>
                <button className="btn" disabled={busy || otp.length !== 6}>{busy ? "Checking…" : "Link my record"}</button>
                <button type="button" className="btn ghost" onClick={() => { setTo(""); setOtp(""); setErr(""); }}>Didn&apos;t get it? Start again</button>
              </form>
            ) : (
            <form onSubmit={send} className="stack pad-y">
              {err && <Alert kind="red">{err}</Alert>}
              <label className="field"><span>Your code</span>
                <input className="input mono" value={code} onChange={(e) => setCode(e.target.value)} placeholder="e.g. 01382281056 or 133-10793-N" autoComplete="off" required /></label>
              <button className="btn" disabled={busy || code.trim().length < 4}>{busy ? "Checking…" : "Send me a code"}</button>
              <p className="small muted">Registered as a new member by mistake? This links your existing ZAMCOPS record to this account. To protect it, we email a code to the address ZAMCOPS holds for you.</p>
            </form>
            )}
          </Section>
          <Section title="Where to find your code">
            <dl className="kv-list">
              <div><dt>IPI name number</dt><dd>11 digits, on your ZAMCOPS letter or IPI card, e.g. <span className="mono">01382281056</span></dd></div>
              <div><dt>Name number</dt><dd>ZAMCOPS number ending in N, e.g. <span className="mono">133-10793-N</span></dd></div>
              <div><dt>Rights owner ID</dt><dd>ZAMCOPS number ending in R, e.g. <span className="mono">133-10302-R</span></dd></div>
              <div><dt>IPI base / WIPOCOS</dt><dd>e.g. <span className="mono">I-007865371-9</span> or <span className="mono">A09276</span></dd></div>
            </dl>
          </Section>
        </div>
      )}
    </div>
  );
}

function Correct({ fields, onDone }: { fields: { code: string; label: string }[]; onDone: () => void }) {
  const [field, setField] = useState(fields[0]?.code ?? ""); const [value, setValue] = useState(""); const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState(""); const [ok, setOk] = useState(false);
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(""); setOk(false);
    try { await post("/me/wipo/corrections/", { field, proposed_value: value, reason }); setValue(""); setReason(""); setOk(true); onDone(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not send."); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={send} className="stack pad-y">
      {err && <Alert kind="red">{err}</Alert>}
      {ok && <p className="toast-ok" role="status">Sent. ZAMCOPS will check it and update WIPO Connect.</p>}
      <label className="field"><span>What is wrong</span><select className="input" value={field} onChange={(e) => setField(e.target.value)}>{fields.map((f) => <option key={f.code} value={f.code}>{f.label}</option>)}</select></label>
      <label className="field"><span>What it should be</span><input className="input" value={value} onChange={(e) => setValue(e.target.value)} required /></label>
      <label className="field"><span>Anything ZAMCOPS should know {field === "other" ? "(required)" : "(optional)"}</span><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. my NRC shows 12 March 1984" /></label>
      <button className="btn" disabled={busy || !value.trim()}>{busy ? "Sending…" : "Send to ZAMCOPS"}</button>
    </form>
  );
}

/** What is wrong with one work, what the member said about it, and a way to say it. */
function WorkCheck({ w, canReport, onDone }: { w: Work; canReport: boolean; onDone: () => void }) {
  const [open, setOpen] = useState(false); const [text, setText] = useState(""); const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const waiting = w.reports.some((r) => r.status === "OPEN");
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { await post("/me/wipo/corrections/", { work: w.id, proposed_value: text }); setOpen(false); setText(""); onDone(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not send."); } finally { setBusy(false); }
  };
  return (
    <div className="stack tight">
      {w.problems.map((p) => <span key={p} className="dot bad">{p}</span>)}
      {w.reports.map((r) => <span key={r.id} className={`dot ${r.status === "OPEN" ? "warn" : r.status === "DONE" ? "ok" : "bad"}`}>{r.status === "OPEN" ? `You reported: ${r.text}. ZAMCOPS is checking it.` : r.status === "DONE" ? `Corrected: ${r.text}` : `Not changed: ${r.close_note || r.text}`}</span>)}
      {open ? (
        <form onSubmit={send} className="stack tight">
          {err && <Alert kind="red">{err}</Alert>}
          <label className="field"><span>What is wrong with this work?</span><textarea className="input" rows={3} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. my share is 60%, and the co-writer is missing" required /></label>
          <div className="row tight"><button className="btn small" disabled={busy || text.trim().length < 5}>{busy ? "Sending…" : "Send to ZAMCOPS"}</button><button type="button" className="btn small ghost" disabled={busy} onClick={() => setOpen(false)}>Cancel</button></div>
        </form>
      ) : canReport && !waiting && <div><button type="button" className="btn small ghost" aria-label={`Report a problem with ${w.title || w.main_id}`} onClick={() => setOpen(true)}>Report a problem</button></div>}
    </div>
  );
}

function Body() {
  const { member } = useSession(); const [show, setShow] = useState("");
  const [q, setQ] = useState(""); const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<Data>(`/me/wipo/?page=${page}${show ? `&show=${show}` : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  if (loading && !data) return <Loading />;
  if (error || !data) return <LoadError message={error || "Could not load your record."} retry={reload} />;
  if (data.status !== "linked") return <Connect pending={data.status === "pending"} onDone={reload} />;
  const n = data.works.counts; const canReport = member?.status === "ACTIVE" && !!member.fee_paid_at;
  const r = data.record; const main = r.names[0];
  return (
    <div className="desk">
      <RecordHeader
        initials={initialsOf(main?.full_name || "")} tone={r.type === "Legal entity" ? "blue" : "copper"}
        eyebrow={<>WIPO Connect · <span className="mono">{r.main_id}</span></>}
        title={main?.full_name || "My record"}
        chips={<><span className="dot ok">Connected</span><span className="dot">{r.type}</span>{r.status && <span className="dot">{r.status.charAt(0) + r.status.slice(1).toLowerCase()}</span>}<GroupChips groups={data.groups} /></>}
        facts={[
          { label: "IPI name number", value: main?.ipi, mono: true },
          { label: "Name number", value: main?.main_id, mono: true },
          { label: "Member since", value: r.member_since ? day(r.member_since) : "" },
          { label: "Works", value: n.all.toLocaleString() },
          { label: "Past distributions", value: money(data.earned) },
        ]}
        actions={<Link className="btn small ghost" href="/statements">Past statements</Link>}
      />
      <div className="rec-cols">
        <div>
          <Section title="My works" hint="Every work WIPO Connect holds with you on it" flush>
            <div className="desk-tools ruled">
              <input className="input grow" type="search" placeholder="Search title, ISWC or work number" aria-label="Search my works" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
              <div className="filters grow min-w-0" role="group" aria-label="Filter my works">
                {([["", "All", n.all], ["problems", "With a problem", n.problems], ["no_iswc", "No ISWC yet", n.no_iswc]] as const).map(([v, l, c]) => <button key={v} type="button" aria-pressed={show === v} onClick={() => { setShow(v); setPage(1); }}>{l} ({c.toLocaleString()})</button>)}
              </div>
              {show === "no_iswc" && <p className="small muted grow">An ISWC is a song’s worldwide number. It helps other countries pay you. ZAMCOPS gets it for you once a work’s details are complete.</p>}
              {!canReport && n.problems > 0 && <p className="small muted grow">Once your account is active you can report a problem to ZAMCOPS from here.</p>}
            </div>
            <div className="desk-scroll"><table className="table">
              <thead><tr><th>Title</th><th>My part</th></tr></thead>
              <tbody>
                {data.works.results.length === 0 && <tr><td colSpan={2} className="muted">No work matches.</td></tr>}
                {data.works.results.map((w) => (
                  <tr key={w.id}>
                    <td data-label="Title"><b>{w.title || "(untitled)"}</b><span className="sub mono block">{w.main_id}{w.iswc ? ` · ${w.iswc}` : " · no ISWC yet"}</span><WorkCheck w={w} canReport={canReport} onDone={reload} /></td>
                    <td data-label="My part" className="nowrap">{w.roles.map((x) => <span key={x} className="chip" title={ROLE[x] ?? x}>{ROLE[x] ?? x}</span>)}{Object.entries(w.shares).map(([k, v]) => <span key={k} className="idpair"><span className="k">{k}</span><span className="v">{v}%</span></span>)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            {data.works.pages > 1 && (
              <div className="row spread pad">
                <span className="small muted">Page {data.works.page} of {data.works.pages}</span>
                <span className="row tight"><button className="btn small ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><button className="btn small ghost" disabled={page >= data.works.pages} onClick={() => setPage(page + 1)}>Next</button></span>
              </div>
            )}
          </Section>
          <Section title="My names" flush>
            <div className="desk-scroll"><table className="table"><thead><tr><th>Name</th><th>Type</th><th>Name number</th><th>IPI name number</th></tr></thead>
              <tbody>{r.names.map((n) => <tr key={n.main_id}><td data-label="Name"><b>{n.full_name}</b></td><td data-label="Type"><span className="chip">{n.name_type || "—"}</span></td><td data-label="Name number" className="mono">{n.main_id}</td><td data-label="IPI name number" className="mono">{n.ipi || "—"}</td></tr>)}</tbody></table></div>
          </Section>
        </div>
        <div>
          <GroupsSection groups={data.groups} base="/me/wipo/groups/" canEdit mine onChanged={() => reload()} />
          <Section title="My details" hint="As ZAMCOPS holds them in WIPO Connect">
            <dl className="kv-list">
              <div><dt>Date of birth</dt><dd>{day(r.birth_date)}</dd></div>
              <div><dt>Place of birth</dt><dd>{r.birth_place || "—"}</dd></div>
              {r.contacts.map((c, i) => <div key={i}><dt>{c.type}</dt><dd>{c.value}</dd></div>)}
              {r.addresses.map((a, i) => <div key={`a${i}`}><dt>Address</dt><dd>{a.text}</dd></div>)}
              <div><dt>IPI base</dt><dd className="mono">{r.ipi_base || "—"}</dd></div>
              {r.identifiers.filter((x) => x.type !== "IPBN").map((x, i) => <div key={`i${i}`}><dt>{x.type}</dt><dd className="mono">{x.value}</dd></div>)}
            </dl>
          </Section>
          <Section title="Something wrong?" hint="Tell ZAMCOPS; an officer checks it and updates WIPO Connect">
            <Correct fields={data.fields.filter((f) => !["affiliation"].includes(f.code))} onDone={reload} />
          </Section>
          {data.corrections.length > 0 && (
            <Section title="What I asked to change">
              <dl className="kv-list">{data.corrections.map((c) => (
                <div key={c.id}><dt>{c.field_label}<span className="small muted block">{day(c.raised_at)}</span></dt>
                  <dd><b>{c.proposed_value}</b><span className="block">{c.status === "OPEN" ? <span className="dot warn">Waiting for ZAMCOPS</span> : c.status === "DONE" ? <span className="dot ok">Updated in WIPO Connect</span> : <span className="dot bad">Not changed{c.close_note ? `: ${c.close_note}` : ""}</span>}</span></dd></div>))}
              </dl>
            </Section>
          )}
          <p className="small muted">Last copied from WIPO Connect {day(r.synced_at)}.</p>
        </div>
      </div>
    </div>
  );
}

export default function WipoRecordPage() {
  return <Body />;
}
