"use client";
import { IconCheck } from "@/components/icons";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { BackCover, bustCover, Cover } from "@/components/Cover";
import { AskAboutSong } from "@/components/WorkEdit";
import { Declaration } from "@/components/Declaration";
import { NeedsActive } from "@/components/NeedsActive";
import { Alert, Badge, Field, Loading, LoadError } from "@/components/ui";
import { api, ApiError, download, post, upload } from "@/lib/api";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import { lockState } from "@/components/Shell";
import { useSession } from "@/lib/session";
import type { Contribution, Invite, MemberHit, Payment, WorkDetail } from "@/lib/types";

const ROLES: [string, string][] = [["COMPOSER", "Composer (music)"], ["AUTHOR", "Author (lyrics)"], ["COMPOSER_AUTHOR", "Composer and author"], ["ARRANGER", "Arranger"], ["ADAPTER", "Adapter / translator"]];
const KINDS: [string, string][] = [["PUBLISHER_OWNERSHIP", "Publisher ownership"], ["ADMIN_MANDATE", "Publishing administration mandate"], ["COPYRIGHT_OWNERSHIP", "Copyright ownership"]];
const RIGHTS: [string, string][] = [["PERFORMING", "Performing right"], ["MECHANICAL", "Mechanical right"], ["SYNCHRONISATION", "Synchronisation right"], ["PRINT", "Print right"]];
const initial = (n: string) => n.trim().charAt(0).toUpperCase();
const total = (w: WorkDetail) => w.contributions.reduce((a, c) => a + Number(c.share), 0);

function InviteCard({ invite, name }: { invite: Invite; name: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="callout">
      <b>{name} is not a ZAMCOPS member yet.</b>
      <div className="small">Their credit and share are saved. Ask them to register using their full name as on their NRC — they will then see this work and can claim their share. Without registering they cannot collect royalties.</div>
      <div className="row">
        <a className="btn small copper" href={invite.whatsapp} target="_blank" rel="noopener noreferrer">Send on WhatsApp</a>
        <button type="button" className="btn small ghost" onClick={() => navigator.clipboard.writeText(invite.message).then(() => setCopied(true))}>{copied ? "Copied" : "Copy message"}</button>
      </div>
    </div>
  );
}

function Person({ c, editable, onRemove, mine }: { c: Contribution; editable: boolean; onRemove: () => void; mine: boolean }) {
  const [open, setOpen] = useState(false);
  const share = Number(c.share);
  return (
    <div>
      <div className="person">
        <div className={`avatar ${c.is_member ? "" : "nm"}`} aria-hidden>{initial(c.name)}</div>
        <div className="min-w-0">
          <b>{c.name}{mine && " (you)"}</b>
          <div className="small muted">{c.role_label}</div>
          <div className="row gap-1.5">
            {c.is_member ? <Badge status="VERIFIED" label="ZAMCOPS member" /> : <Badge status="PENDING" label={c.on_register ? "On the ZAMCOPS register" : "Not a member yet"} />}
            {!mine && c.is_member && <Badge status={c.confirmation === "CONFIRMED" ? "VERIFIED" : c.confirmation === "DISPUTED" ? "REJECTED" : "PENDING"} label={c.confirmation_label} />}
          </div>
          <div className="bar"><i style={{ width: `${Math.min(share, 100)}%` }} /></div>
        </div>
        <div>
          <div className="share-big num">{share}%</div>
          {editable && !mine && <button type="button" className="btn small danger" onClick={onRemove}>Remove</button>}
        </div>
      </div>
      {c.dispute_note && <Alert kind="red"><b>{c.name} disputes this:</b> {c.dispute_note}</Alert>}
      {c.invite && (
        <div className="indent">
          <button type="button" className="btn small ghost" onClick={() => setOpen(!open)}>{open ? "Hide invite" : "Invite them to register"}</button>
          {open && <InviteCard invite={c.invite} name={c.name} />}
        </div>
      )}
    </div>
  );
}

