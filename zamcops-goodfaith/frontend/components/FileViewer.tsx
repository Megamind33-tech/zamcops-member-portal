"use client";
import { useCallback, useEffect, useState } from "react";
import { fetchFile, setViewer, type ViewFile } from "@/lib/api";
import { SlideOver } from "./StaffUi";
import { Alert, Loading } from "./ui";

function Shown({ file }: { file: ViewFile }) {
  const [got, setGot] = useState<{ url: string; type: string } | null>(null);
  const [err, setErr] = useState("");
  const [big, setBig] = useState(false);
  useEffect(() => {
    let live = true; let url = "";
    fetchFile(file.path)
      .then((b) => { if (!live) return; url = URL.createObjectURL(b); setGot({ url, type: b.type }); })
      .catch((e) => live && setErr(e instanceof Error ? e.message : "Could not open this file. Try again."));
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [file.path]);
  if (err) return <Alert kind="red">{err}</Alert>;
  if (!got) return <Loading />;
  const { url, type } = got;
  const save = <a className="btn small ghost" href={url} download={file.title}>Download</a>;
  // only these kinds are shown inside the page; anything else could carry a script, so it is only offered as a download
  if (/^image\/(png|jpe?g|webp|gif)$/.test(type)) return (
    <>
      <div className="row"><button type="button" className="btn small ghost" aria-pressed={big} onClick={() => setBig(!big)}>{big ? "Fit to screen" : "Make bigger"}</button></div>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <div className="file-view"><img src={url} alt={file.title} className={big ? "big" : ""} /></div>
    </>
  );
  if (type === "application/pdf") return <><div className="row">{save}</div><iframe className="file-pdf" src={url} title={file.title} /></>;
  if (/^(audio|video)\//.test(type)) return <audio className="w-full" controls src={url} aria-label={file.title} />;
  return <><p className="muted">This kind of file cannot be shown here.</p><div className="row">{save}</div></>;
}

/** Shows any private file over the page being worked on, so nobody loses their place in another window. */
export function FileViewer() {
  const [view, setView] = useState<{ files: ViewFile[]; at: number } | null>(null);
  const close = useCallback(() => setView(null), []);
  useEffect(() => { setViewer((files, at) => setView({ files, at })); return () => setViewer(null); }, []);
  const open = !!view;
  useEffect(() => {
    if (!open) return;
    // caught before the page's own panel hears it: Esc closes the file and leaves the panel below open
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  }, [open, close]);
  if (!view) return null;
  const { files, at } = view;
  const go = (n: number) => setView({ files, at: n });
  return (
    <SlideOver wide title={files[at].title} eyebrow={files.length > 1 ? `File ${at + 1} of ${files.length}` : undefined} onClose={close}
      footer={files.length > 1 ? <><button className="btn ghost" disabled={at === 0} onClick={() => go(at - 1)}>Previous</button><button className="btn" disabled={at === files.length - 1} onClick={() => go(at + 1)}>{files[at + 1] ? `Next: ${files[at + 1].title}` : "Next"}</button></> : undefined}>
      <Shown key={files[at].path} file={files[at]} />
    </SlideOver>
  );
}
