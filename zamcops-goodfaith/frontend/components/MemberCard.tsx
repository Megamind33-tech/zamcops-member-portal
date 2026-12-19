"use client";
/* eslint-disable @next/next/no-img-element */
import { useRef, useState } from "react";
import { Alert } from "@/components/ui";
import { CARD_PATH, bustPhoto, useArtwork } from "@/components/Cover";
import { upload } from "@/lib/api";
import type { Member } from "@/lib/types";

/** The member's ID card on screen. The server renders it from the same PDF that is printed, so what you see is what you get. */
export function MemberCard({ member }: { member: Member }) {
  const ready = member.status === "ACTIVE" && !!member.member_number && member.has_photo;
  const [side, setSide] = useState<"front" | "back">("front");
  const src = useArtwork(ready ? `${CARD_PATH}?side=${side}` : null);
  return (
    <div className="idcard-wrap">
      {src ? <img className="idcard" src={src} alt={`ZAMCOPS membership card, ${side}, for ${member.legal_name}`} />
        : <div className="idcard idcard-empty">{member.status !== "ACTIVE" ? "Your ID card is issued when your membership is approved." : "Add your photo to get your ID card."}</div>}
      {src && <div className="row" style={{ marginTop: 8 }}><button type="button" className={`btn small ${side === "front" ? "copper" : "ghost"}`} onClick={() => setSide("front")}>Front</button><button type="button" className={`btn small ${side === "back" ? "copper" : "ghost"}`} onClick={() => setSide("back")}>Back</button></div>}
    </div>
  );
}

/** Upload or replace the portrait that is printed on the card. */
export function PhotoUpload({ member, onDone }: { member: Member; onDone: () => unknown }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function pick(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0]; e.target.value = ""; if (!f) return;
    setBusy(true); setErr("");
    try { const fd = new FormData(); fd.append("file", f); await upload("/me/photo/", fd); bustPhoto(); await onDone(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Upload failed."); } finally { setBusy(false); }
  }
  return (
    <div>
      {err && <Alert kind="red">{err}</Alert>}
      <input ref={input} type="file" hidden accept="image/jpeg,image/png,image/webp" aria-label="Photo file" onChange={pick} />
      <button type="button" className="btn ghost" disabled={busy} onClick={() => input.current?.click()}>{busy ? "Uploading…" : member.has_photo ? "Change photo" : "Add your photo"}</button>
    </div>
  );
}
