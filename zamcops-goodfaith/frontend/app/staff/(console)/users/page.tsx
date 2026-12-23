"use client";
import { useState } from "react";
import { Alert, Badge, LoadError, Loading, Empty } from "@/components/ui";
import { KV, Pager, SlideOver, Tabs } from "@/components/StaffUi";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useStaff, type Page } from "@/lib/staff";

type Role = { code: string; label: string };
type StaffPage = Role & { group: string; roles: string[] };
type Row = {
  id: number; email: string; name: string; kind: "staff" | "member" | "other"; active: boolean; two_factor: boolean; invited: boolean; roles: Role[]; kept_roles: string[]; closed_pages: string[]; helps_recovery: boolean;
  last_login: string | null; joined: string; member: { id: number; number: string | null; category: string; status: string } | null;
};
type List = Page<Row> & { roles: Role[]; pages_list: StaffPage[]; recovery_helpers: number; counts: { staff: number; member: number; suspended: number } };
type Detail = Row & { history: { at: string; actor: string; action: string; summary: string }[] };

const when = (d: string | null) => (d ? new Date(d).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "Never");

/** Shown once: the person must pass it on privately and change it after signing in. */
function Secret({ email, pw, onDone }: { email: string; pw: string; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="secret-card" role="status">
      <b>Temporary password for {email}</b>
      <code className="num">{pw}</code>
      <div className="row">
        <button className="btn small" onClick={() => navigator.clipboard?.writeText(pw).then(() => setCopied(true))}>{copied ? "Copied" : "Copy"}</button>
        <button className="btn small ghost" onClick={onDone}>Done</button>
      </div>
      <small className="muted">Shown once. Give it to them privately.</small>
    </div>
  );
}

function RolePicks({ all, value, onChange }: { all: Role[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="role-picks">
      {all.map((r) => (
        <label key={r.code} className={value.includes(r.code) ? "on" : ""}>
          <input type="checkbox" checked={value.includes(r.code)} onChange={(e) => onChange(e.target.checked ? [...value, r.code] : value.filter((x) => x !== r.code))} />
          {r.label}
        </label>
      ))}
    </div>
  );
}

/** The pages the chosen roles open, ticked; unticking one closes it for this person. */
function PagePicks({ pages, roles, closed, onChange }: { pages: StaffPage[]; roles: string[]; closed: string[]; onChange: (v: string[]) => void }) {
  const given = pages.filter((p) => p.roles.some((r) => roles.includes(r)));
  if (given.length === 0) return <p className="muted small">Choose a role to see its pages.</p>;
  return (
    <div className="stack">
      {[...new Set(given.map((p) => p.group))].map((g) => (
        <div key={g} role="group" aria-label={g}>
          <p className="muted small">{g}</p>
          <RolePicks all={given.filter((p) => p.group === g)} value={given.filter((p) => !closed.includes(p.code)).map((p) => p.code)}
            onChange={(open) => onChange([...closed.filter((c) => !given.some((p) => p.code === c)), ...given.filter((p) => !open.includes(p.code)).map((p) => p.code)])} />
        </div>
      ))}
    </div>
  );
}

function AddStaff({ roles, pages, onAdded, onClose }: { roles: Role[]; pages: StaffPage[]; onAdded: (email: string, sent: boolean) => void; onClose: () => void }) {
  const [email, setEmail] = useState(""); const [name, setName] = useState(""); const [picked, setPicked] = useState<string[]>([]); const [closed, setClosed] = useState<string[]>([]);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  async function save(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const r = await post<{ user: Row; sent: boolean }>("/staff/users/", { email, name, roles: picked, closed_pages: closed });
      onAdded(r.user.email, r.sent);
    } catch (x) { setErr(x instanceof Error ? x.message : "Could not add."); } finally { setBusy(false); }
  }
  return (
    <SlideOver title="Add staff" eyebrow="Users" onClose={onClose}>
      <form onSubmit={save} className="stack">
        {err && <Alert kind="red">{err}</Alert>}
        <label className="field"><span>Full name</span><input className="input" required value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="field"><span>Work email</span><input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <div className="field"><span>Roles</span><RolePicks all={roles} value={picked} onChange={setPicked} /></div>
        <div className="field"><span>Pages they can open</span><PagePicks pages={pages} roles={picked} closed={closed} onChange={setClosed} /></div>
        <button className="btn" disabled={busy || picked.length === 0}>{busy ? "Sending…" : "Add and send invitation"}</button>
        <p className="muted small">They get an email with a link to choose their own password.</p>
      </form>
    </SlideOver>
  );
}

/** Fixes an officer's name; without one, everybody sees their email address instead. */
function NameForm({ user, onSave }: { user: Row; onSave: (name: string) => void }) {
  const [name, setName] = useState(user.name.includes("@") ? "" : user.name);
  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); onSave(name); }}>
      <label className="field"><span>Full name</span><input className="input" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></label>
      {name.trim() !== user.name && name.trim().length > 1 && <button className="btn">Save name</button>}
    </form>
  );
}

