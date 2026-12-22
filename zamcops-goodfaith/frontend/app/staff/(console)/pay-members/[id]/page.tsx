"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert, Badge, Field, LoadError, Loading } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { RUN_TONE, type RunDetail, type RunItem } from "@/lib/runs";

type Act = (action: string, body?: object) => Promise<boolean>;

function Line({ i, run, busy, act }: { i: RunItem; run: RunDetail; busy: boolean; act: Act }) {
  const [bank, setBank] = useState("");
  const open = run.status === "READY" || run.status === "CHECKING";
  return (
    <div className="row spread lined">
      <div className="min-w-0">
        <b>{i.member_name}</b> <span className="muted num">{i.member_number}</span>
        <div className="small muted wrap-anywhere">{i.method_label}{i.bank_name ? `, ${i.bank_name}` : ""} · {i.account_number}{i.state === "PAID" ? ` · ${i.reference}` : ""}</div>
        {i.checked_name && <div className="small">Account holder: <b>{i.checked_name}</b>{i.name_differs && <> <Badge status="FAILED" label="Name differs" /><span className="block muted">Registered name: {i.legal_name}</span></>}</div>}
        {i.note && <div className="small">{i.note}</div>}
      </div>
      <div className="row tight"><span className="num">{kwacha(i.amount)}</span><Badge status={RUN_TONE[i.state]} label={i.state_label} /></div>
      {open && (
        <div className="row tight basis-full">
          {i.state === "PROBLEM" && i.is_bank && run.banks.length > 0 && (
            <select className="input max-w-75" aria-label={`Bank for ${i.member_name}`} value={bank} onChange={(e) => setBank(e.target.value)}><option value="">Choose the bank</option>{run.banks.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>
          )}
          {i.state === "PROBLEM" && <button className="btn small" disabled={busy} onClick={() => void act("recheck", { item: i.id, bank_id: bank })}>Check again</button>}
          <button className="btn small ghost" disabled={busy} aria-label={`Take out ${i.member_name}`} onClick={() => void act("remove", { item: i.id })}>Take out</button>
        </div>
      )}
    </div>
  );
}

function Approve({ run, busy, act }: { run: RunDetail; busy: boolean; act: Act }) {
  const [code, setCode] = useState(""); const [names, setNames] = useState(false);
  const differ = run.items.filter((i) => i.name_differs).length, stuck = run.items.some((i) => i.state !== "OK");
  if (stuck) return <Alert>Fix the lines that need attention, or take them out. Then the payment can be approved.</Alert>;
  if (run.mine) return <Alert>Ready. Ask another finance officer or a super administrator to open this page and approve it.</Alert>;
  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); void act("approve", { code, names_ok: names }).then(() => setCode("")); }}>
      {differ > 0 && <label className="flex items-center gap-3"><input type="checkbox" checked={names} onChange={(e) => setNames(e.target.checked)} /><span>I checked the {differ === 1 ? "name that differs" : `${differ} names that differ`}</span></label>}
      <Field label="Authenticator code" htmlFor="c" hint="The 6 digits your authenticator app shows now"><input id="c" className="input max-w-75" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
      <div><button className="btn" disabled={busy || !code.trim() || (differ > 0 && !names)}>{busy ? "Approving…" : `Approve and send ${kwacha(run.total)}`}</button></div>
    </form>
  );
}

export default function Payment() {
  const { id } = useParams<{ id: string }>();
  const { data: run, error, loading, reload, setData } = useApi<RunDetail>(`/staff/pay-members/${id}/`);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const moving = run?.status === "CHECKING" || run?.status === "SENDING";
  useEffect(() => {
    if (!moving) return;
    const t = setInterval(() => void reload(), 4000);
    return () => clearInterval(t);
  }, [moving, reload]);
  if (loading && !run) return <Loading />;
  if (!run) return <LoadError message={error} retry={reload} />;

  const act: Act = async (action, body = {}) => {
    setBusy(true); setErr("");
    try { setData(await post<RunDetail>(`/staff/pay-members/${id}/${action}/`, body)); return true; } catch (x) { setErr(x instanceof Error ? x.message : "That did not work. Try again."); return false; } finally { setBusy(false); }
  };
  const people = `${run.count} ${run.count === 1 ? "member" : "members"}`;
  const say = { CHECKING: `to ${people}. Lenco is checking the names.`, READY: `to ${people}. Nothing has been sent yet.`, SENDING: `to ${people}. ${run.paid_count} paid so far.`,
    DONE: `paid to ${run.paid_count} ${run.paid_count === 1 ? "member" : "members"}.${run.failed ? ` ${run.failed} not paid and can be paid again.` : ""}`, CANCELLED: "Nothing was sent." }[run.status];
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <Link className="back" href="/staff/pay-members">Pay members</Link>
          <div className="row"><h1>Payment {run.id}</h1><Badge status={RUN_TONE[run.status]} label={run.status_label} /></div>
          <div className="fig num">{kwacha(run.status === "DONE" ? run.paid : run.total)}</div>
          <div className="s">{say}</div>
        </div>
        <p className="small muted">Prepared by {run.created_by}, {dateTime(run.created_at)}{run.approved_by ? `. Approved by ${run.approved_by}, ${dateTime(run.approved_at)}` : ""}.</p>
        {err && <Alert kind="red">{err}</Alert>}
        {run.status === "READY" && <Approve run={run} busy={busy} act={act} />}
        <div className="row">
          {moving && <button className="btn ghost" disabled={busy} onClick={() => void act("refresh")}>Check now</button>}
          {(run.status === "READY" || run.status === "CHECKING") && <button className="btn danger" disabled={busy} onClick={() => { if (window.confirm(`Cancel payment ${run.id}? Nobody in it is paid.`)) void act("cancel"); }}>Cancel payment</button>}
        </div>
      </section>
      {run.items.length > 0 && <section className="panel"><div className="panel-head"><h2>Members</h2></div><div>{run.items.map((i) => <Line key={i.id} i={i} run={run} busy={busy} act={act} />)}</div></section>}
    </div>
  );
}
