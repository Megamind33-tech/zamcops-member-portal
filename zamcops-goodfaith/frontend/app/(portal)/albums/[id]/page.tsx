"use client";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { PrivateImage } from "@/components/Cover";
import { Declaration } from "@/components/Declaration";
import { Helpers } from "@/components/Helpers";
import { NeedsActive } from "@/components/NeedsActive";
import { count, MB, meRow, message, PICTURE, SOUND, startWriters, Stepper, titles, toRows, WriterEditor, writersBody, writersTodo, type Writers } from "@/components/Release";
import { SlideOver } from "@/components/StaffUi";
import { Alert, Badge, Field, Loading, LoadError } from "@/components/ui";
import { download, post, upload } from "@/lib/api";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import type { AlbumDetail, Payment, ReleaseWriter } from "@/lib/types";

type Say = (kind: "" | "red" | "green", text: string) => void;
type Props = { a: AlbumDetail; setA: (a: AlbumDetail) => void; say: Say; go: (step: number) => void };
const names = (w: ReleaseWriter[]) => (w.length ? w.map((x) => `${x.me ? "You" : x.name} ${Number(x.share)}%`).join(", ") : "No writers yet");
const alike = (a: AlbumDetail) => new Set(a.tracks.filter((t) => t.status === "DRAFT").map((t) => JSON.stringify(t.writers.map((w) => [w.party_id, w.role, w.share]).sort()))).size < 2;

/** One recording for one song. */
function Recording({ a, track, setA, say }: { a: AlbumDetail; track: AlbumDetail["tracks"][number]; setA: Props["setA"]; say: Say }) {
  const [busy, setBusy] = useState(false);
  const send = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]; e.target.value = "";
    if (!file) return;
    if (file.size > 40 * MB) return say("red", `${file.name} is larger than 40 MB. Save it as an MP3, or paste a folder link instead.`);
    setBusy(true);
    const fd = new FormData(); fd.set("file", file);
    try { setA(await upload<AlbumDetail>(`/albums/${a.id}/songs/${track.id}/audio/`, fd)); say("green", `Recording of ${track.title} added.`); } catch (x) { say("red", message(x)); } finally { setBusy(false); }
  };
  return <label className="btn small ghost">{busy ? "Sending…" : track.has_audio ? "Replace recording" : "Add recording"}<input type="file" hidden disabled={busy} accept={SOUND} aria-label={`Recording of ${track.title}`} onChange={send} /></label>;
}

function Folder({ a, setA, say }: Omit<Props, "go">) {
  const [v, setV] = useState(a.audio_url);
  const save = (e: React.FormEvent) => { e.preventDefault(); post<AlbumDetail>(`/albums/${a.id}/details/`, { audio_url: v }).then((r) => { setA(r); setV(r.audio_url); say("green", v.trim() ? "Folder link saved." : "Folder link removed."); }).catch((x) => say("red", message(x))); };
  return (
    <form className="field" onSubmit={save}>
      <label htmlFor="fo">Folder link with the recordings</label>
      <div className="proof-link"><input id="fo" className="input" inputMode="url" autoComplete="off" placeholder="Google Drive or Dropbox" value={v} onChange={(e) => setV(e.target.value)} /><button className="btn ghost" disabled={v.trim() === a.audio_url}>Save</button></div>
      <span className="hint">Set it so that anyone with the link can open it.</span>
    </form>
  );
}