function Panel({ id, roles, pages, meId, onClose, onChanged }: { id: number; roles: Role[]; pages: StaffPage[]; meId: string; onClose: () => void; onChanged: () => void }) {
  const { data: d, error, loading, reload, setData } = useApi<Detail>(`/staff/users/${id}/`);
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const [pw, setPw] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[] | null>(null);
  const [shut, setShut] = useState<string[] | null>(null);
  const act = async (action: string, body?: unknown, confirmText?: string) => {
    if (confirmText && !window.confirm(confirmText)) return;
    setMsg(null);
    try {
      const r = await post<{ user: Row; temporary_password?: string }>(`/staff/users/${id}/${action}/`, body);
      if (r.temporary_password) setPw(r.temporary_password);
      if (d) setData({ ...d, ...r.user });
      setMsg({ kind: "green", text: action === "invite" ? `Invitation sent to ${r.user.email}.` : "Saved." }); setPicked(null); setShut(null); reload(); onChanged();
    } catch (x) { setMsg({ kind: "red", text: x instanceof Error ? x.message : "Could not save." }); }
  };
  const self = d?.email === meId;
  const isSuper = d?.roles.some((r) => r.code === "SUPER_ADMIN");
  const current = picked ?? d?.kept_roles ?? [];
  const closed = shut ?? d?.closed_pages ?? [];
  return (
    <SlideOver title={d?.name ?? "User"} eyebrow={d ? (d.kind === "staff" ? "Staff" : d.kind === "member" ? "Member" : "Account") : "User"} onClose={onClose}>
      {loading ? <Loading /> : error || !d ? <LoadError message={error} retry={reload} /> : (
        <div className="stack">
          {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
          {pw && <Secret email={d.email} pw={pw} onDone={() => setPw(null)} />}
          {d.kind === "staff" && d.active && !d.two_factor && !self && (
            <Alert>
              <div className="stack">
                <span>{d.invited ? "They have not used their invitation yet." : "They have not turned on two-factor yet, so the console is closed to them."} Sending an invitation ends any earlier link or password.</span>
                <div className="row"><button className="btn small" onClick={() => act("invite")}>{d.invited ? "Send the invitation again" : "Send an invitation"}</button></div>
              </div>
            </Alert>
          )}
          {d.kind === "staff" && d.roles.length === 0 && <Alert kind="red">This person has no role, so every page is closed to them. Tick a role below, then press Save access.</Alert>}
          <div className="kv-grid">
            <KV k="Email">{d.email}</KV>
            <KV k="Access">{d.invited ? "Invited" : d.active ? "Active" : "Suspended"}</KV>
            <KV k="Two-factor">{d.two_factor ? "On" : "Off"}</KV>
            <KV k="Last sign-in">{when(d.last_login)}</KV>
            {d.member && <KV k="Member">{d.member.number ?? "No number yet"} · {d.member.category} · {d.member.status}</KV>}
          </div>

          {d.kind === "staff" && <NameForm key={d.name} user={d} onSave={(name) => void act("set_name", { name })} />}

          {d.kind === "staff" && (
            <>
              <h3>Lost passwords</h3>
              <p className="muted small">When an officer loses their password, a senior officer gets a code, checks it is really them, and passes it on.</p>
              {d.roles.some((r) => r.code === "SUPER_ADMIN" || r.code === "GENERAL_MANAGER")
                ? <p className="muted small">{d.two_factor ? "This person gets these codes because of their role." : "This person will get these codes once they turn on two-factor."}</p>
                : <div className="role-picks"><label className={d.helps_recovery ? "on" : ""}><input type="checkbox" checked={d.helps_recovery} onChange={(e) => void act("set_helper", { on: e.target.checked })} />Gets these codes</label></div>}
              {d.helps_recovery && !d.two_factor && <p className="muted small">The codes start once they turn on two-factor.</p>}
            </>
          )}

          {d.kind === "staff" && !self && (
            <>
              <h3>Roles</h3>
              {isSuper && <p className="muted">Super administrator: every page, the service fees and all users. To take this away, tick the role they will have instead.</p>}
              <RolePicks all={roles} value={current} onChange={setPicked} />
              {(!isSuper || current.length > 0) && (
                <>
                  <h3>Pages they can open</h3>
                  <p className="muted small">Untick a page to close it for this person.</p>
                  <PagePicks pages={pages} roles={current} closed={closed} onChange={setShut} />
                  {isSuper ? <div><button className="btn danger" onClick={() => act("revoke_super", { roles: current, closed_pages: closed }, `Remove super administrator from ${d.email}? They keep only the pages ticked here.`)}>Remove super admin</button></div> : (picked || shut) && <button className="btn" onClick={() => act("set_roles", { roles: current, closed_pages: closed })}>Save access</button>}
                </>
              )}
            </>
          )}

          {!self && (
            <>
              <h3>Access</h3>
              <div className="act-grid">
                {d.active
                  ? <button className="btn ghost danger" onClick={() => act("suspend", undefined, `Suspend ${d.email}? They are signed out at once.`)}>⏸ Suspend</button>
                  : <button className="btn" onClick={() => act("restore")}>Restore</button>}
                <button className="btn ghost" onClick={() => act("reset_password", undefined, `Make a new temporary password for ${d.email}?`)}>🔑 New password</button>
                {d.two_factor && <button className="btn ghost" onClick={() => act("reset_2fa", undefined, `Reset two-factor for ${d.email}? They set it up again at next sign-in.`)}>📱 Reset two-factor</button>}
                {d.kind === "staff" && !isSuper && <button className="btn ghost" onClick={() => act("grant_super", undefined, `Make ${d.email} a super administrator? They see every page, the service fees and all users.`)}>★ Make super admin</button>}
              </div>
            </>
          )}
          {self && <p className="muted">This is you. Another super administrator changes your access.</p>}

          {d.history.length > 0 && (
            <>
              <h3>Recent activity</h3>
              <ul className="hist">{d.history.map((h, i) => <li key={i}><b>{h.summary || h.action}</b><small className="muted">{new Date(h.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })} · {h.actor}</small></li>)}</ul>
            </>
          )}
        </div>
      )}
    </SlideOver>
  );
}

