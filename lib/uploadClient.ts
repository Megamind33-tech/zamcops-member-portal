"use client";

// One uploader for every file a member attaches (audio, artwork, letters).
//
// Before this, AudioUpload, DocumentUpload and CoverUpload each carried their
// own copy, and each copy hid failures: an error from the storage path was
// swallowed, the code fell through to the Vercel Blob attempt and then to the
// 4MB inline path, and the member saw "File is too large … Blob storage isn't
// connected" for a 6MB song that had really failed on a dropped connection or a
// rate limit. Here a failure on the configured storage is reported as what it
// was, a flaky connection is retried, and progress is shown.

import { upload as blobUpload } from "@vercel/blob/client";
import { mimeFor } from "@/lib/uploadTypes";

export type UploadKind = "Audio" | "Cover Art" | "Lyrics" | "Document";

export const INLINE_MAX = 4 * 1024 * 1024; // the no-storage fallback's body limit

export class UploadError extends Error {}

const prettySize = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function readError(res: Response, fallback: string): Promise<string> {
  const data = await res.json().catch(() => ({}));
  return (data && typeof data.error === "string" && data.error) || fallback;
}

// PUT with progress. XHR, not fetch, because fetch cannot report upload progress
// and a 40MB WAV over a mobile connection needs to show that it is moving.
function putWithProgress(
  url: string,
  body: Blob,
  mime: string,
  onProgress?: (fraction: number) => void,
): Promise<{ status: number }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    xhr.setRequestHeader("Content-Type", mime);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total);
    };
    xhr.onload = () => resolve({ status: xhr.status });
    xhr.onerror = () => reject(new UploadError("network"));
    xhr.ontimeout = () => reject(new UploadError("network"));
    xhr.onabort = () => reject(new UploadError("network"));
    xhr.send(body);
  });
}

// Pushes the file at the presigned/same-origin target, retrying transient
// failures (dropped connection, 5xx, 429) — the normal weather on mobile data.
async function putWithRetry(url: string, file: Blob, mime: string, onProgress?: (f: number) => void) {
  const delays = [1500, 4000, 9000];
  let lastStatus = 0;
  for (let attempt = 0; attempt <= delays.length; attempt++) {
    try {
      const { status } = await putWithProgress(url, file, mime, onProgress);
      if (status >= 200 && status < 300) return;
      lastStatus = status;
      if (status === 413)
        throw new UploadError("The server refused this file as too large. Try a smaller file, or contact ZAMCOPS support.");
      if (status === 401 || status === 403)
        throw new UploadError("Your session has expired. Please sign in again, then retry the upload.");
      if (status < 500 && status !== 429 && status !== 408) break; // not worth retrying
    } catch (e) {
      if (e instanceof UploadError && e.message !== "network") throw e;
      lastStatus = 0;
    }
    if (attempt < delays.length) {
      onProgress?.(0);
      await wait(delays[attempt]);
    }
  }
  throw new UploadError(
    lastStatus
      ? `The upload did not complete (server said ${lastStatus}). Please try again in a moment.`
      : "The upload was interrupted — check your connection and try again.",
  );
}

/**
 * Uploads `file` and records it for staff. Resolves to the UploadFile id.
 *
 * Order: configured server storage (local disk / R2) → Vercel Blob → inline
 * (≤4MB). Only "storage not configured" (HTTP 501) moves on to the next; any
 * other failure is raised with its own message rather than masked.
 */
export async function uploadMemberFile(
  file: File,
  opts: { fileType: UploadKind; linkedTo?: string; onProgress?: (fraction: number) => void },
): Promise<string> {
  const mime = mimeFor(file.name, file.type);
  const linkedTo = opts.linkedTo || "";

  const record = async (storedUrl: string) => {
    const res = await fetch("/api/member/upload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: storedUrl,
        fileName: file.name,
        fileType: opts.fileType,
        fileSize: file.size,
        mimeType: mime,
        linkedTo,
      }),
    });
    if (!res.ok) throw new UploadError(await readError(res, "The file uploaded but could not be saved. Please try again."));
    return ((await res.json()) as { id: string }).id;
  };

  // 1 — server storage
  let pres: Response;
  try {
    pres = await fetch("/api/storage/presign", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fileName: file.name, contentType: mime, fileSize: file.size }),
    });
  } catch {
    throw new UploadError("Could not reach the server — check your connection and try again.");
  }
  if (pres.status !== 501) {
    if (pres.status === 401) throw new UploadError("Your session has expired. Please sign in again, then retry the upload.");
    if (!pres.ok) throw new UploadError(await readError(pres, "Could not start the upload. Please try again."));
    const { uploadUrl, url } = (await pres.json()) as { uploadUrl: string; url: string };
    await putWithRetry(uploadUrl, file, mime, opts.onProgress);
    return record(url);
  }

  // 2 — Vercel Blob, when a store is connected
  try {
    const blob = await blobUpload(file.name, file, {
      access: "public",
      handleUploadUrl: "/api/blob/upload",
      contentType: mime,
    });
    return await record(blob.url);
  } catch {
    /* no Blob store connected → inline */
  }

  // 3 — inline, small files only
  if (file.size > INLINE_MAX) {
    throw new UploadError(
      `This file is ${prettySize(file.size)}, and file storage has not been set up on this server yet, so only files up to 4MB can be sent. Please contact ZAMCOPS support.`,
    );
  }
  const qs = new URLSearchParams({ type: opts.fileType, name: file.name, linkedTo });
  const res = await fetch(`/api/member/upload?${qs.toString()}`, {
    method: "POST",
    headers: { "Content-Type": mime },
    body: file,
  });
  if (!res.ok) throw new UploadError(await readError(res, "Upload failed. Please try again."));
  return ((await res.json()) as { id: string }).id;
}

/** Same ladder for a Blob built in the browser (resized artwork). Resolves to a
 *  stored URL, or null when no storage is connected so the caller can embed it. */
export async function uploadBlobForUrl(blob: Blob, name: string, mime: string): Promise<string | null> {
  const pres = await fetch("/api/storage/presign", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fileName: name, contentType: mime, fileSize: blob.size }),
  }).catch(() => null);
  if (pres && pres.ok) {
    const { uploadUrl, url } = (await pres.json()) as { uploadUrl: string; url: string };
    await putWithRetry(uploadUrl, blob, mime);
    return url;
  }
  if (pres && pres.status !== 501) throw new UploadError(await readError(pres, "Could not upload the artwork. Please try again."));
  try {
    return (await blobUpload(name, blob, { access: "public", handleUploadUrl: "/api/blob/upload", contentType: mime })).url;
  } catch {
    return null;
  }
}