function CoWriters({ w, setW, say }: { w: WorkDetail; setW: (w: WorkDetail) => void; say: (k: "" | "red" | "green", t: string) => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<MemberHit[] | null>(null);
  const [kind, setKind] = useState("");
  const [picked, setPicked] = useState<MemberHit | null>(null);
  const [manual, setManual] = useState(false);
  const [name, setName] = useState("");
  const [role, setRole] = useState("AUTHOR");
  const [pct, setPct] = useState("");
  const [advice, setAdvice] = useState<{ invite: Invite; name: string } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const me = w.contributions.find((c) => c.party_id === w.me_party_id);
  const [myRole, setMyRole] = useState(me?.role ?? "COMPOSER");
  const [myPct, setMyPct] = useState(me && Number(me.share) ? String(Number(me.share)) : "");

  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    if (q.trim().length < 3) { timer.current = setTimeout(() => setHits(null), 0); return; }
    timer.current = setTimeout(async () => {
      try {
        const r = await api<{ results: MemberHit[]; kind: string }>(`/members/search/?register=1&q=${encodeURIComponent(q.trim())}`);
        setHits(r.results); setKind(r.kind);
      } catch (e) { say("red", e instanceof Error ? e.message : "Search failed."); }
    }, 350);
    return () => { if (timer.current) clearTimeout(timer.current); };
  }, [q, say]);

  const save = async (body: Record<string, unknown>, label: string) => {
    try {
      const r = await post<WorkDetail>(`/works/${w.id}/collaborators/`, body);
      setW(r);
      return r;
    } catch (e) { say("red", e instanceof ApiError || e instanceof Error ? e.message : `Could not add ${label}.`); }
  };
  const saveMe = async () => { if (await save({ party_id: w.me_party_id, role: myRole, percentage: myPct }, "your share")) say("green", "Your share is saved."); };
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    const body = picked ? { ...(picked.register_id ? { register_id: picked.register_id } : { party_id: picked.party_id }), role, percentage: pct } : { name, role, percentage: pct };
    const who = picked?.name ?? name;
    const r = await save(body, who);
    if (r) {
      setAdvice(r.advice ? { invite: r.advice, name: who } : null);
      say("green", picked && !picked.register_id ? `${who} added. They will be asked to confirm once you submit.` : `${who} added.`);
      setPicked(null); setManual(false); setName(""); setPct(""); setQ(""); setHits(null);
    }
  };
  const sum = total(w);

  return (
    <>
      <section className="card gap">
        <h2>Who worked on it?</h2>
        <p className="muted small under">Everyone who wrote it, and their share.</p>

        <div className="person me-row">
          <div className="avatar" aria-hidden>{initial(w.contributions.find((c) => c.party_id === w.me_party_id)?.name ?? "Y")}</div>
          <div>
            <b>You</b>
            <div className="row flex-nowrap">
              <select className="input flex-1 min-w-0" aria-label="Your role" value={myRole} onChange={(e) => setMyRole(e.target.value)}>{ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              <input className="input w-21" inputMode="decimal" aria-label="Your share (%)" placeholder="%" value={myPct} onChange={(e) => setMyPct(e.target.value)} />
            </div>
            <button type="button" className="btn small copper" onClick={saveMe} disabled={!myPct}>Save my share</button>
          </div>
        </div>

        {w.contributions.filter((c) => c.party_id !== w.me_party_id).map((c) => (
          <Person key={c.id} c={c} mine={false} editable={w.editable} onRemove={() => api<WorkDetail>(`/works/${w.id}/collaborators/${c.id}/`, { method: "DELETE" }).then(setW).catch((e) => say("red", e.message))} />
        ))}

        <div className="field">
          <div className="row spread"><span className="small muted">Shares add up to</span><b className="num" data-ok={Math.abs(sum - 100) < 0.005}>{sum}% {Math.abs(sum - 100) < 0.005 ? "" : "of 100%"}</b></div>
          <div className={`bar ${Math.abs(sum - 100) < 0.005 ? "full" : ""}`}><i style={{ width: `${Math.min(sum, 100)}%` }} /></div>
        </div>
      </section>

      <section className="card">
        <h2>Add a co-writer</h2>
        {!manual && !picked && (
          <>
            <Field label="Search by stage name, full name or NRC number" htmlFor="srch" hint="Type at least 3 letters, or an NRC like 123456/10/1">
              <input id="srch" className="input" type="search" autoComplete="off" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Mumba Chanda  or  445566/10/1" />
            </Field>
            {hits && hits.length > 0 && hits.map((h) => (
              <button key={h.register_id ?? h.party_id} type="button" className="pick" onClick={() => { setPicked(h); setRole(h.category === "COMPOSER" ? "COMPOSER" : "AUTHOR"); }}>
                <div className="avatar">{initial(h.name)}</div>
                <div><b>{h.name}</b>{h.stage_name && <span className="muted"> · {h.stage_name}</span>}<div className="small muted">{[h.category_label, h.member_number].filter(Boolean).join(", ")}</div></div>
                {!h.register_id && <span className="badge green">Member</span>}
              </button>
            ))}
            {hits && hits.length === 0 && (
              <Alert>{kind === "nrc" ? "No member has that NRC number." : "No member found with that name."} If they are not registered yet, add them by name — they will get a share waiting for them once they join.</Alert>
            )}
            <button type="button" className="btn ghost small" onClick={() => { setManual(true); setName(q.trim() && !/^\d/.test(q.trim()) ? q.trim() : ""); }}>They are not a member — add by name</button>
          </>
        )}
        {(picked || manual) && (
          <form onSubmit={add}>
            {picked ? (
              <div className="pick chosen" aria-pressed="true"><div className="avatar">{initial(picked.name)}</div><div><b>{picked.name}</b><div className="small muted">{[picked.category_label, picked.member_number].filter(Boolean).join(", ")}</div></div><button type="button" className="btn small ghost" onClick={() => setPicked(null)}>Change</button></div>
            ) : (
              <Field label="Full name" htmlFor="mn" hint="As it appears on their NRC"><input id="mn" className="input" required value={name} onChange={(e) => setName(e.target.value)} /></Field>
            )}
            <div className="grid g2">
              <Field label="What did they do?" htmlFor="mr"><select id="mr" className="input" value={role} onChange={(e) => setRole(e.target.value)}>{ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
              <Field label="Their share (%)" htmlFor="mp"><input id="mp" className="input" required inputMode="decimal" value={pct} onChange={(e) => setPct(e.target.value)} placeholder="e.g. 40" /></Field>
            </div>
            <div className="row"><button className="btn" disabled={!pct || (!picked && name.trim().length < 3)}>Add to this work</button><button type="button" className="btn ghost" onClick={() => { setPicked(null); setManual(false); }}>Cancel</button></div>
          </form>
        )}
        {advice && <InviteCard invite={advice.invite} name={advice.name} />}
      </section>

      {w.me_party_id && <Publisher w={w} setW={setW} say={say} />}
    </>
  );
}

/** Publishers (and anyone with a publishing deal) can record publisher ownership or an administration mandate. Optional. */
function Publisher({ w, setW, say }: { w: WorkDetail; setW: (w: WorkDetail) => void; say: (k: "" | "red" | "green", t: string) => void }) {
  const { member } = useSession();
  const [k, setK] = useState({ holder: "", kind: "PUBLISHER_OWNERSHIP", rights_category: "PERFORMING", percentage: "", territory: "WORLD" });
  const extra = w.claims.filter((c) => c.current && c.kind !== "COPYRIGHT_OWNERSHIP");
  return (
    <details className="card" open={member?.category === "PUBLISHER" || extra.length > 0}>
      <summary>Publisher or administrator? (optional)</summary>
      <p className="muted small">Only if a publisher owns part.</p>
      {extra.map((x) => <div key={x.id} className="row spread lined"><span><b>{x.holder}</b> · {x.kind_label} · {x.percentage}% · {x.rights_category.toLowerCase()}</span>{x.verification !== "VERIFIED" && <button type="button" className="btn small danger" onClick={() => api<WorkDetail>(`/works/${w.id}/claims/${x.id}/`, { method: "DELETE" }).then(setW).catch((e) => say("red", e.message))}>Remove</button>}</div>)}
      <form onSubmit={(e) => { e.preventDefault(); post<WorkDetail>(`/works/${w.id}/claims/`, k).then(() => api<WorkDetail>(`/works/${w.id}/`)).then((r) => { setW(r); setK({ ...k, holder: "", percentage: "" }); }).catch((x) => say("red", x.message)); }}>
        <div className="grid g3">
          <Field label="Publisher / holder" htmlFor="kh"><input id="kh" className="input" required value={k.holder} onChange={(e) => setK({ ...k, holder: e.target.value })} /></Field>
          <Field label="Kind" htmlFor="kk"><select id="kk" className="input" value={k.kind} onChange={(e) => setK({ ...k, kind: e.target.value })}>{KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <Field label="Right" htmlFor="kr"><select id="kr" className="input" value={k.rights_category} onChange={(e) => setK({ ...k, rights_category: e.target.value })}>{RIGHTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <Field label="Share (%)" htmlFor="kp"><input id="kp" className="input" inputMode="decimal" required value={k.percentage} onChange={(e) => setK({ ...k, percentage: e.target.value })} /></Field>
          <Field label="Territory" htmlFor="kt"><input id="kt" className="input" value={k.territory} onChange={(e) => setK({ ...k, territory: e.target.value })} /></Field>
        </div>
        <button className="btn ghost small">Add</button>
      </form>
    </details>
  );
}

function YouTube({ w, setW, say }: { w: WorkDetail; setW: (w: WorkDetail) => void; say: (k: "" | "red" | "green", t: string) => void }) {
  const [url, setUrl] = useState(w.youtube_url ?? "");
  const save = (v: string) => post<WorkDetail>(`/works/${w.id}/youtube/`, { youtube_url: v }).then((r) => { setW(r); setUrl(r.youtube_url); say("green", v ? "YouTube link saved." : "Link removed."); }).catch((x) => say("red", x.message));
  return (
    <section className="card yt-card">
      <h2>YouTube</h2>
      {w.youtube_url && <a className="btn ghost" href={w.youtube_url} target="_blank" rel="noopener noreferrer">Play song</a>}
      {w.status !== "APPROVED" && (
        <form className="row" onSubmit={(e) => { e.preventDefault(); save(url.trim()); }}>
          <input className="input flex-1 min-w-0" type="url" inputMode="url" aria-label="YouTube link" placeholder="Paste YouTube link" value={url} onChange={(e) => setUrl(e.target.value)} />
          <button className="btn">Save</button>
          {w.youtube_url && <button type="button" className="btn ghost" onClick={() => save("")}>Remove</button>}
        </form>
      )}
    </section>
  );
}

/** Released recordings of this song, each with its ISRC. Can be added at any time: releases often come after registration. */
function Recordings({ w, setW, say }: { w: WorkDetail; setW: (w: WorkDetail) => void; say: (k: "" | "red" | "green", t: string) => void }) {
  const { member } = useSession();
  const ended = !!member && lockState(member) === "expired";
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ isrc: "", performer: "", release_year: "", label: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    try { setW(await post<WorkDetail>(`/works/${w.id}/isrc/`, f)); setF({ isrc: "", performer: "", release_year: "", label: "" }); setOpen(false); say("green", "Recording added."); }
    catch (x) { say("red", x instanceof Error ? x.message : "Could not add."); }
  };
  const remove = (rid: number) => post<WorkDetail>(`/works/${w.id}/isrc/${rid}/remove/`).then(setW).catch((x) => say("red", x.message));
  return (
    <section className="card gap">
      <h2>Recordings</h2>
      {w.isrc_recordings.length === 0 && !open && <p className="muted small">Released it? Add the ISRC from your distributor.</p>}
      {w.isrc_recordings.map((r) => (
        <div key={r.id} className="rec-row">
          <span><b className="num">{r.isrc_display}</b><small className="muted">{r.performer}{r.release_year ? ` · ${r.release_year}` : ""}{r.label ? ` · ${r.label}` : ""}</small></span>
          {!ended && <button type="button" className="btn small ghost" onClick={() => remove(r.id)} aria-label={`Remove ${r.isrc_display}`}>Remove</button>}
        </div>
      ))}
      {open ? (
        <form onSubmit={add} className="stack above">
          <label className="field"><span>ISRC</span><input className="input num" required placeholder="ZM-A01-25-00001" value={f.isrc} onChange={set("isrc")} autoCapitalize="characters" /></label>
          <label className="field"><span>Performed by</span><input className="input" required value={f.performer} onChange={set("performer")} /></label>
          <div className="row">
            <label className="field flex-1 min-w-0"><span>Year</span><input className="input" inputMode="numeric" placeholder="2025" value={f.release_year} onChange={set("release_year")} /></label>
            <label className="field flex-2 min-w-0"><span>Label</span><input className="input" placeholder="Optional" value={f.label} onChange={set("label")} /></label>
          </div>
          <div className="row"><button className="btn">Add recording</button><button type="button" className="btn ghost" onClick={() => setOpen(false)}>Cancel</button></div>
        </form>
      ) : !ended && <button type="button" className="btn small ghost" onClick={() => setOpen(true)}>Add recording</button>}
    </section>
  );
}

function Cases({ w }: { w: WorkDetail }) {
  if (!w.disputes.length) return w.status === "DRAFT" ? null : <p className="small muted">Is a share wrong? <Link className="text-link" href={`/disputes?song=${w.id}`}>Open a dispute</Link></p>;
  return (
    <section className="card gap">
      <h2>Disputes</h2>
      {w.disputes.map((d) => (
        <Link key={d.id} href={`/disputes?case=${d.id}`} className="rec-row">
          <span><b className="num">{d.reference}</b><small className="muted">{d.status === "OPEN" || d.status === "UNDER_REVIEW" ? `Decision due ${new Date(d.deadline).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}` : d.status_label}</small></span>
          <Badge status={d.status === "RESOLVED" ? "VERIFIED" : d.status === "WITHDRAWN" ? "CANCELLED" : "DISPUTED"} label={d.status_label} />
        </Link>
      ))}
    </section>
  );
}

function Receipt({ w, setW, say }: { w: WorkDetail; setW: (w: WorkDetail) => void; say: (k: "" | "red" | "green", t: string) => void }) {
  const up = (path: string, extra: Record<string, string>, ok: string) => async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]; e.target.value = "";
    if (!f) return;
    const fd = new FormData(); Object.entries(extra).forEach(([a, b]) => fd.set(a, b)); fd.set("file", f);
    try { await upload(path, fd); setW(await api<WorkDetail>(`/works/${w.id}/`)); say("green", ok); } catch (x) { say("red", x instanceof Error ? x.message : "Upload failed."); }
  };
  const side = (which: "front" | "back") => async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]; e.target.value = "";
    if (!f) return;
    const fd = new FormData(); fd.set("file", f); fd.set("side", which);
    try { const r = await upload<WorkDetail>(`/works/${w.id}/artwork/`, fd); bustCover(w.id); setW(r); say("green", `${which === "front" ? "Front" : "Back"} cover added.`); } catch (x) { say("red", x instanceof Error ? x.message : "Upload failed."); }
  };
  if (w.album) {
    return (
      <>
        <YouTube w={w} setW={setW} say={say} />
        <section className="card">
          <h2>Cover</h2>
          <p className="muted">On <b>{w.album.title}</b>.</p>
          <Link className="btn" href={`/albums/${w.album.id}`}>Open the release</Link>
        </section>
      </>
    );
  }
  return (
    <>
      <section className="card gap">
        <h2>Covers</h2>
        <p className="muted small under">Your real release covers.{w.needs_cover ? " The front is needed, the back is optional." : ""}</p>
        <div className="grid g2">
          {(["front", "back"] as const).map((which) => {
            const has = which === "front" ? w.has_artwork : w.has_artwork_back;
            return (
              <label key={which} className={`upload-drop ${has ? "ok" : ""} tall`}>
                {has ? <div className="w-full max-w-45">{which === "front" ? <Cover workId={w.id} title={w.title} has /> : <BackCover workId={w.id} has />}</div> : null}
                <b>{has ? `${which} cover added` : `Tap to add the ${which} cover`}</b>
                <span className="small muted">{has ? "Tap to replace" : "JPG, PNG or WebP"}</span>
                <input type="file" hidden accept="image/jpeg,image/png,image/webp" onChange={side(which)} />
              </label>
            );
          })}
        </div>
      </section>
      <YouTube w={w} setW={setW} say={say} />
      <Recordings w={w} setW={setW} say={say} />
      <section className="card gap">
        <h2>Studio receipt</h2>
        <p className="muted small under">Optional. It helps if anyone ever questions the song.</p>
        <label className={`upload-drop ${w.studio_receipt ? "ok" : ""}`}>
          <b>{w.studio_receipt ? "Studio receipt attached" : "Tap to add your studio receipt"}</b>
          <span className="small muted">{w.studio_receipt ? "Tap to add another page" : "PDF, JPG or PNG"}</span>
          <input type="file" hidden accept=".pdf,.jpg,.jpeg,.png" onChange={up(`/works/${w.id}/documents/`, { doc_type: "STUDIO_RECEIPT" }, "Studio receipt added.")} />
        </label>
      </section>
      <details className="card">
        <summary>Anything else? (optional)</summary>
        <div className="row above">
          <label className="btn ghost small">Add lyric sheet<input type="file" hidden accept=".pdf,.jpg,.jpeg,.png,.doc,.docx" onChange={up(`/works/${w.id}/documents/`, { doc_type: "LYRICS" }, "Lyric sheet added.")} /></label>
          <label className="btn ghost small">Add a recording<input type="file" hidden accept="audio/*,.mp3,.wav,.m4a" onChange={up(`/works/${w.id}/recordings/`, {}, "Recording added.")} /></label>
        </div>
        {w.documents.filter((d) => d.doc_type !== "STUDIO_RECEIPT").length + w.recordings.length > 0 && <p className="small muted">Attached: {[...w.documents.filter((d) => d.doc_type !== "STUDIO_RECEIPT").map((d) => d.doc_type.toLowerCase()), ...w.recordings.map(() => "recording")].join(", ")}</p>}
      </details>
    </>
  );
}

