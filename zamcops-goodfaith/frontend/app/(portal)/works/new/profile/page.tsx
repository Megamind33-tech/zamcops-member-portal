"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { count, message, Stepper } from "@/components/Release";
import { Alert, Field } from "@/components/ui";
import { post } from "@/lib/api";
import { kwacha } from "@/lib/format";

type Artist = { key: string; name: string; picture: string; releases: number; shop: string };
type Found = { url: string; name: string; choices: Artist[]; guess: boolean };
type Song = { key: string; title: string; performers: string[]; year: string; group: "NEW" | "CHECK" | "STARTED" | "DONE"; why: string };
type Scan = { artist: Artist; songs: Song[]; most: number; prices: { full: string; pay: string }[] };
const about = (s: Song) => [s.performers.length && `with ${s.performers.join(", ")}`, s.year].filter(Boolean).join(", ");

function Group({ title, note, rows, picked, toggle, all }: { title: string; note: string; rows: Song[]; picked: Set<string>; toggle: (keys: string[], on: boolean) => void; all?: boolean }) {
  if (!rows.length) return null;
  const every = rows.every((s) => picked.has(s.key));
  return (
    <section className="panel">
      <div className="panel-head"><h2>{title}: {rows.length}</h2>{all && <button type="button" className="btn small ghost" onClick={() => toggle(rows.map((s) => s.key), !every)}>{every ? "Untick all" : "Tick all"}</button>}</div>
      <p className="small muted">{note}</p>
      <div className="people">
        {rows.map((s) => (
          <label key={s.key} className={picked.has(s.key) ? "on" : ""}>
            <input type="checkbox" checked={picked.has(s.key)} onChange={(e) => toggle([s.key], e.target.checked)} />
            <span><b>{s.title}</b>{about(s) && <small>{about(s)}</small>}{s.why && <small>{s.why}</small>}</span>
          </label>
        ))}
      </div>
    </section>
  );
}

