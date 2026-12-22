"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert, Badge, Empty, Field, LoadError, Loading } from "@/components/ui";
import { post } from "@/lib/api";
import { date, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { RUN_TONE, type Run } from "@/lib/runs";

type Request = { id: number; amount: string; method_label: string; account_name: string; account_number: string; bank_name: string; requested_at: string; member_name: string; member_number: string };
type Statement = { code: string; total: string; at: string; period: string };
type Data = { on: boolean; requests: Request[]; statements: Statement[]; runs: Run[] };
type Row = { member_id: number; name: string; member_number: string; amount: string; why_not: string; to: string };

const message = (x: unknown) => (x instanceof Error ? x.message : "That did not work. Try again.");
const flip = (list: number[], id: number, on: boolean) => (on ? [...list, id] : list.filter((x) => x !== id));
const sum = (rows: { amount: string }[]) => rows.reduce((t, r) => t + Math.round(Number(r.amount) * 100), 0) / 100;

function Prepare({ body, count, total }: { body: object; count: number; total: number }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  async function go() {
    setBusy(true); setErr("");
    try { const r = await post<Run>("/staff/pay-members/", body); router.push(`/staff/pay-members/${r.id}`); } catch (x) { setErr(message(x)); setBusy(false); }
  }
  return (
    <div className="stack tight">
      {err && <Alert kind="red">{err}</Alert>}
      <div className="row spread"><span>{count === 0 ? "Choose who to pay." : <>{count} chosen, <b className="num">{kwacha(total)}</b></>}</span>
        <button className="btn" disabled={busy || count === 0} onClick={() => void go()}>{busy ? "Preparing…" : "Prepare payment"}</button></div>
    </div>
  );
}

function Requests({ rows }: { rows: Request[] }) {
  const [picked, setPicked] = useState<number[]>([]);
  const chosen = rows.filter((r) => picked.includes(r.id));
  return (
    <section className="panel">
      <div className="panel-head"><h2>Members asking to be paid</h2>
        {rows.length > 1 && <button className="btn small ghost" onClick={() => setPicked(chosen.length === rows.length ? [] : rows.map((r) => r.id))}>{chosen.length === rows.length ? "Clear all" : "Choose all"}</button>}</div>
      {rows.length === 0 ? <p className="muted">No requests are waiting.</p> : (
        <>
          <div>{rows.map((r) => (
            <div key={r.id} className="row spread lined">
              <label className="flex min-w-0 flex-1 items-center gap-3">
                <input type="checkbox" checked={picked.includes(r.id)} onChange={(e) => setPicked(flip(picked, r.id, e.target.checked))} />
                <span className="min-w-0"><b>{r.member_name}</b> <span className="muted num">{r.member_number}</span>
                  <span className="small muted block wrap-anywhere">{r.method_label}{r.bank_name ? `, ${r.bank_name}` : ""} · {r.account_name} · {r.account_number}</span></span>
              </label>
              <span className="num">{kwacha(r.amount)}</span>
            </div>))}</div>
          <Prepare body={{ requests: chosen.map((r) => r.id) }} count={chosen.length} total={sum(chosen)} />
        </>
      )}
    </section>
  );
}

function StatementRows({ code }: { code: string }) {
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
            <input type="checkbox" disabled={!!r.why_not} checked={!r.why_not && !off.includes(r.member_id)} onChange={(e) => setOff(flip(off, r.member_id, !e.target.checked))} />
            <span className="min-w-0"><b>{r.name}</b> <span className="muted num">{r.member_number}</span><span className="small muted block">{r.why_not || `Same as last time: ${r.to}`}</span></span>
          </label>
          <span className="num">{kwacha(r.amount)}</span>
        </div>))}</div>
      <Prepare body={{ statement: code, members: chosen.map((r) => r.member_id) }} count={chosen.length} total={sum(chosen)} />
    </>
  );
}

export default function PayMembers() {
  const { data, error, loading, reload } = useApi<Data>("/staff/pay-members/");
  const [code, setCode] = useState("");
  if (loading) return <Loading />;
  if (error || !data) return <LoadError message={error} retry={reload} />;
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <Link className="back" href="/staff/royalties">Royalties</Link>
          <div className="row"><h1>Pay members</h1></div>
          <div className="fig num">{kwacha(sum(data.requests))}</div>
          <div className="s">asked for by {data.requests.length} {data.requests.length === 1 ? "member" : "members"}.</div>
        </div>
        {data.on ? <p className="muted">You prepare the payment. A different officer approves it, then the money leaves the Lenco account.</p>
          : <Alert>Paying from the portal is not switched on yet. Until then, pay each member yourself and mark the request paid under Royalties.</Alert>}
      </section>
      {data.on && <Requests rows={data.requests} />}
      {data.on && (
        <section className="panel">
          <div className="panel-head"><h2>Pay from a statement</h2></div>
          {data.statements.length === 0 ? <p className="muted">Import a statement under Royalties first.</p> : (
            <Field label="Statement" htmlFor="st"><select id="st" className="input" value={code} onChange={(e) => setCode(e.target.value)}>
              <option value="">Choose a statement</option>{data.statements.map((s) => <option key={s.code} value={s.code}>{s.period}, {kwacha(s.total)}, imported {date(s.at)}</option>)}</select></Field>
          )}
          {code && <StatementRows key={code} code={code} />}
        </section>
      )}
      <section className="panel">
        <div className="panel-head"><h2>Payments</h2></div>
        {data.runs.length === 0 ? <Empty title="No payments yet">Payments you prepare appear here.</Empty> : data.runs.map((r) => (
          <Link key={r.id} href={`/staff/pay-members/${r.id}`} className="row spread lined">
            <div><b>Payment {r.id}</b> <Badge status={RUN_TONE[r.status]} label={r.status_label} /><div className="small muted">{r.count} {r.count === 1 ? "member" : "members"} · prepared by {r.created_by}, {date(r.created_at)}{r.failed > 0 ? ` · ${r.failed} not paid` : ""}</div></div>
            <span className="num">{kwacha(r.total)}</span>
          </Link>
        ))}
      </section>
    </div>
  );
}