function Songs({ a, setA, say, go }: Props) {
  const first = !a.submitted;
  const drafts = a.tracks.filter((t) => t.status === "DRAFT");
  const [f, setF] = useState({ title: a.title, artist: a.artist, release_url: a.release_url });
  const [rows, setRows] = useState(() => drafts.map((t) => ({ id: t.id, title: t.title })));
  const [more, setMore] = useState(""); const [busy, setBusy] = useState(false); const [ver, setVer] = useState(0);
  const cover = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]; e.target.value = "";
    if (!file) return;
    const fd = new FormData(); fd.set("file", file);
    try { setA(await upload<AlbumDetail>(`/albums/${a.id}/artwork/`, fd)); setVer(ver + 1); say("green", "Cover added."); } catch (x) { say("red", message(x)); }
  };
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true);
    try {
      if (first) await post(`/albums/${a.id}/details/`, f);
      const r = await post<AlbumDetail>(`/albums/${a.id}/songs/`, { songs: [...rows, ...titles(more).map((title) => ({ title }))] });
      setA(r); setMore(""); setRows(r.tracks.filter((t) => t.status === "DRAFT").map((t) => ({ id: t.id, title: t.title })));
      const recordings = r.missing.filter((m) => m.startsWith("the recording"));
      if (!r.has_artwork || recordings.length) { say("red", `Still needed: ${[!r.has_artwork && "the front cover", recordings.length && "a link, a folder link or the recordings"].filter(Boolean).join(", and ")}.`); window.scrollTo({ top: 0 }); } else go(2);
    } catch (x) { say("red", message(x)); window.scrollTo({ top: 0 }); } finally { setBusy(false); }
  };
  return (
    <section className="panel">
      {!first && <Alert>ZAMCOPS found {count(a.songs_counted ?? 0)} on this release and you sent {a.track_count - drafts.length}. Add the ones that are missing. If they take you past the songs you paid for, you pay only the difference.</Alert>}
      <form id="songs" className="stack" onSubmit={save}>
        {first && (
          <>
            <div className="grid g2">
              <Field label="Title of the single or album" htmlFor="ti"><input id="ti" className="input" required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
              <Field label="Artist or group name" htmlFor="ar"><input id="ar" className="input" value={f.artist} onChange={(e) => setF({ ...f, artist: e.target.value })} /></Field>
            </div>
            <Field label="Link where it is out" htmlFor="ln" hint="Leave it empty if it is not online yet."><input id="ln" className="input" inputMode="url" autoComplete="off" value={f.release_url} onChange={(e) => setF({ ...f, release_url: e.target.value })} /></Field>
            <div className="cover-pick">
              {a.has_artwork ? <div className="cover"><PrivateImage path={`/api/zam/albums/${a.id}/artwork/?v=${ver}`} alt="Front cover" /></div> : <div className="cover blank"><span className="cover-none">Front cover</span></div>}
              <div><p className="small muted">{a.has_artwork ? "Your front cover." : "The front cover people see. A photo of it is fine."}</p><label className="btn ghost above">{a.has_artwork ? "Change cover" : "Add the front cover"}<input type="file" hidden accept={PICTURE} onChange={cover} /></label></div>
            </div>
          </>
        )}
        {rows.length > 0 && (
          <fieldset className="stack">
            <legend>{first ? "Songs" : "Songs you are adding"}</legend>
            {rows.map((r, i) => {
              const t = a.tracks.find((x) => x.id === r.id);
              return (
                <div key={r.id} className="song-row">
                  <input className="input" aria-label={`Title of song ${i + 1}`} value={r.title} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} />
                  <button type="button" className="btn small ghost" aria-label={`Remove ${r.title}`} onClick={() => setRows(rows.filter((_, j) => j !== i))}>Remove</button>
                  {!f.release_url.trim() && !a.audio_url && t && <Recording a={a} track={t} setA={setA} say={say} />}
                </div>
              );
            })}
          </fieldset>
        )}
        <Field label={rows.length ? "Add more songs, one on each line" : "Songs, one on each line"} htmlFor="so" hint={titles(more).length ? count(titles(more).length) : undefined}><textarea id="so" className="input" rows={first ? 3 : Math.min(a.songs_missing + 1, 12)} value={more} onChange={(e) => setMore(e.target.value)} /></Field>
      </form>
      {!f.release_url.trim() && <Folder a={a} setA={setA} say={say} />}
      <Bar back={<Link className="btn ghost" href="/albums">Save for later</Link>}><button className="btn" form="songs" disabled={busy || !f.title.trim() || rows.some((r) => !r.title.trim()) || !(rows.length + titles(more).length)}>{busy ? "Saving…" : "Next: who wrote it"}</button></Bar>
    </section>
  );
}

const Bar = ({ back, children }: { back: React.ReactNode; children: React.ReactNode }) => <><div className="actionbar">{back}{children}</div><div className="actionspace" aria-hidden /></>;

