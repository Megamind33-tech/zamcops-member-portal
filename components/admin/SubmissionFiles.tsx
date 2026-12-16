"use client";

import React from "react";
import { Download } from "lucide-react";
import type { UploadFile } from "@/types";
import { linkedUpload, uploadFor } from "@/lib/works";

// One attachment of a submission as staff need it: open it, hear it, download
// it — or be told plainly that the member named a file that never arrived.
// Without this, staff saw only the word "Audio" in a list and could not reach
// the recording at all.

const prettySize = (n?: number) =>
  !n ? "" : n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;

export function FileLine({
  label,
  fileName,
  upload,
  audio,
}: {
  label: string;
  fileName?: string;
  upload?: UploadFile;
  audio?: boolean;
}) {
  if (!fileName) return null;
  if (!upload) {
    return (
      <div className="text-xs">
        <span className="font-semibold text-zam-ink">{label}:</span>{" "}
        <span className="font-semibold text-zam-red">{fileName} — not received</span>
      </div>
    );
  }
  return (
    <div className="text-xs">
      <div className="flex items-center gap-2">
        <span className="font-semibold text-zam-ink">{label}:</span>
        <a
          href={`/api/admin/files/${upload.id}`}
          target="_blank"
          rel="noreferrer"
          className="max-w-[200px] truncate font-semibold text-zam-orange hover:underline"
        >
          {fileName}
        </a>
        <a href={`/api/admin/files/${upload.id}?download=1`} title={`Download ${fileName}`} className="text-zam-muted hover:text-zam-ink">
          <Download size={12} />
        </a>
        {upload.fileSize ? <span className="text-zam-muted">{prettySize(upload.fileSize)}</span> : null}
      </div>
      {audio && <audio controls preload="none" src={`/api/admin/files/${upload.id}`} className="mt-1 h-8 w-full max-w-[280px]" />}
    </div>
  );
}

/** Finds the stored upload behind a file a member lodged: by id when it was
 *  linked at submission, else by the file name and title they typed. */
export function findUpload(
  owner: { ownerId: string; title: string },
  uploads: UploadFile[],
  fileType: UploadFile["fileType"],
  fileName?: string,
  linkedTo?: string,
  link?: { type: "work" | "album" | "single"; id?: string; slot: string },
): UploadFile | undefined {
  const exact = link ? linkedUpload(uploads, link.type, link.id, link.slot) : undefined;
  if (exact) return exact;
  return fileName ? uploadFor(owner, uploads, fileType, fileName, linkedTo) : undefined;
}
