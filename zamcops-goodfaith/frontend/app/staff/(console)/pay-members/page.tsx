"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NO_SIGN, SignFields, signed } from "@/components/SignFields";
import { Alert, Badge, Empty, Field, LoadError, Loading } from "@/components/ui";
import { post } from "@/lib/api";
import { date, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { RUN_TONE, type Run } from "@/lib/runs";

type Request = { id: number; amount: string; method_label: string; account_name: string; account_number: string; bank_name: string; requested_at: string; member_name: string; member_number: string; priority: boolean };
type Statement = { code: string; total: string; at: string; period: string };
type Release = { id: number; amount: string; left: string; note: string; created_by: string; created_at: string; mine: boolean };
type Data = { on: boolean; can_release: boolean; can_pay: boolean; asked: string; releases: Release[]; requests: Request[]; statements: Statement[]; runs: Run[] };
type Row = { member_id: number; name: string; member_number: string; amount: string; why_not: string; to: string };

const message = (x: unknown) => (x instanceof Error ? x.message : "That did not work. Try again.");
const flip = (list: number[], id: number, on: boolean) => (on ? [...list, id] : list.filter((x) => x !== id));
const sum = (rows: { amount: string }[]) => rows.reduce((t, r) => t + Math.round(Number(r.amount) * 100), 0) / 100;

function Prepare({ body, count, total, from }: { body: object; count: number; total: number; from?: Release }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const over = !!from && total > Number(from.left);
  async function go() {
    setBusy(true); setErr("");
    try { const r = await post<Run>("/staff/pay-members/", { ...body, release: from?.id }); router.push(`/staff/pay-members/${r.id}`); } catch (x) { setErr(message(x)); setBusy(false); }
  }
  return (
    <div className="stack tight">
      {err && <Alert kind="red">{err}</Alert>}
      <div className="row spread"><span>{count === 0 ? "Choose who to pay." : <>{count} chosen, <b className="num">{kwacha(total)}</b>{over ? ". This is more than the money left." : ""}</>}</span>
        <button className="btn" disabled={busy || count === 0 || !from || over} onClick={() => void go()}>{busy ? "Preparing…" : "Prepare payment"}</button></div>
    </div>
  );
}

function Releases({ data, done }: { data: Data; done: () => void }) {
  const [f, setF] = useState({ amount: "", note: "" }); const [sign, setSign] = useState(NO_SIGN);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  async function send(body: object) {
    setBusy(true); setErr("");
    try { await post("/staff/pay-members/releases/", body); setF({ amount: "", note: "" }); done(); } catch (x) { setErr(message(x)); } finally { setBusy(false); setSign(NO_SIGN); }
  }
  return (
    <section className="panel">
      <div className="panel-head"><h2>Money released for members</h2></div>
      {err && <Alert kind="red">{err}</Alert>}
      {data.releases.length === 0 ? <p className="muted">{data.can_release ? "None yet. Release an amount below." : "None yet. The finance officer releases it."}</p> : <div>{data.releases.map((r) => (
        <div key={r.id} className="row spread lined">
          <div><b className="num">{kwacha(r.left)}</b> left of {kwacha(r.amount)}<div className="small muted">{r.note ? `${r.note} · ` : ""}released by {r.created_by}, {date(r.created_at)}</div></div>
          {data.can_release && <button className="btn small ghost" disabled={busy} onClick={() => { if (window.confirm(`Stop the ${kwacha(r.left)} that is left? Payments already sent go on.`)) void send({ stop: r.id }); }}>Stop</button>}
        </div>))}</div>}
      {data.can_release && (
        <form className="stack" onSubmit={(e) => { e.preventDefault(); void send({ ...f, ...sign }); }}>
          <h3>Release money</h3>
          <Field label="Amount in kwacha" htmlFor="ra"><input id="ra" className="input max-w-75" inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
          <Field label="What it is for (optional)" htmlFor="rn"><input id="rn" className="input" maxLength={200} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
          <SignFields value={sign} onChange={setSign} />
          <div><button className="btn" disabled={busy || !(Number(f.amount) > 0) || !signed(sign)}>{busy ? "Releasing…" : "Release money"}</button></div>
        </form>
      )}
    </section>
  );
}

function Requests({ rows, pay, from, done }: { rows: Request[]; pay: boolean; from?: Release; done: () => void }) {
  const [err, setErr] = useState("");
  /** From the top of the list, everyone the released money can cover. */
  const inOrder = () => { let left = Math.round(Number(from?.left ?? 0) * 100); const ids: number[] = []; for (const r of rows) { const a = Math.round(Number(r.amount) * 100); if (a > left) break; left -= a; ids.push(r.id); } setPicked(ids); };
  async function first(r: Request) { setErr(""); try { await post(`/staff/pay-members/requests/${r.id}/priority/`, { on: !r.priority }); done(); } catch (x) { setErr(message(x)); } }
  const [picked, setPicked] = useState<number[]>([]);
  const chosen = rows.filter((r) => picked.includes(r.id));
  return (
    <section className="panel">
      <div className="panel-head"><h2>Members asking to be paid</h2>
        {pay && from && rows.length > 1 && <button className="btn small ghost" onClick={() => (chosen.length ? setPicked([]) : inOrder())}>{chosen.length ? "Clear" : "Choose from the top"}</button>}</div>
      {err && <Alert kind="red">{err}</Alert>}
      {rows.length === 0 ? <p className="muted">No requests are waiting.</p> : (
        <>
          <div>{rows.map((r) => (
            <div key={r.id} className="row spread lined">
              <label className="flex min-w-0 flex-1 items-center gap-3">
                {pay && <input type="checkbox" checked={picked.includes(r.id)} onChange={(e) => setPicked(flip(picked, r.id, e.target.checked))} />}
                <span className="min-w-0"><b>{r.member_name}</b> <span className="muted num">{r.member_number}</span>{r.priority && <> <Badge status="SUBMITTED" label="Pay first" /></>}
                  <span className="small muted block wrap-anywhere">{r.method_label}{r.bank_name ? `, ${r.bank_name}` : ""} · {r.account_name} · {r.account_number}</span></span>
              </label>
              <div className={pay ? "row tight max-sm:basis-full max-sm:justify-end" : "row tight"}><span className="num">{kwacha(r.amount)}</span>{pay && <button className="btn small ghost" aria-label={`${r.priority ? "Usual order for" : "Pay first:"} ${r.member_name}`} onClick={() => void first(r)}>{r.priority ? "Usual order" : "Pay first"}</button>}</div>
            </div>))}</div>
          {pay && <Prepare body={{ requests: chosen.map((r) => r.id) }} count={chosen.length} total={sum(chosen)} from={from} />}
        </>
      )}
    </section>
  );
}

function StatementRows({ code, pay, from }: { code: string; pay: boolean; from?: Release }) {
  const { data, error, loading, reload } = useApi<Row[]>(`/staff/pay-members/statement/${code}/`);
  const [off, setOff] = useState<number[]>([]);
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const can = data.filter((r) => !r.why_not), chosen = can.filter((r) => !off.includes(r.member_id));
  return (
    <>
      <div>{data.map((r) => (
        <div key={r.member_id} className="row spread lined">
          <label className="flex min-w-0 flex-1 items-center gap-3">
            {pay && <input type="checkbox" disabled={!!r.why_not} checked={!r.why_not && !off.includes(r.member_id)} onChange={(e) => setOff(flip(off, r.member_id, !e.target.checked))} />}
            <span className="min-w-0"><b>{r.name}</b> <span className="muted num">{r.member_number}</span><span className="small muted block">{r.why_not || `Same as last time: ${r.to}`}</span></span>
          </label>
          <span className="num">{kwacha(r.amount)}</span>
        </div>))}</div>
      {pay && <Prepare body={{ statement: code, members: chosen.map((r) => r.member_id) }} count={chosen.length} total={sum(chosen)} from={from} />}
    </>
  );
}

export default function PayMembers() {
  const { data, error, loading, reload } = useApi<Data>("/staff/pay-members/");
  const [code, setCode] = useState(""); const [rid, setRid] = useState(0);
  if (loading && !data) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  const usable = data.releases.filter((r) => !r.mine && Number(r.left) > 0), from = usable.find((r) => r.id === rid) ?? usable[0];
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Pay members</h1></div>
          <div className="fig num">{kwacha(data.asked)}</div>
          <div className="s">asked for by {data.requests.length} {data.requests.length === 1 ? "member" : "members"}.</div>
        </div>
        {data.on ? <p className="muted">The finance officer releases an amount. The distributions officer chooses who is paid from it.</p>
          : <Alert>Paying from the portal is not switched on yet. Until then, pay each member yourself and the finance officer marks the request paid under Royalties.</Alert>}
      </section>
      {data.on && <Releases data={data} done={() => void reload()} />}
      {data.on && data.can_pay && !from && data.releases.some((r) => r.mine) && <Alert>You released this money, so a different officer must pay it out.</Alert>}
      {data.on && data.can_pay && usable.length > 1 && <section className="panel"><Field label="Pay from" htmlFor="rf"><select id="rf" className="input" value={from?.id} onChange={(e) => setRid(Number(e.target.value))}>{usable.map((r) => <option key={r.id} value={r.id}>{kwacha(r.left)} left{r.note ? `, ${r.note}` : ""}</option>)}</select></Field></section>}
      {data.on && <Requests rows={data.requests} pay={data.can_pay} from={from} done={() => void reload()} />}
      {data.on && (
        <section className="panel">
          <div className="panel-head"><h2>{data.can_pay ? "Pay from a statement" : "Statements"}</h2></div>
          {data.statements.length === 0 ? <p className="muted">No statement has been imported yet.</p> : (
            <Field label="Statement" htmlFor="st"><select id="st" className="input" value={code} onChange={(e) => setCode(e.target.value)}>
              <option value="">Choose a statement</option>{data.statements.map((s) => <option key={s.code} value={s.code}>{s.period}, {kwacha(s.total)}, imported {date(s.at)}</option>)}</select></Field>
          )}
          {code && <StatementRows key={code} code={code} pay={data.can_pay} from={from} />}
        </section>
      )}
      <section className="panel">
        <div className="panel-head"><h2>Payments</h2></div>
        {data.runs.length === 0 ? <Empty title="No payments yet">Payments to members appear here.</Empty> : data.runs.map((r) => (
          <Link key={r.id} href={`/staff/pay-members/${r.id}`} className="row spread lined">
            <div><b>Payment {r.id}</b> <Badge status={RUN_TONE[r.status]} label={r.status_label} /><div className="small muted">{r.count} {r.count === 1 ? "member" : "members"} · prepared by {r.created_by}, {date(r.created_at)}{r.failed > 0 ? ` · ${r.failed} not paid` : ""}</div></div>
            <span className="num">{kwacha(r.total)}</span>
          </Link>
        ))}
      </section>
    </div>
  );
}
