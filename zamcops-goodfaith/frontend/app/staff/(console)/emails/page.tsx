"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { KV, Pager, SlideOver } from "@/components/StaffUi";
import { Alert, Badge, Empty, Field, LoadError, Loading } from "@/components/ui";
import { api, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/staff";

type Person = { id: number; name: string; email: string; number: string; state?: string; label?: string; times?: number; last?: string | null };
type People = Page<Person> & { counts?: Record<string, number> };
type Mailing = {
  id: number; subject: string; body: string; audience: string; audience_label: string; status: string; status_label: string; problem: string;
  created_at: string; started_at: string | null; by: string; total: number; stalled: boolean;
  counts: { waiting: number; taken: number; sent: number; failed: number; skipped: number };
  failed?: { id: number; name: string; email: string; error: string }[];
  picked: boolean; chosen: Person[];
};
type List = Page<Mailing> & { ready: boolean; daily_limit: number | null; left_today: number | null; opted_out: number; test_to: string; audiences: { key: string; label: string; count: number }[] };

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

/** Badge colour for where someone stands. Anything not here is a reason they cannot be emailed. */
const STANDS: Record<string, string> = { invite: "DRAFT", remind: "PENDING", sent: "PENDING", queued: "PENDING", opened: "VERIFIED", WAITING: "PENDING", TAKEN: "PENDING", SENT: "VERIFIED", FAILED: "REJECTED", SKIPPED: "DRAFT" };

/** Reasons an officer can clear by writing a better email address on the rights owner's page. */
const FIXABLE = ["no_email", "failed", "shared", "taken"];

/** The people themselves, with a search. `query` says which: a group, one sending, or rights owners by where they stand. `pick` adds tick boxes. */
function PeopleList({ query, picked, onPick, onCounts, empty = "Nobody is in this group." }: { query: Record<string, string>; picked?: Person[]; onPick?: (p: Person[]) => void; onCounts?: (c: Record<string, number>) => void; empty?: string }) {
  const [typed, setTyped] = useState(""); const [q, setQ] = useState(""); const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<People>(`/staff/mailings/people/?${new URLSearchParams({ ...query, page: String(page), ...(q && { q }) })}`);
  useEffect(() => { const t = setTimeout(() => { setQ(typed.trim()); setPage(1); }, 300); return () => clearTimeout(t); }, [typed]);
  useEffect(() => { if (data?.counts) onCounts?.(data.counts); }, [data, onCounts]);
  const has = (p: Person) => !!picked?.some((x) => x.id === p.id);
  const body = (p: Person) => (
    <>
      <span className="min-w-0"><b>{p.name}</b>{p.email && <small>{p.email}</small>}{(p.number || !!p.times) && <small>{[p.number, p.times ? `${p.times} ${p.times === 1 ? "email" : "emails"}, last on ${when(p.last!)}` : ""].filter(Boolean).join(". ")}</small>}</span>
      {p.label && !onPick && <Badge status={STANDS[p.state!] ?? "REJECTED"} label={p.label} />}
      {query.show && FIXABLE.includes(p.state!) && <Link className="btn small ghost justify-self-start" href={`/staff/rights-owners/${p.id}`}>{p.state === "no_email" ? "Add email" : "Change email"}</Link>}
    </>
  );
  return (
    <div className="stack tight">
      <input className="search" type="search" placeholder="Search name, email or number" aria-label="Search people" value={typed} onChange={(e) => setTyped(e.target.value)} />
      {error ? <LoadError message={error} retry={reload} /> : loading || !data ? <Loading /> : (
        <>
          <p className="small muted" role="status">{q ? `${people(data.total)} found` : people(data.total)}</p>
          {data.total === 0 ? <Empty title="Nobody here">{q ? "Check the spelling, or search by email." : empty}</Empty> : (
            <div className="people">
              {data.results.map((p) => onPick
                ? <label key={p.id} className={has(p) ? "on" : ""}><input type="checkbox" checked={has(p)} onChange={() => onPick(has(p) ? picked!.filter((x) => x.id !== p.id) : [...picked!, p])} />{body(p)}</label>
                : <div key={p.id}>{body(p)}</div>)}
            </div>
          )}
          <Pager page={data.page} pages={data.pages} onPage={setPage} />
        </>
      )}
    </div>
  );
}

type Start = { audience: string; people: Person[] };

function Compose({ first, start, list, onChange, onSent }: { first: Mailing | null; start?: Start; list: List; onChange: () => void; onSent: () => void }) {
  const [id, setId] = useState(first?.id ?? null);
  const [f, setF] = useState({ subject: first?.subject ?? READY[start?.audience ?? ""]?.subject ?? "", body: first?.body ?? READY[start?.audience ?? ""]?.body ?? BLANK, audience: first?.audience ?? start?.audience ?? "all" });
  const [picking, setPicking] = useState(first?.picked ?? !!start?.people.length); const [picked, setPicked] = useState<Person[]>(first?.chosen ?? start?.people ?? []);
  const invite = f.audience === "invite" || f.audience === "remind";
  /** Choosing an invitation fills in its wording, unless the officer has written their own. */
  const choose = (audience: string) => {
    setPicked([]);
    const own = f.body !== BLANK && !Object.values(READY).some((r) => r.body === f.body);
    setF(own ? { ...f, audience } : { audience, subject: READY[audience]?.subject ?? "", body: READY[audience]?.body ?? BLANK });
  };
  const [err, setErr] = useState(""); const [ok, setOk] = useState(""); const [busy, setBusy] = useState(false);
  const [some, setSome] = useState("50");
  const group = list.audiences.find((a) => a.key === f.audience);
  const now = picking ? picked.length : invite ? Math.min(Number(some) || 0, group?.count ?? 0) : group?.count ?? 0;
  const filled = !!f.subject.trim() && !!f.body.trim() && (!picking || picked.length > 0);
  const save = async () => {
    const m = await post<Mailing>(id ? `/staff/mailings/${id}/` : "/staff/mailings/", { ...f, chosen: picking ? picked.map((p) => p.id) : [] });
    setId(m.id); onChange();
    if (picking) setPicked(m.chosen); // leaves out anyone who can no longer get it
    return m.id;
  };
  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setErr(""); setOk("");
    try { await fn(); } catch (x) { setErr(message(x)); } finally { setBusy(false); }
  };
  const send = () => {
    if (!group || !window.confirm(`Send “${f.subject.trim()}” to ${people(now)}? It cannot be taken back.`)) return;
    void run(async () => { const n = await save(); await post(`/staff/mailings/${n}/send/`, { count: picking ? now : group.count, ...(invite && !picking && { limit: now }) }); onSent(); });
  };
  const late = group && list.daily_limit !== null && now > (list.left_today ?? 0);
  return (
    <div className="stack">
      {err && <Alert kind="red">{err}</Alert>}
      {ok && <Alert kind="green">{ok}</Alert>}
      <Field label="Who gets it" htmlFor="ma" hint={group ? `${people(group.count)}. Anyone who stopped these emails is left out.` : undefined}>
        <select id="ma" className="input" value={f.audience} onChange={(e) => choose(e.target.value)}>{list.audiences.map((a) => <option key={a.key} value={a.key}>{a.label} ({a.count.toLocaleString("en-GB")})</option>)}</select>
      </Field>
      <div className="filters" role="group" aria-label="Everyone or some people">
        <button type="button" aria-pressed={!picking} onClick={() => setPicking(false)}>Everyone in this group</button>
        <button type="button" aria-pressed={picking} onClick={() => setPicking(true)}>Only people I pick</button>
      </div>
      {picking && picked.length > 0 && <div className="stack tight"><p className="small"><b>{people(picked.length)} picked</b></p><div className="picked">{picked.map((p) => <button key={p.id} type="button" className="btn small ghost" aria-label={`Remove ${p.name}`} onClick={() => setPicked(picked.filter((x) => x.id !== p.id))}>{p.name} <span aria-hidden>×</span></button>)}</div></div>}
      {picking ? <PeopleList key={f.audience} query={{ audience: f.audience }} picked={picked} onPick={setPicked} />
        : <details><summary>See who is in this group</summary><PeopleList key={f.audience} query={{ audience: f.audience }} /></details>}
      <Field label="Subject" htmlFor="ms"><input id="ms" className="input" maxLength={150} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field>
      <Field label="Message" htmlFor="mb" hint="{name} becomes each person's own name. Web addresses become links."><textarea id="mb" className="input" rows={12} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
      {invite && !picking && <Field label="How many to send now" htmlFor="mn" hint="The next time you send, it carries on with people who have not had one yet. Nobody gets the same invitation twice."><input id="mn" className="input" inputMode="numeric" maxLength={5} value={some} onChange={(e) => setSome(e.target.value.replace(/\D/g, ""))} /></Field>}
      {invite && <p className="small muted">Under your message, each person gets their own IPI number and WIPO Connect ID, a button that opens the portal with the number filled in, and the 2 steps. A test shows made-up numbers.</p>}
      {late && <p className="small muted">The email plan allows {list.left_today} more in the next 24 hours. The rest go out by themselves as the limit frees up.</p>}
      <div className="row">
        <button className="btn ghost" disabled={busy || !filled || !list.ready} onClick={() => void run(async () => { const n = await save(); await post(`/staff/mailings/${n}/test/`); setOk(`Test sent to ${list.test_to}.`); })}>Send me a test</button>
        <button className="btn ghost" disabled={busy || !filled} onClick={() => void run(async () => { await save(); setOk("Draft saved."); })}>Save draft</button>
        <button className="btn" disabled={busy || !filled || !list.ready || !now} onClick={send}>{busy ? "One moment…" : `Send to ${people(now)}`}</button>
      </div>
      {id && <button className="btn small ghost" disabled={busy} onClick={() => { if (window.confirm("Delete this draft?")) void run(async () => { await post(`/staff/mailings/${id}/delete/`); onSent(); }); }}>Delete draft</button>}
    </div>
  );
}

