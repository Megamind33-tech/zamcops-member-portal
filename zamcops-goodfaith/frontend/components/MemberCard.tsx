"use client";
/* eslint-disable @next/next/no-img-element */
import { useRef, useState } from "react";
import { Alert } from "@/components/ui";
import { CARD_PATH, PHOTO_PATH, bustPhoto, useArtwork } from "@/components/Cover";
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
        : <div className="idcard idcard-empty">{member.status !== "ACTIVE" ? "Your ID card is issued when your membership is approved." : member.has_photo ? "Your photo is saved. The card appears once your membership is approved." : "Add your photo to get your ID card."}</div>}
      {src && <div className="row" style={{ marginTop: 8 }}><button type="button" className={`btn small ${side === "front" ? "copper" : "ghost"}`} onClick={() => setSide("front")}>Front</button><button type="button" className={`btn small ${side === "back" ? "copper" : "ghost"}`} onClick={() => setSide("back")}>Back</button></div>}
    </div>
  );
}

/** Shrink a phone photo before sending: the card needs far fewer pixels than a camera makes. Falls back to the original if the browser cannot decode it. */
async function shrink(file: File): Promise<File> {
  try {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, 1800 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
    c.getContext("2d")!.drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise<Blob | null>((r) => c.toBlob(r, "image/jpeg", 0.9));
    return blob && blob.size < file.size ? new File([blob], "photo.jpg", { type: "image/jpeg" }) : file;
  } catch { return file; }
}

/** Upload or replace the portrait that is printed on the card. */
export function PhotoUpload({ member, onDone }: { member: Member; onDone: () => unknown }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState(false);
  const saved = useArtwork(member.has_photo ? PHOTO_PATH : null);
  async function pick(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0]; e.target.value = ""; if (!f) return;
    setBusy(true); setErr(""); setOk(false);
    try {
      const fd = new FormData(); fd.append("file", await shrink(f));
      await upload("/me/photo/", fd); bustPhoto(); await onDone(); setOk(true);
    } catch (x) { setErr(x instanceof Error ? x.message : "Upload failed. Try a smaller photo."); } finally { setBusy(false); }
  }
  return (
    <div>
      {err && <Alert kind="red">{err}</Alert>}
      {ok && <Alert kind="green">Photo saved.</Alert>}
      {saved && <img src={saved} alt="Your saved photo" className="photo-preview" />}
      <input ref={input} type="file" hidden accept="image/*" aria-label="Photo file" onChange={pick} />
      <button type="button" className="btn ghost" disabled={busy} onClick={() => input.current?.click()}>{busy ? "Uploading…" : member.has_photo ? "Change photo" : "Add your photo"}</button>
    </div>
  );
}