function Profile() {
  const router = useRouter();
  const [url, setUrl] = useState(""); const [name, setName] = useState("");
  const [found, setFound] = useState<Found | null>(null); const [scan, setScan] = useState<Scan | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(""); const [err, setErr] = useState("");
  const run = async (label: string, fn: () => Promise<void>) => { setBusy(label); setErr(""); try { await fn(); } catch (x) { setErr(message(x)); window.scrollTo({ top: 0 }); } finally { setBusy(""); } };
  const find = (body: { url: string; name?: string }) => run("Looking", async () => { const r = await post<Found>("/profiles/find/", body); setFound(r); setName(r.name); });
  const open = (a: Artist) => run("Reading the songs", async () => {
    const r = await post<Scan>("/profiles/find/", { key: a.key });
    setScan(r); setPicked(new Set(r.songs.filter((s) => s.group === "NEW").slice(0, r.most).map((s) => s.key))); window.scrollTo({ top: 0 });
  });
  const start = () => run("Saving", async () => { const r = await post<{ id: number }>("/profiles/", { key: scan!.artist.key, url: found?.url ?? "", songs: [...picked] }); router.replace(`/albums/${r.id}?step=2`); });
  const toggle = (keys: string[], on: boolean) => setPicked((old) => { const n = new Set(old); keys.forEach((k) => (on ? n.add(k) : n.delete(k))); return n; });

  const of = (g: Song["group"]) => scan?.songs.filter((s) => s.group === g) ?? [];
  const price = scan?.prices[Math.min(picked.size, scan.prices.length) - 1];
  const off = price ? Number(price.full) - Number(price.pay) : 0;
  const fresh = of("NEW").length + of("CHECK").length;
  const tooMany = !!scan && picked.size > scan.most;
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <Link className="back" href="/works/new">One single or album</Link>
          <h1>{scan ? scan.artist.name : "Register your whole profile"}</h1>
          <div className="s">{scan ? `${count(scan.songs.length)} found online` : "We find all your songs online and show which ones ZAMCOPS does not have yet."}</div>
        </div>
        <Stepper at={1} />
        {err && <Alert kind="red">{err}</Alert>}
        {scan && <div className="stats"><div><span>Registered already</span><b className="num">{of("DONE").length}</b></div><div><span>Not registered</span><b className="num">{of("NEW").length}</b></div><div><span>Please check</span><b className="num">{of("CHECK").length}</b></div></div>}
      </section>
      {!scan ? (
        <>
          <section className="panel">
            <form className="stack" onSubmit={(e) => { e.preventDefault(); void find({ url }); }}>
              <Field label="Link to your artist profile" htmlFor="pl" hint="Deezer, Apple Music, Spotify, Boomplay or any other. Open your own artist page there, tap Share, then Copy link.">
                <input id="pl" className="input" inputMode="url" autoComplete="off" placeholder="Paste the link here" value={url} onChange={(e) => { setUrl(e.target.value); setFound(null); }} />
              </Field>
              {!found && <button className="btn" disabled={!!busy || !url.trim()}>{busy ? `${busy}…` : "Find my songs"}</button>}
            </form>
          </section>
          {found && (
            <section className="panel">
              <h2 className="panel-title">{found.choices.length ? "Which one is you?" : "We could not find that artist"}</h2>
              <p className="small muted">{found.guess ? "That link cannot be read, so we looked for your own name. " : ""}{found.choices.length ? "Many artists share a name. Choose only your own. ZAMCOPS checks this." : "Type the name you release music under."}</p>
              <div>
                {found.choices.map((a) => (
                  <button key={a.key} type="button" className="pick" disabled={!!busy} onClick={() => open(a)}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    {a.picture ? <img className="avatar" src={a.picture} alt="" referrerPolicy="no-referrer" /> : <span className="avatar" aria-hidden>{a.name.charAt(0).toUpperCase()}</span>}
                    <span><b>{a.name}</b><small className="muted block">{a.releases ? `${count(a.releases, "release")} on ${a.shop}` : a.shop}</small></span>
                  </button>
                ))}
              </div>
              {busy === "Reading the songs" && <p className="small muted" role="status">Reading the songs. This can take up to 20 seconds…</p>}
              <form className="field" onSubmit={(e) => { e.preventDefault(); void find({ url, name }); }}>
                <label htmlFor="an">{found.choices.length ? "Not here? Look by artist name" : "Artist name"}</label>
                <div className="proof-link"><input id="an" className="input" autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} /><button className="btn ghost" disabled={!!busy || name.trim().length < 2}>Search</button></div>
              </form>
            </section>
          )}
        </>
      ) : (
        <>
          {fresh > 0 && (
            <section className="panel">
              <h2 className="panel-title">Why register them</h2>
              <ul className="list-disc space-y-2 pl-5">
                <li>ZAMCOPS can only pay you royalties for songs it has on record.</li>
                <li>When radio, TV or a venue plays an unregistered song, nobody can tell that the money is yours.</li>
                <li>Your registration shows what you declared and when, if someone else claims your song.</li>
                <li>Each approved song gets a clearance letter for radio, TV and distributors.</li>
              </ul>
            </section>
          )}
          <Group title="Not registered" note="These are ticked for you. Untick any you do not want to register now." rows={of("NEW")} picked={picked} toggle={toggle} all />
          <Group title="Please check" note="Tick one only if it should be registered as a song of yours." rows={of("CHECK")} picked={picked} toggle={toggle} />
          {of("STARTED").length > 0 && <details className="panel"><summary>Started, not sent yet: {of("STARTED").length}</summary><p className="small muted">Finish them under <Link className="text-link" href="/albums">Singles and albums</Link>.</p><div className="people">{of("STARTED").map((s) => <div key={s.key}><b>{s.title}</b></div>)}</div></details>}
          {of("DONE").length > 0 && <details className="panel"><summary>Registered already: {of("DONE").length}</summary><p className="small muted">ZAMCOPS has songs of yours with these titles. There is nothing to pay.</p><div className="people">{of("DONE").map((s) => <div key={s.key}><b>{s.title}</b></div>)}</div></details>}
          <section className="panel">
            <h2 className="panel-title">What you pay</h2>
            {price ? (
              <div>
                <div className="figure num">{kwacha(price.pay)}</div>
                <p className="small muted above">{count(picked.size)}, counted together in tens.{off > 0 ? ` Your discount is ${kwacha(off)}. The full price is ${kwacha(price.full)}.` : ""} You pay at the end, once.</p>
              </div>
            ) : <p className="muted">{fresh ? "Tick the songs you want to register." : "Every song we found is registered or started already."}</p>}
            {tooMany && <Alert kind="red">Choose at most {scan.most} songs at a time. You can send the rest after.</Alert>}
            <p className="small muted">Is a song missing? The shops do not list everything. You can add it later under Change songs.</p>
            <div className="actionbar"><button className="btn ghost" onClick={() => { setScan(null); window.scrollTo({ top: 0 }); }}>Back</button><button className="btn" disabled={!!busy || !picked.size || tooMany} onClick={start}>{busy ? `${busy}…` : "Next: who wrote them"}</button></div><div className="actionspace" aria-hidden />
          </section>
        </>
      )}
    </div>
  );
}

export default function Page() { return <NeedsActive><Profile /></NeedsActive>; }
