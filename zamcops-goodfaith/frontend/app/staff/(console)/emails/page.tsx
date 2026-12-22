"use client";
import { useEffect, useState } from "react";
import { KV, Pager, SlideOver } from "@/components/StaffUi";
import { Alert, Badge, Empty, Field, LoadError, Loading } from "@/components/ui";
import { api, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Mailing = {
  id: number; subject: string; body: string; audience: string; audience_label: string; status: string; status_label: string; problem: string;
  created_at: string; started_at: string | null; by: string; total: number; stalled: boolean;
  counts: { waiting: number; taken: number; sent: number; failed: number; skipped: number };
  failed?: { id: number; name: string; email: string; error: string }[];
};
type Invites = { opened: number; invited: number; no_email: number; shared: number; taken: number; failed: number };
type List = Page<Mailing> & { invites: Invites; ready: boolean; daily_limit: number | null; left_today: number | null; opted_out: number; test_to: string; audiences: { key: string; label: string; count: number }[] };

const TONE: Record<string, string> = { DRAFT: "DRAFT", SENDING: "PENDING", PAUSED: "REJECTED", STOPPED: "REJECTED", DONE: "VERIFIED" };
const when = (d: string) => new Date(d).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
const people = (n: number) => `${n.toLocaleString("en-GB")} ${n === 1 ? "person" : "people"}`;
const message = (x: unknown) => (x instanceof Error ? x.message : "That did not work. Try again.");

const INVITE = {
  subject: "Your ZAMCOPS account is ready to open",
  body: "Dear {name},\n\nZAMCOPS now has an online portal for its members. The works we hold for you are already in it, and you can see them as soon as you open your account. The rest of the portal needs an activation fee.\n\nThese are your own numbers. You need one of them to open your account.",
};
const CLAIM = {
  subject: "Your ZAMCOPS account is ready to open",
  body: "Dear {name},\n\nZAMCOPS has added you and your works to the online member portal.\n\n1. Go to https://members.zamcopsportal.org/claim and enter your email and mobile number.\n2. Type the 6-digit code we email you, and choose a password. Your account is open.\n\nZAMCOPS will never phone or message you to ask for your password or your code.",
};
const READY: Record<string, { subject: string; body: string }> = { invite: INVITE, remind: { ...INVITE, subject: "Reminder: your ZAMCOPS account is ready to open" }, unclaimed: CLAIM };
const BLANK = "Dear {name},\n\n";

function Compose({ first, list, onChange, onSent }: { first: Mailing | null; list: List; onChange: () => void; onSent: () => void }) {
  const [id, setId] = useState(first?.id ?? null);
  const [f, setF] = useState({ subject: first?.subject ?? "", body: first?.body ?? BLANK, audience: first?.audience ?? "all" });
  const invite = f.audience === "invite" || f.audience === "remind";
  /** Choosing an invitation fills in its wording, unless the officer has written their own. */
  const choose = (audience: string) => {
    const own = f.body !== BLANK && !Object.values(READY).some((r) => r.body === f.body);
    setF(own ? { ...f, audience } : { audience, subject: READY[audience]?.subject ?? "", body: READY[audience]?.body ?? BLANK });
  };
  const [err, setErr] = useState(""); const [ok, setOk] = useState(""); const [busy, setBusy] = useState(false);
  const group = list.audiences.find((a) => a.key === f.audience);
  const filled = !!f.subject.trim() && !!f.body.trim();
  const save = async () => {
    const m = await post<Mailing>(id ? `/staff/mailings/${id}/` : "/staff/mailings/", f);
    setId(m.id); onChange();
    return m.id;
  };
  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setErr(""); setOk("");
    try { await fn(); } catch (x) { setErr(message(x)); } finally { setBusy(false); }
  };
  const send = () => {
    if (!group || !window.confirm(`Send “${f.subject.trim()}” to ${people(group.count)}? It cannot be taken back.`)) return;
    void run(async () => { const n = await save(); await post(`/staff/mailings/${n}/send/`, { count: group.count }); onSent(); });
  };
  const late = group && list.daily_limit !== null && group.count > (list.left_today ?? 0);
  return (
    <div className="stack">
      {err && <Alert kind="red">{err}</Alert>}
      {ok && <Alert kind="green">{ok}</Alert>}
      <Field label="Who gets it" htmlFor="ma" hint={group ? `${people(group.count)}. Anyone who stopped these emails is left out.` : undefined}>
        <select id="ma" className="input" value={f.audience} onChange={(e) => choose(e.target.value)}>{list.audiences.map((a) => <option key={a.key} value={a.key}>{a.label}</option>)}</select>
      </Field>
      <Field label="Subject" htmlFor="ms"><input id="ms" className="input" maxLength={150} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field>
      <Field label="Message" htmlFor="mb" hint="{name} becomes each person's own name. Web addresses become links."><textarea id="mb" className="input" rows={12} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
      {invite && <p className="small muted">Under your message, each person gets their own IPI number and WIPO Connect ID, a button that opens the portal with the number filled in, and the 2 steps. A test shows made-up numbers.</p>}
      {late && <p className="small muted">The email plan allows {list.left_today} more in the next 24 hours. The rest go out by themselves as the limit frees up.</p>}
      <div className="row">
        <button className="btn ghost" disabled={busy || !filled || !list.ready} onClick={() => void run(async () => { const n = await save(); await post(`/staff/mailings/${n}/test/`); setOk(`Test sent to ${list.test_to}.`); })}>Send me a test</button>
        <button className="btn ghost" disabled={busy || !filled} onClick={() => void run(async () => { await save(); setOk("Draft saved."); })}>Save draft</button>
        <button className="btn" disabled={busy || !filled || !list.ready || !group?.count} onClick={send}>{busy ? "One moment…" : `Send to ${people(group?.count ?? 0)}`}</button>
      </div>
      {id && <button className="btn small ghost" disabled={busy} onClick={() => { if (window.confirm("Delete this draft?")) void run(async () => { await post(`/staff/mailings/${id}/delete/`); onSent(); }); }}>Delete draft</button>}
    </div>
  );
}