const SHOW: [string, string][] = [["invite", "Can be invited"], ["remind", "Can be reminded"], ["sent", "Invited"], ["opened", "Account opened"], ["no_email", "No email"], ["cannot", "Cannot be invited"], ["all", "All"]];
const NOBODY: Record<string, string> = { invite: "Everyone who can be invited has been. Look under “Cannot be invited” for the rest.", remind: "People appear here 7 days after their invitation.", sent: "People appear here once you send an invitation." };

function Invitations({ onInvite }: { onInvite: (s: Start) => void }) {
  const [show, setShow] = useState("invite"); const [picked, setPicked] = useState<Person[]>([]); const [counts, setCounts] = useState<Record<string, number>>({});
  const can = show === "invite" || show === "remind"; const word = show === "remind" ? "Remind" : "Invite";
  return (
    <section className="panel">
      <div className="panel-head"><h2>Invitations to open an account</h2>
        {can && <button className="btn" disabled={!picked.length && !counts[show]} onClick={() => onInvite({ audience: show, people: picked })}>{picked.length ? `${word} ${people(picked.length)}` : `${word} everyone, in groups`}</button>}</div>
      <p className="small muted">Tick the people you want, or invite them in groups. Each person gets one invitation and at most 2 reminders, at least 7 days apart.</p>
      <div className="filters" role="group" aria-label="Filter rights owners">
        {SHOW.map(([k, l]) => <button key={k} aria-pressed={show === k} onClick={() => { setShow(k); setPicked([]); }}>{l}{counts[k] !== undefined && ` (${counts[k].toLocaleString("en-GB")})`}</button>)}
      </div>
      {(show === "cannot" || show === "no_email") && <p className="small muted">Someone whose email is added or corrected can then be invited.</p>}
      <PeopleList key={show} query={{ show }} onCounts={setCounts} empty={NOBODY[show]} {...(can && { picked, onPick: setPicked })} />
    </section>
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
      <div className="stack tight"><h3>Who it went to</h3><PeopleList key={m.status} query={{ mailing: String(id) }} /></div>
      {!!m.failed?.length && <div className="stack tight"><h3>Not delivered</h3>{m.failed.map((r) => <div key={r.id}><b>{r.name}</b> <span className="small muted wrap-anywhere">{r.email}. {r.error}</span></div>)}</div>}
    </div>
  );
}