function Who({ a, setA, say, go }: Props) {
  const drafts = a.tracks.filter((t) => t.status === "DRAFT");
  const saved = drafts.find((t) => t.writers.length)?.writers ?? [];
  const wasAlone = saved.length === 1 && saved[0].me;
  const [alone, setAlone] = useState<boolean | null>(a.me.publisher ? false : wasAlone ? true : saved.length ? false : null);
  const [w, setW] = useState<Writers>(() => startWriters(saved.length && !wasAlone ? toRows(saved) : a.me.publisher ? [] : [meRow(a.me)]));
  const [tried, setTried] = useState(false); const [busy, setBusy] = useState(false);
  const it = drafts.length === 1 ? "it" : "them";
  const todo = alone === null ? "Choose one of the two." : alone ? "" : writersTodo(w);
  const save = async () => {
    setTried(true);
    if (todo) return;
    setBusy(true);
    try { setA(await post<AlbumDetail>(`/albums/${a.id}/writers/`, { writers: writersBody(alone ? startWriters([meRow(a.me)]) : w) })); go(3); } catch (x) { say("red", message(x)); window.scrollTo({ top: 0 }); } finally { setBusy(false); }
  };
  return (
    <section className="panel">
      <div>
        <h2 className="panel-title">{drafts.length === 1 ? `Who wrote ${drafts[0].title}?` : `Who wrote these ${drafts.length} songs?`}</h2>
        <p className="small muted">The people who made the music and the words, not the performers. {drafts.length > 1 && "Answer once for all of them. You can change single songs on the next page."}</p>
      </div>
      {!alike(a) && <Alert>Some songs have different writers now. Saving here puts the same people on every song.</Alert>}
      {!a.me.publisher && (
        <div className="role-picks" role="radiogroup" aria-label="Who wrote it">
          <label className={alone ? "on" : ""}><input type="radio" name="who" checked={alone === true} onChange={() => setAlone(true)} />I wrote {it} all alone</label>
          <label className={alone === false ? "on" : ""}><input type="radio" name="who" checked={alone === false} onChange={() => setAlone(false)} />I wrote {it} with others</label>
        </div>
      )}
      {alone === false && <WriterEditor value={w} onChange={setW} me={a.me} />}
      {tried && todo && <p className="small bad" role="alert">{todo}</p>}
      <Bar back={<button className="btn ghost" onClick={() => go(1)}>Back</button>}><button className="btn" disabled={busy} onClick={save}>{busy ? "Saving…" : "Next: check it"}</button></Bar>
    </section>
  );
}

function OneSong({ a, id, setA, onClose }: { a: AlbumDetail; id: number; setA: Props["setA"]; onClose: () => void }) {
  const t = a.tracks.find((x) => x.id === id)!;
  const [w, setW] = useState<Writers>(() => startWriters(toRows(t.writers)));
  const [err, setErr] = useState("");
  const save = async () => {
    const todo = writersTodo(w);
    if (todo) return setErr(todo);
    try { setA(await post<AlbumDetail>(`/albums/${a.id}/writers/`, { songs: [id], writers: writersBody(w) })); onClose(); } catch (x) { setErr(message(x)); }
  };
  return (
    <SlideOver title={t.title} eyebrow="Who wrote this song" onClose={onClose} footer={<><button className="btn" onClick={save}>Save this song</button><button className="btn ghost" onClick={onClose}>Cancel</button></>}>
      <div className="stack">{err && <Alert kind="red">{err}</Alert>}<WriterEditor value={w} onChange={(x) => { setErr(""); setW(x); }} me={a.me} /></div>
    </SlideOver>
  );
}

function Check({ a, setA, say, go }: Props) {
  const [declared, setDeclared] = useState(false); const [song, setSong] = useState<number | null>(null); const [busy, setBusy] = useState(false);
  const drafts = a.tracks.filter((t) => t.status === "DRAFT");
  const fee = Number(a.fee);
  const send = async () => {
    setBusy(true);
    try {
      const r = await post<AlbumDetail | { payment: Payment }>(`/albums/${a.id}/submit/`, { declared });
      if ("payment" in r) return await startPayment(r.payment.reference);
      setA(r); say("green", "Sent. ZAMCOPS will now review your songs."); window.scrollTo({ top: 0 });
    } catch (x) { say("red", message(x)); window.scrollTo({ top: 0 }); } finally { setBusy(false); }
  };
  return (
    <>
      <section className="panel">
        <div className="panel-head"><h2>{a.submitted ? "The songs you are adding" : "Your songs"}</h2><button className="btn small ghost" onClick={() => go(1)}>Change songs</button></div>
        <div className="people">
          {drafts.map((t) => <div key={t.id}><span><b>{t.title}</b><small>{names(t.writers)}</small></span><button className="btn small ghost" aria-label={`Change writers of ${t.title}`} onClick={() => setSong(t.id)}>Change</button></div>)}
        </div>
        {a.release_url && !a.submitted && <p className="small muted wrap-anywhere">ZAMCOPS will listen here: <a className="text-link" href={a.release_url} target="_blank" rel="noopener noreferrer">{a.release_url}</a></p>}
      </section>
      <Helpers a={a} setA={setA} />
      <section className="panel">
        <h2 className="panel-title">{fee > 0 ? "What you pay" : "Send it"}</h2>
        {fee > 0 && <div><div className="figure num">{kwacha(fee)}</div><p className="small muted above">{a.submitted ? "For the added songs only." : `${count(a.track_count)}. ${kwacha(a.block_price)} covers up to 10 songs.`}{Number(a.full_fee) > fee ? ` Your discount is ${kwacha(Number(a.full_fee) - fee)}.` : ""} The invoice and receipt come to your email.</p></div>}
        {a.missing.length > 0 && <Alert>Still needed: {a.missing.join(", ")}.</Alert>}
        <Declaration checked={declared} onChange={setDeclared} />
        <Bar back={<button className="btn ghost" onClick={() => go(2)}>Back</button>}><button className="btn" disabled={busy || !a.can_submit || !declared} onClick={send}>{busy ? "One moment…" : fee > 0 ? `Pay ${kwacha(fee)}` : "Send to ZAMCOPS"}</button></Bar>
      </section>
      {song && <OneSong a={a} id={song} setA={setA} onClose={() => setSong(null)} />}
    </>
  );
}

