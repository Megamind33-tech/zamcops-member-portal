import { requireMember } from "@/lib/auth";
import { json, bad } from "@/lib/server";
import { rateLimit, clientIp } from "@/lib/rateLimit";
import { r2Configured, r2PresignPut, r2Url } from "@/lib/r2";
import { localConfigured, localUrl } from "@/lib/localStore";
import { isUploadAllowed, mimeFor } from "@/lib/uploadTypes";

export const runtime = "nodejs";

const MAX_BYTES = 300 * 1024 * 1024; // matches the Blob route's ceiling

// Issues an upload target so the browser can push a large file straight at
// storage, bypassing any request-body limit in front of the app:
//
//   local disk (LOCAL_STORAGE_DIR) → a same-origin PUT to /api/storage/put,
//                                    streamed to the mounted volume
//   Cloudflare R2 / S3             → a short-lived presigned PUT URL
//
// Returns 501 when neither is configured, so the client falls back to Vercel
// Blob and then to the inline (≤4MB) path. Both branches answer with the same
// { uploadUrl, url } shape — the browser PUTs the file either way.
export async function POST(req: Request) {
  const local = localConfigured();
  if (!local && !r2Configured()) return bad("External storage is not configured.", 501);

  const session = await requireMember();
  if (!session) return bad("Not authenticated.", 401);
  // Limits are generous on purpose. Many members reach the portal through the
  // same mobile-carrier gateway, so one IP address is often hundreds of people;
  // a tight per-IP cap locked honest members out with "Too many uploads".
  if (
    !rateLimit(`presign:${session.sub}`, 150, 10 * 60_000) ||
    !rateLimit(`presign-ip:${clientIp(req)}`, 1500, 10 * 60_000)
  ) {
    return bad("Too many uploads — please wait a few minutes and try again.", 429);
  }

  const b = await req.json().catch(() => null);
  const fileName = String(b?.fileName ?? "").trim().slice(0, 200);
  const contentType = mimeFor(fileName, String(b?.contentType ?? ""));
  const fileSize = Number(b?.fileSize) || 0;
  if (!fileName) return bad("A file name is required.");
  if (fileSize <= 0 || fileSize > MAX_BYTES) return bad("Files must be under 300MB.");
  if (!isUploadAllowed(fileName, contentType)) {
    return bad("That file type isn't accepted. Upload audio (MP3, WAV, M4A…), an image, or a PDF/Word document.");
  }

  // Key is namespaced per member; the record endpoint later verifies the
  // stored URL sits inside the caller's own namespace.
  const safeName = fileName.replace(/[^\w.-]+/g, "_").slice(-100);
  const key = `uploads/${session.sub}/${Date.now()}-${Math.random().toString(36).slice(2, 8)}-${safeName}`;

  if (local) {
    return json({ uploadUrl: `/api/storage/put?key=${encodeURIComponent(key)}`, url: localUrl(key) });
  }
  return json({ uploadUrl: await r2PresignPut(key), url: r2Url(key) });
}