export default function Emails() {
  const [page, setPage] = useState(1); const [open, setOpen] = useState<Mailing | "new" | null>(null); const [start, setStart] = useState<Start>(); const [members, setMembers] = useState(false); const [sentAt, setSentAt] = useState(0);
  const { data, error, loading, reload } = useApi<List>(`/staff/mailings/?page=${page}`);
  if (loading && !data) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const close = () => { setOpen(null); setStart(undefined); setSentAt((n) => n + 1); void reload(); };
  const draft = open === "new" || open?.status === "DRAFT";
  return (
    <div className="page">
      <section className="panel">
        <div className="top"><div className="row"><h1>Email members</h1></div>
          <div className="fig num">{data.audiences[0].count}</div>
          <div className="s">people can be emailed{data.opted_out > 0 ? `, ${data.opted_out} stopped these emails` : ""}.</div></div>
        {!data.ready && <Alert>Email is not connected on the server yet. You can write drafts now and send them once it is.</Alert>}
        <div className="row"><button className="btn" onClick={() => setOpen("new")}>Write an email</button><button className="btn ghost" onClick={() => setMembers(true)}>See their emails</button></div>
      </section>
      <Invitations key={sentAt} onInvite={(s) => { setStart(s); setOpen("new"); }} />
      <section className="panel">
        <h2>Emails written and sent</h2>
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
      {members && <SlideOver title="Members who can be emailed" onClose={() => setMembers(false)}><PeopleList query={{ audience: "all" }} /></SlideOver>}
      {open && <SlideOver key={open === "new" ? "new" : open.id} title={open === "new" ? "Write an email" : open.subject} onClose={close}>
        {draft ? <Compose first={open === "new" ? null : open} start={start} list={data} onChange={() => void reload()} onSent={close} /> : <Report id={(open as Mailing).id} onChange={() => void reload()} />}</SlideOver>}
    </div>
  );
}
