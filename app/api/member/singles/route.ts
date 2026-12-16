import { prisma } from "@/lib/db";
import { requireMember } from "@/lib/auth";
import { json, bad } from "@/lib/server";
import { singleDTO } from "@/lib/serialize";
import { notifyMember } from "@/lib/notify";
import { splitsTotalOk } from "@/lib/works";
import { linkUploads } from "@/lib/uploadLinks";
import type { OwnershipSplit } from "@/types";

export const runtime = "nodejs";

export async function POST(req: Request) {
  const session = await requireMember();
  if (!session) return bad("Not authenticated.", 401);

  const b = await req.json().catch(() => null);
  if (!b) return bad("Invalid request body.");
  if (!b.title?.trim()) return bad("Song title is required.");
  if (!b.audioFile) return bad("An audio file is required.");
  const splits: OwnershipSplit[] = Array.isArray(b.ownershipSplits) ? b.ownershipSplits : [];
  if (!splitsTotalOk(splits)) return bad("Ownership splits must total 100%.");

  const song = await prisma.songSubmission.create({
    data: {
      ownerId: session.sub,
      title: b.title,
      artistName: b.artistName ?? "",
      // Featured artists and producers are performers/producers — related
      // rights, which ZAMCOPS does not administer — so they are not collected.
      genre: b.genre ?? "",
      releaseDate: b.releaseDate ?? "",
      audioFile: b.audioFile ?? "",
      coverArt: b.coverArt ?? "",
      lyricsFile: b.lyricsFile ?? "",
      isrc: b.isrc ?? "",
      ownershipSplits: JSON.stringify(splits),
    },
  });

  const linked = await linkUploads(session.sub, "single", song.id, [
    { id: b.audioUploadId, slot: "audio" },
    { id: b.lyricsUploadId, slot: "lyrics" },
  ]);

  // Record cover / lyrics metadata (the audio file is uploaded separately with
  // its bytes via /api/member/upload). Avoids duplicating the audio row.
  const uploads = [];
  if (song.coverArt)
    uploads.push({ ownerId: session.sub, fileName: song.coverArt, fileType: "Cover Art", linkedTo: song.title, status: "Pending" });
  if (song.lyricsFile && !linked.has(String(b.lyricsUploadId)))
    uploads.push({ ownerId: session.sub, fileName: song.lyricsFile, fileType: "Lyrics", linkedTo: song.title, status: "Pending" });
  if (uploads.length) await prisma.uploadFile.createMany({ data: uploads }).catch(() => {});

  await prisma.statement
    .create({
      data: {
        ownerId: session.sub,
        type: "Submission Receipt",
        title: `Single — ${song.title}`,
        reference: `SR-S-${song.id.slice(-5).toUpperCase()}`,
      },
    })
    .catch(() => {});
  await notifyMember(session.sub, {
    title: "Single submission received",
    body: `“${song.title}” is now pending review.`,
    type: "info",
    href: "/works",
  }).catch((err) => console.error("[singles] notify failed:", err));

  return json({ single: singleDTO(song) }, 201);
}

// Members may delete their own single, except once registered (Approved).
export async function DELETE(req: Request) {
  const session = await requireMember();
  if (!session) return bad("Not authenticated.", 401);

  const b = await req.json().catch(() => null);
  const id = b?.id ? String(b.id) : "";
  if (!id) return bad("A submission id is required.");

  const row = await prisma.songSubmission.findUnique({ where: { id } });
  if (!row || row.ownerId !== session.sub) return bad("Single not found.", 404);
  if (row.status === "Approved")
    return bad("This single is registered and can only be removed by ZAMCOPS staff.", 409);

  await prisma.songSubmission.delete({ where: { id } });
  return json({ ok: true });
}