function Report({ id, onChange }: { id: number; onChange: () => void }) {
  const [m, setM] = useState<Mailing | null>(null); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const sending = !m || m.status === "SENDING";
  useEffect(() => {
    let live = true;
    const get = () => api<Mailing>(`/staff/mailings/${id}/`).then((x) => { if (live) setM(x); }).catch((x) => { if (live) setErr(message(x)); });
    void get();
    const t = sending ? setInterval(get, 5000) : undefined;
    return () => { live = false; clearInterval(t); };
  }, [id, sending]);
  if (!m) return err ? <Alert kind="red">{err}</Alert> : <Loading />;
  const act = async (a: "stop" | "resume") => {
    setBusy(true); setErr("");
    try { setM(await post<Mailing>(`/staff/mailings/${id}/${a}/`)); onChange(); } catch (x) { setErr(message(x)); } finally { setBusy(false); }
  };
  return (
    <div className="stack">
      {err && <Alert kind="red">{err}</Alert>}
      {m.problem && <Alert kind="red">{m.problem}. Nobody is emailed twice when you continue.</Alert>}
      <div className="stats">
        <div><span>Sent</span><b className="num">{m.counts.sent}</b></div>
        <div><span>Waiting</span><b className="num">{m.counts.waiting + m.counts.taken}</b></div>
        <div><span>Failed</span><b className="num">{m.counts.failed}</b></div>
        <div><span>Left out</span><b className="num">{m.counts.skipped}</b></div>
      </div>
      <div className="row">
        {(m.status === "SENDING" || m.status === "PAUSED") && <button className="btn ghost" disabled={busy} onClick={() => void act("stop")}>Stop sending</button>}
        {(m.status === "PAUSED" || m.stalled || (m.status === "STOPPED" && m.counts.waiting > 0)) && <button className="btn" disabled={busy} onClick={() => void act("resume")}>Continue sending</button>}
      </div>
      <div className="stack gap-2.5">
        <KV k="Sent to">{m.audience_label}</KV>
        <KV k="Sent by">{m.by}{m.started_at ? `, ${when(m.started_at)}` : ""}</KV>
        <KV k="Message"><span className="whitespace-pre-wrap">{m.body}</span></KV>
      </div>
      {!!m.failed?.length && <div className="stack tight"><h3>Not delivered</h3>{m.failed.map((r) => <div key={r.id}><b>{r.name}</b> <span className="small muted wrap-anywhere">{r.email}. {r.error}</span></div>)}</div>}
    </div>
  );
}

