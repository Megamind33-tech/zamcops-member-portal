"use client";
import { useEffect, useRef, useState } from "react";
import { Alert } from "@/components/ui";
import { PrivateImage } from "@/components/Cover";
import { post } from "@/lib/api";

/** Draw your signature once with a finger or mouse. It is kept privately and signed onto your application form and Deed of Assignment. */
export function SignaturePad({ has, onDone }: { has: boolean; onDone: () => unknown }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);
  const [ink, setInk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [redo, setRedo] = useState(!has);

  useEffect(() => {
    const c = ref.current; if (!c) return;
    const ctx = c.getContext("2d"); if (!ctx) return;
    ctx.lineWidth = 3; ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.strokeStyle = "#0b1b5a";
  }, [redo]);
  const pos = (e: React.PointerEvent) => { const r = ref.current!.getBoundingClientRect(); return [(e.clientX - r.left) * (ref.current!.width / r.width), (e.clientY - r.top) * (ref.current!.height / r.height)] as const; };
  const down = (e: React.PointerEvent) => { drawing.current = true; ref.current!.setPointerCapture(e.pointerId); const ctx = ref.current!.getContext("2d")!; const [x, y] = pos(e); ctx.beginPath(); ctx.moveTo(x, y); };
  const move = (e: React.PointerEvent) => { if (!drawing.current) return; const ctx = ref.current!.getContext("2d")!; const [x, y] = pos(e); ctx.lineTo(x, y); ctx.stroke(); setInk(true); };
  const up = () => { drawing.current = false; };
  const clear = () => { const c = ref.current!; c.getContext("2d")!.clearRect(0, 0, c.width, c.height); setInk(false); };
  async function save() {
    setBusy(true); setErr("");
    try { await post("/me/signature/", { image: ref.current!.toDataURL("image/png") }); await onDone(); setRedo(false); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not save."); } finally { setBusy(false); }
  }
  if (has && !redo) return (
    <div>
      <div style={{ maxWidth: 360, background: "#fff", border: "1px solid var(--line)", borderRadius: 10, padding: 8 }}><PrivateImage path="/api/zam/me/signature/" alt="Your signature" /></div>
      <button type="button" className="btn ghost small" style={{ marginTop: 8 }} onClick={() => setRedo(true)}>Draw it again</button>
    </div>
  );
  return (
    <div>
      {err && <Alert kind="red">{err}</Alert>}
      <canvas ref={ref} width={900} height={300} aria-label="Signature pad" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up}
        style={{ width: "100%", maxWidth: 480, aspectRatio: "3 / 1", background: "#fff", border: "1.5px dashed #b9b2a0", borderRadius: 10, touchAction: "none", cursor: "crosshair" }} />
      <div className="row" style={{ marginTop: 8 }}>
        <button type="button" className="btn copper" disabled={!ink || busy} onClick={save}>{busy ? "Saving…" : "Save signature"}</button>
        <button type="button" className="btn ghost" onClick={clear}>Clear</button>
        {has && <button type="button" className="btn ghost" onClick={() => setRedo(false)}>Cancel</button>}
      </div>
    </div>
  );
}
