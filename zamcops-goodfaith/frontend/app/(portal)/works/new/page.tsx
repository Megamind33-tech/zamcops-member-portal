"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { NeedsActive } from "@/components/NeedsActive";
import { count, MB, message, PICTURE, SOUND, Stepper, titles } from "@/components/Release";
import { Alert, Field } from "@/components/ui";
import { post, upload } from "@/lib/api";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { AlbumDetail, Tariffs } from "@/lib/types";

type Release = { key: string; title: string; artist: string; year: string; count: number };
type Found = { url: string; release: (Release & { songs: string[] }) | null; choices: Release[]; title: string; artist: string };
type Sound = { title: string; file: File };
const named = (f: File) => f.name.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").replace(/^\s*\d{1,3}\s*[.)-]?\s+/, "").trim() || f.name;

/** Step 1: the link where the music is out, or the recordings when it is not out yet. */
function Start() {
  const router = useRouter();
  const tariffs = useApi<Tariffs>("/tariffs/").data?.catalogue;
  const [online, setOnline] = useState(true);
  const [url, setUrl] = useState(""); const [found, setFound] = useState<Found | null>(null);
  const [f, setF] = useState({ title: "", artist: "", songs: "", folder: "" });
  const [sounds, setSounds] = useState<Sound[]>([]);
  const [cover, setCover] = useState<File | null>(null); const [picture, setPicture] = useState("");
  const [busy, setBusy] = useState(""); const [err, setErr] = useState("");
  const release = online ? found?.release : null;
  const songs = !online && sounds.length ? sounds.map((s) => s.title.trim()).filter(Boolean) : titles(f.songs);
  const price = tariffs && songs.length ? kwacha(Number(tariffs.amount) * Math.ceil(songs.length / tariffs.block_size)) : "";
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  useEffect(() => () => { if (picture) URL.revokeObjectURL(picture); }, [picture]);

  const look = async (body: Record<string, string>, label: string) => {
    setBusy(label); setErr("");
    try {
      const r = await post<Found>("/releases/find/", body);
      setFound((old) => ({ ...r, url: r.url || old?.url || "", choices: r.release ? [] : r.choices }));
      const hit = r.release;
      setF((old) => (hit ? { ...old, title: hit.title, artist: hit.artist, songs: hit.songs.join("\n") } : { ...old, title: old.title || r.title }));
    } catch (x) { setErr(message(x)); } finally { setBusy(""); }
  };
  const choose = (list: FileList | null) => {
    const files = [...(list ?? [])];
    const big = files.find((x) => x.size > 40 * MB);
    if (big) return setErr(`${big.name} is larger than 40 MB. Save it as an MP3, or paste a folder link instead.`);
    setErr(""); setSounds([...sounds, ...files.map((file) => ({ file, title: named(file) }))]);
    if (!f.title && files.length === 1 && !sounds.length) setF({ ...f, title: named(files[0]) });
  };

  async function next(e: React.FormEvent) {
    e.preventDefault();
    setErr(""); setBusy("Saving your songs");
    try {
      const a = await post<AlbumDetail>("/albums/", { title: f.title, artist: f.artist, songs, release_url: online ? found?.url ?? url : "", audio_url: online ? "" : f.folder, release_key: release?.key ?? "" });
      const failed: string[] = [];
      if (cover) {
        setBusy("Sending the cover");
        const fd = new FormData(); fd.set("file", cover);
        await upload(`/albums/${a.id}/artwork/`, fd).catch(() => failed.push("cover"));
      }
      if (!online) for (const [i, s] of sounds.entries()) {
        setBusy(`Sending song ${i + 1} of ${sounds.length}`);
        const fd = new FormData(); fd.set("file", s.file);
        await upload(`/albums/${a.id}/songs/${a.tracks[i]?.id}/audio/`, fd).catch(() => failed.push(s.title));
      }
      router.replace(`/albums/${a.id}?step=${failed.length ? 1 : 2}`); // step 1 shows whatever did not arrive, ready to send again
    } catch (x) { setErr(message(x)); setBusy(""); window.scrollTo({ top: 0 }); }
  }

  const open = online ? !!found : true;
  const listen = online ? !!found?.url : sounds.length > 0 || !!f.folder.trim();
  return (
    <div className="page">
      <section className="panel">
        <div className="top">
          <Link className="back" href="/albums">Singles and albums</Link>
          <h1>Register your music</h1>
          <div className="s">A single or a whole album. It takes about 10 minutes.</div>
        </div>
        <Stepper at={1} />
        <p className="small muted">Many songs online already? <Link className="text-link" href="/works/new/profile">Register your whole profile at once</Link></p>
        {err && <Alert kind="red">{err}</Alert>}
      </section>
      <section className="panel">
        <h2 className="panel-title">Is it online already?</h2>
        <div className="role-picks">
          <label className={online ? "on" : ""}><input type="radio" name="online" checked={online} onChange={() => setOnline(true)} />Yes, I have the link</label>
          <label className={online ? "" : "on"}><input type="radio" name="online" checked={!online} onChange={() => setOnline(false)} />Not yet, I will send the songs</label>
        </div>
        {online ? (
          <form className="stack" onSubmit={(e) => { e.preventDefault(); void look({ url }, "Looking for your songs"); }}>
            <Field label="Link to the single or album" htmlFor="ln" hint="Boomplay, Apple Music, Spotify, YouTube, Deezer, Audiomack or any other. Open it there, tap Share, then Copy link.">
              <input id="ln" className="input" inputMode="url" autoComplete="off" placeholder="Paste the link here" value={url} onChange={(e) => { setUrl(e.target.value); setFound(null); }} />
            </Field>
            {!found && <button className="btn" disabled={!url.trim() || !!busy}>{busy || "Find my songs"}</button>}
          </form>
        ) : (
          <div className="stack">
            <label className="upload-drop"><b>{sounds.length ? "Add more songs" : "Choose your songs"}</b><small className="muted">MP3, WAV or M4A, up to 40 MB each. Choose them all at once.</small>
              <input type="file" hidden multiple accept={SOUND} onChange={(e) => { choose(e.target.files); e.target.value = ""; }} />
            </label>
            {!sounds.length && <Field label="Or a folder link" htmlFor="fl" hint="Google Drive or Dropbox. Set it so that anyone with the link can open it."><input id="fl" className="input" inputMode="url" autoComplete="off" placeholder="Paste the folder link" value={f.folder} onChange={set("folder")} /></Field>}
          </div>
        )}
      </section>
      {open && (
        <form className="panel" onSubmit={next}>
          {release ? <Alert kind="green">We found {release.title} by {release.artist}, {count(release.count)}. Check it below.</Alert>
            : online && <Alert>We could not read the songs from that link, and that is fine. Type the title and artist, and we will look for it by name.</Alert>}
          <div className="grid g2">
            <Field label="Title of the single or album" htmlFor="ti"><input id="ti" className="input" required value={f.title} onChange={set("title")} /></Field>
            <Field label="Artist or group name" htmlFor="ar"><input id="ar" className="input" value={f.artist} onChange={set("artist")} /></Field>
          </div>
          {online && !release && (
            <div>
              <button type="button" className="btn ghost" disabled={!f.title.trim() || !!busy} onClick={() => look({ url, title: f.title, artist: f.artist }, "Looking by name")}>{busy === "Looking by name" ? "One moment…" : "Find it by name"}</button>
              {found!.choices.length > 0 && <p className="small muted above">Is it one of these? Tap it, or type the songs below.</p>}
              {found!.choices.map((c) => (
                <button key={c.key} type="button" className="pick" disabled={!!busy} onClick={() => look({ key: c.key }, "Opening it")}>
                  <span className="avatar" aria-hidden>{c.title.charAt(0).toUpperCase()}</span><span><b>{c.title}</b><small className="muted block">{c.artist}{c.year ? `, ${c.year}` : ""}</small></span><span className="badge">{count(c.count)}</span>
                </button>
              ))}
            </div>
          )}
          {!online && sounds.length > 0 ? (
            <fieldset className="stack">
              <legend>Song titles</legend>
              {sounds.map((s, i) => (
                <div key={`${s.file.name}${i}`} className="song-row">
                  <input className="input" aria-label={`Title of song ${i + 1}`} value={s.title} onChange={(e) => setSounds(sounds.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} />
                  <button type="button" className="btn small ghost" aria-label={`Remove ${s.title}`} onClick={() => setSounds(sounds.filter((_, j) => j !== i))}>Remove</button>
                </div>
              ))}
            </fieldset>
          ) : (
            <Field label="Songs, one on each line" htmlFor="so" hint={songs.length ? count(songs.length) : "For a single, write its one title."}><textarea id="so" className="input" rows={Math.min(Math.max(songs.length + 1, 4), 14)} value={f.songs} onChange={set("songs")} /></Field>
          )}
          <div className="cover-pick">
            <div className={picture ? "cover" : "cover blank"}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {picture ? <img src={picture} alt="The front cover you chose" /> : <span className="cover-none">Front cover</span>}
            </div>
            <div>
              <p className="small muted">{picture ? "This cover will be used." : release ? "We will use the cover from the release. Add your own only if you want a different one." : "The front cover people see. A photo of it is fine."}</p>
              <label className="btn ghost above">{picture ? "Change cover" : "Add the front cover"}<input type="file" hidden accept={PICTURE} onChange={(e) => { const x = e.target.files?.[0]; if (x) { setCover(x); setPicture(URL.createObjectURL(x)); } }} /></label>
            </div>
          </div>
          {price && <p className="small muted">Registering {count(songs.length)} costs {price}. You pay at the end.</p>}
          <button className="btn" disabled={!!busy || !f.title.trim() || !songs.length || !listen || (!online && sounds.some((s) => !s.title.trim()))}>{busy && busy !== "Looking by name" ? `${busy}…` : "Next: who wrote it"}</button>
        </form>
      )}
      <p className="small muted">Not a recording? <Link className="text-link" href="/works/new/details">Register lyrics, an arrangement or another work</Link></p>
    </div>
  );
}

export default function Page() { return <NeedsActive><Start /></NeedsActive>; }