export default function Emails() {
  const [page, setPage] = useState(1); const [open, setOpen] = useState<Mailing | "new" | null>(null);
  const { data, error, loading, reload } = useApi<List>(`/staff/mailings/?page=${page}`);
  if (loading && !data) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const close = () => { setOpen(null); void reload(); };
  const count = (k: string) => data.audiences.find((a) => a.key === k)?.count ?? 0;
  const i = data.invites;
  const cannot = ([[i.no_email, "with no email address"], [i.shared, "who share an email address with another member"], [i.taken, "whose email address already has an account"], [i.failed, "whose email address did not work"]] as const).filter(([n]) => n > 0).map(([n, why]) => `${n.toLocaleString("en-GB")} ${why}`);
  const draft = open === "new" || open?.status === "DRAFT";
  return (
    <div className="page">
      <section className="panel">
        <div className="top"><div className="row"><h1>Email members</h1></div>
          <div className="fig num">{data.audiences[0].count}</div>
          <div className="s">people can be emailed{data.opted_out > 0 ? `, ${data.opted_out} stopped these emails` : ""}.</div></div>
        {!data.ready && <Alert>Email is not connected on the server yet. You can write drafts now and send them once it is.</Alert>}
        <div className="row"><button className="btn" onClick={() => setOpen("new")}>Write an email</button></div>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Invitations to open an account</h2></div>
        <div className="stats">
          <div><span>Can be invited now</span><b className="num">{count("invite")}</b></div>
          <div><span>Invited</span><b className="num">{data.invites.invited}</b></div>
          <div><span>Accounts opened</span><b className="num">{data.invites.opened}</b></div>
          <div><span>Can be reminded</span><b className="num">{count("remind")}</b></div>
        </div>
        {cannot.length > 0 && <p className="small muted">Cannot be invited yet: {cannot.join("; ")}. Correct their email under Rights owners and they join the list.</p>}
      </section>
      <section className="panel">
        {data.results.length === 0 ? <Empty title="No emails yet">Emails you write to members appear here, with how many were delivered.</Empty> : (
          <>
            {data.results.map((m) => (
              <button key={m.id} className="entry" onClick={() => setOpen(m)}>
                <span className="thumb coin" aria-hidden>{m.subject.charAt(0).toUpperCase()}</span>
                <span><b>{m.subject}</b><small>{m.audience_label}</small><small className="role-line">{m.status === "DRAFT" ? `Written ${when(m.created_at)}` : `${m.counts.sent} of ${m.total} sent`}</small></span>
                <Badge status={TONE[m.status]} label={m.status_label} />
              </button>
            ))}
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
      {open && <SlideOver key={open === "new" ? "new" : open.id} title={open === "new" ? "Write an email" : open.subject} onClose={close}>
        {draft ? <Compose first={open === "new" ? null : open} list={data} onChange={() => void reload()} onSent={close} /> : <Report id={(open as Mailing).id} onChange={() => void reload()} />}</SlideOver>}
    </div>
  );
}