function Sent({ a, setA, say }: Omit<Props, "go">) {
  const wants = a.audio_wanted;
  const later = a.tracks.some((t) => t.status !== "APPROVED");
  return (
    <>
      <section className="panel">
        <div className="panel-head"><h2>Songs</h2></div>
        {wants && <Alert>ZAMCOPS needs the recordings to check these songs. Paste a folder link, or add each song.</Alert>}
        <div className="people">
          {a.tracks.map((t) => (
            <div key={t.id}><span><Link className="rowlink" href={`/works/${t.id}`}><b>{t.title}</b></Link><small>{names(t.writers)}</small></span>
              <span className="row tight">{wants && !t.has_audio && <Recording a={a} track={t} setA={setA} say={say} />}<Badge status={t.status} label={t.status_label} /></span></div>
          ))}
        </div>
      </section>
      {a.to_tell.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h2>Tell these people yourself</h2></div>
          <p className="small muted">They have no portal account, so ZAMCOPS cannot message them here. Send them the reason to join, so they can confirm their share.</p>
          <div className="people">{a.to_tell.map((p) => <div key={p.name}><b>{p.name}</b><a className="btn small ghost" href={p.whatsapp} target="_blank" rel="noopener noreferrer" aria-label={`Send a WhatsApp message to ${p.name}`}>Send on WhatsApp</a></div>)}</div>
        </section>
      )}
      {later && (wants ? <section className="panel"><Folder a={a} setA={setA} say={say} /></section> : (
        <details className="panel"><summary>Send the recordings too (optional)</summary><p className="small muted">Clear recordings help ZAMCOPS check your songs sooner.</p><Folder a={a} setA={setA} say={say} /></details>
      ))}
    </>
  );
}

function Body({ id }: { id: string }) {
  const router = useRouter();
  const asked = Number(useSearchParams().get("step"));
  const { data: a, error, loading, reload, setData } = useApi<AlbumDetail>(`/albums/${id}/`);
  const [msg, setMsg] = useState<{ kind: "" | "red" | "green"; text: string } | null>(null);
  if (loading) return <Loading />;
  if (error || !a) return <LoadError message={error || "Not found."} retry={reload} />;
  const say: Say = (kind, text) => setMsg({ kind, text });
  const go = (n: number) => { setMsg(null); router.replace(`/albums/${id}?step=${n}`, { scroll: true }); };
  const drafts = a.tracks.filter((t) => t.status === "DRAFT");
  const need = !drafts.length || a.songs_missing || !a.has_artwork || a.missing.some((m) => m.startsWith("the recording")) ? 1 : drafts.some((t) => !t.writers.length) ? 2 : 3;
  const step = asked >= 1 && asked <= 3 && (asked === 1 || drafts.length) ? asked : need;
  const p: Props = { a, setA: setData, say, go };
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <Link className="back" href="/albums">Singles and albums</Link>
          <div className="row"><b className="num">{a.reference}</b></div>
          <h1 className="fig mn">{a.title}</h1>
          <div className="s">{[a.artist, count(a.track_count)].filter(Boolean).join(", ")}</div>
          <div className="tools above">
            <Badge status={a.status} label={a.status_label} />
            {a.letter && <button type="button" className="btn small" onClick={() => download(`/albums/${a.id}/clearance.pdf`, `ZAMCOPS-clearance-${a.reference}.pdf`).catch((e) => say("red", message(e)))}>Download clearance letter</button>}
          </div>
        </div>
        {a.editable && <Stepper at={step} />}
        {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      </section>
      {!a.editable ? <Sent {...p} /> : step === 1 ? <Songs {...p} /> : step === 2 ? <Who {...p} /> : <Check {...p} />}
    </div>
  );
}

export default function Page() {
  const { id } = useParams<{ id: string }>();
  return <NeedsActive><Suspense fallback={<Loading />}><Body id={id} /></Suspense></NeedsActive>;
}