function Review({ w, ok }: { w: WorkDetail; ok: { shares: boolean } }) {
  const sum = total(w);
  const items: [boolean, string][] = [
    [w.contributions.length > 0, "At least one writer is listed"],
    [ok.shares, `Shares add up to 100% (now ${sum}%)`],
    ...(w.needs_cover ? [[w.has_artwork, "Front cover added"] as [boolean, string]] : []),
  ];
  return (
    <section className="card">
      <h2>Check and submit</h2>
      <ul className="checklist">{items.map(([done, t]) => <li key={t}><span className={`tick ${done ? "ok" : ""}`}>{done ? <IconCheck /> : "!"}</span><span>{t}</span></li>)}</ul>
      <div>
        {w.contributions.map((c) => <div key={c.id} className="row spread lined"><span><b>{c.name}</b> <span className="muted small">{c.role_label}</span></span><b className="num">{Number(c.share)}%</b></div>)}
      </div>
      {w.contributions.some((c) => !c.is_member && !c.on_register) && <Alert>Some co-writers are not members yet. You can submit now; they can join and claim their share later.</Alert>}
    </section>
  );
}

function Body({ id }: { id: string }) {
  const router = useRouter();
  const sp = useSearchParams();
  const { data: w, error, loading, reload, setData } = useApi<WorkDetail>(`/works/${id}/`);
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  const { member } = useSession();
  const ended = !!member && lockState(member) === "expired";
  const [iswc, setIswc] = useState("");
  const [declared, setDeclared] = useState(false);
  const say = (kind: "" | "red" | "green", text: string) => setMsg({ kind, text });
  if (loading) return <Loading />;
  if (error || !w) return <LoadError message={error || "Work not found."} retry={reload} />;
  const setW = (x: WorkDetail) => setData(x);
  const step = Math.min(4, Math.max(2, Number(sp.get("step") ?? 2)));
  const go = (n: number) => router.replace(`/works/${id}?step=${n}`, { scroll: true });
  const sum = total(w);
  const shares = Math.abs(sum - 100) < 0.005;
  const canSubmit = w.contributions.length > 0 && shares && (!!w.album ? !!w.album.submitted : true) && (!w.needs_cover || w.has_artwork);

  const next = () => {
    if (step === 2 && !shares) {
      say("red", sum === 0 ? "Enter your share and tap Save my share. If you wrote it alone, that is 100." : `The shares add up to ${sum}%. They must add up to 100% before you go on.`);
      window.scrollTo({ top: 0 });
      return;
    }
    go(step + 1);
  };

  async function submit() {
    try {
      const r = await post<WorkDetail | { payment: Payment }>(`/works/${id}/submit/`, { declared });
      if ("payment" in r) return await startPayment(r.payment.reference);
      setW(r); say("green", "Submitted. ZAMCOPS will review this work.");
    } catch (e) { say("red", e instanceof Error ? e.message : "Could not submit."); }
  }
  async function cover(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0]; e.target.value = "";
    if (!f) return;
    const fd = new FormData(); fd.set("file", f);
    try { const r = await upload<WorkDetail>(`/works/${id}/artwork/`, fd); bustCover(w!.id); setW(r); } catch (x) { say("red", x instanceof Error ? x.message : "Upload failed."); }
  }
  const head = (
    <div className="top work">
      <div><Cover workId={w.id} title={w.title} has={w.has_artwork} /></div>
      <div className="min-w-0">
        <div className="row"><b className="num">{w.reference}</b></div>
        <h1 className="fig mn">{w.title}</h1>
        <div className="tools above">
          <Badge status={w.status} label={w.status_label} />
          {w.status === "APPROVED" && <button type="button" className="btn small" onClick={() => download(`/works/${w.id}/clearance.pdf`, `ZAMCOPS-clearance-${w.reference}.pdf`).catch((e) => say("red", e.message))}>Download clearance letter</button>}
          {w.editable && !w.album && <label className="small text-link">{w.has_artwork ? "Change cover" : "Add cover"}<input type="file" hidden accept="image/jpeg,image/png,image/webp" onChange={cover} /></label>}
        </div>
      </div>
    </div>
  );

  if (!w.editable) {
    return (
      <div className="page">
        <section className="panel">
        {head}
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        {w.status === "SUBMITTED" && <Alert>ZAMCOPS is reviewing this work. {w.contributions.some((c) => c.is_member && c.party_id !== w.me_party_id && c.confirmation === "PENDING") && "Some co-writers have not confirmed their credit yet."}</Alert>}
        {w.duplicate_flag && <Alert>This title looks similar to another registered work. ZAMCOPS will check before approving.</Alert>}
        </section>
        <section className="panel">
        <section className="card gap">
          <h2>Writers and shares</h2>
          {w.contributions.map((c) => <Person key={c.id} c={c} mine={c.party_id === w.me_party_id} editable={false} onRemove={() => {}} />)}
          <div className="row spread small muted"><span>Ownership</span><Badge status={w.ownership.status} label={w.ownership.status} /></div>
        </section>
        <Cases w={w} />
        <Recordings w={w} setW={setW} say={say} />
        {w.status === "APPROVED" && (
          <section className="card">
            <h2>ISWC</h2>
            {w.iswc?.iswc ? <p className="serif num figure">{w.iswc.iswc}</p> : <p className="muted">{w.iswc ? w.iswc.state_label : "No ISWC recorded for this work."}</p>}
            {!w.iswc?.iswc && !ended && (
              <div className="row above">
                <input className="input max-w-65" placeholder="T-034.524.680-1" aria-label="Existing ISWC" value={iswc} onChange={(e) => setIswc(e.target.value)} />
                <button className="btn ghost" onClick={() => post<WorkDetail>(`/works/${id}/iswc/`, { action: "declare", iswc }).then((r) => { setW(r); say("green", "ISWC recorded."); }).catch((e) => say("red", e.message))}>I already have an ISWC</button>
                {w.iswc?.state !== "PENDING" && <button className="btn ghost" onClick={() => post<WorkDetail>(`/works/${id}/iswc/`, { action: "request" }).then((r) => { setW(r); say("green", "ISWC request sent to ZAMCOPS."); }).catch((e) => say("red", e.message))}>Request one</button>}
              </div>
            )}
            <p className="muted small">Only official numbers.</p>
          </section>
        )}
        </section>
        {w.status !== "SUBMITTED" && <AskAboutSong id={w.id} />}
      </div>
    );
  }

  const steps = ["The work", "Co-writers", "Cover", "Submit"];
  return (
    <div className="page">
      <section className="panel">
        {head}
        <ol className="stepper" aria-label="Progress">
          {steps.map((t, i) => <li key={t} className={i + 1 < step ? "done" : i + 1 === step ? "now" : ""}><b>{i + 1}</b><span>{t}</span></li>)}
        </ol>
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
        {w.status === "REJECTED" && <Alert kind="red"><b>Changes needed.</b> {w.rejection_reason || "ZAMCOPS asked for changes."} Fix and submit again.</Alert>}
        {w.duplicate_flag && <Alert>This title looks similar to another registered work. ZAMCOPS will check before approving.</Alert>}
      </section>

      <section className="panel">
        {step === 2 && <CoWriters w={w} setW={setW} say={say} />}
        {step === 3 && <Receipt w={w} setW={setW} say={say} />}
        {step === 4 && <Review w={w} ok={{ shares }} />}
        {step === 4 && !(w.album && !w.album.submitted) && <Declaration checked={declared} onChange={setDeclared} />}

        <div className="actionbar">
          <button className="btn ghost" onClick={() => (step === 2 ? router.push("/works") : go(step - 1))}>{step === 2 ? "Save for later" : "Back"}</button>
          {step < 4 ? <button className="btn" onClick={next}>Next</button> : <button className="btn copper" disabled={!canSubmit || !declared} onClick={submit}>{w.album && !w.album.submitted ? "Submit the album instead" : Number(w.fee) > 0 ? `Pay ${kwacha(w.fee)} and submit` : "Submit work"}</button>}
        </div>
        <div className="actionspace" aria-hidden />
      </section>
    </div>
  );
}

export default function WorkPage() {
  const { id } = useParams<{ id: string }>();
  return <NeedsActive><Suspense fallback={<Loading />}><Body id={id} /></Suspense></NeedsActive>;
}