export default function Users() {
  const { me } = useStaff();
  const [kind, setKind] = useState("staff"); const [q, setQ] = useState(""); const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null); const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState<{ email: string; sent: boolean } | null>(null);
  const { data, error, loading, reload } = useApi<List>(`/staff/users/?page=${page}&kind=${kind === "suspended" ? "" : kind}${kind === "suspended" ? "&active=0" : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <div className="row"><h1>Users</h1></div>
          <div className="fig num">{data ? data.counts.staff + data.counts.member : "—"}</div>
          <div className="s">{data ? `${data.counts.staff} staff · ${data.counts.member} members${data.counts.suspended ? ` · ${data.counts.suspended} suspended` : ""}` : "accounts"}</div>
          <button className="btn" onClick={() => setAdding(true)}>Add staff</button>
        </div>
        {data && data.recovery_helpers < 2 && <Alert>Only {data.recovery_helpers} officer can confirm someone who loses their password. Open a senior officer below and tick “Gets these codes”, so there are at least 2.</Alert>}
        {added && (added.sent ? <Alert kind="green">Invitation sent to <b>{added.email}</b>. The link works for 3 days.</Alert> : <Alert kind="red"><b>{added.email}</b> was added, but the email could not be sent. Open them below and send the invitation again.</Alert>)}
        <Tabs value={kind} onChange={(v) => { setKind(v); setPage(1); }} items={[["staff", "Staff"], ["member", "Members"], ["", "Everyone"], ["suspended", "Suspended"]]} />
        <div className="search"><input className="input" type="search" placeholder="Search name, email or member number" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
      </section>
      <section className="panel">
        {loading ? <Loading /> : error || !data ? <LoadError message={error} retry={reload} /> : data.results.length === 0 ? (
          <Empty title="No one here">No account fits this filter or search.</Empty>
        ) : (
          <>
            {data.results.map((u) => (
              <button key={u.id} className="entry" onClick={() => setOpen(u.id)}>
                <span className="thumb coin" aria-hidden>{(u.name || u.email).charAt(0).toUpperCase()}</span>
                <span>
                  <b>{u.name}</b>
                  <small>{u.email}{u.member?.number ? ` · ${u.member.number}` : ""}</small>
                  {u.roles.length > 0 && <small className="role-line">{u.roles.map((r) => r.label).join(" · ")}</small>}
                </span>
                {!u.active ? <Badge status="REJECTED" label="Suspended" /> : u.kind === "staff" && u.roles.length === 0 ? <Badge status="REJECTED" label="No role" /> : u.invited ? <Badge status="PENDING" label="Invited" /> : u.kind === "staff" && !u.two_factor ? <Badge status="PENDING" label="No 2FA" /> : <Badge status="VERIFIED" label="Active" />}
              </button>
            ))}
            <Pager page={data.page} pages={data.pages} onPage={setPage} />
          </>
        )}
      </section>
      {adding && data && <AddStaff roles={data.roles} pages={data.pages_list} onClose={() => setAdding(false)} onAdded={(email, sent) => { setAdding(false); setAdded({ email, sent }); setKind("staff"); reload(); }} />}
      {open !== null && data && <Panel id={open} roles={data.roles} pages={data.pages_list} meId={me?.email ?? ""} onClose={() => setOpen(null)} onChanged={reload} />}
    </div>
  );
}
