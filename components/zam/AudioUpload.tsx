"use client";

import React, { useRef, useState } from "react";
import { uploadMemberFile } from "@/lib/uploadClient";
import { AUDIO_ACCEPT, isAudioFile } from "@/lib/uploadTypes";
import { Music, UploadCloud, Trash2, Loader2, CheckCircle2 } from "lucide-react";

// Uploads the actual audio file (not just its name) so staff can download and
// play it. The binary is stored on an UploadFile row via /api/member/upload.
export function AudioUpload({
  label,
  hint,
  value,
  onChange,
  onUploaded,
  linkedTo,
}: {
  label: string;
  hint?: string;
  value?: string; // file name once uploaded
  onChange: (fileName: string) => void;
  /** The stored upload's id ("" when removed), so the form can link it to the submission. */
  onUploaded?: (uploadId: string) => void;
  linkedTo?: string;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const [previewUrl, setPreviewUrl] = useState<string>("");
  const [uploadId, setUploadId] = useState<string>("");

  const pick = async (file: File | undefined | null) => {
    if (!file) return;
    setError("");
    // Judge by extension too: phones often report no mime type for .m4a/.aac/.amr.
    if (!isAudioFile(file.name, file.type)) return setError("Please choose an audio file (MP3, WAV, M4A…).");

    setBusy(true);
    setProgress(0);
    try {
      const id = await uploadMemberFile(file, { fileType: "Audio", linkedTo, onProgress: setProgress });
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewUrl(URL.createObjectURL(file));
      setUploadId(id);
      onChange(file.name);
      onUploaded?.(id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (uploadId) {
      await fetch("/api/member/upload", {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: uploadId }),
      }).catch(() => {});
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl("");
    setUploadId("");
    onChange("");
    onUploaded?.("");
  };

  if (value) {
    return (
      <div className="rounded-xl border border-zam-green/30 bg-zam-green-soft p-3">
        <div className="flex items-center gap-3">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white text-zam-green">
            <Music className="h-5 w-5" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-zam-ink">{value}</p>
            <p className="inline-flex items-center gap-1 text-xs text-zam-green">
              <CheckCircle2 className="h-3 w-3" /> Uploaded
            </p>
          </div>
          <button
            type="button"
            onClick={remove}
            className="rounded-lg p-1 text-zam-muted hover:text-zam-red"
            aria-label="Remove audio"
          >
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
        {previewUrl && <audio controls src={previewUrl} className="mt-3 h-9 w-full" />}
      </div>
    );
  }

  return (
    <div>
      <button
        type="button"
        onClick={() => ref.current?.click()}
        disabled={busy}
        className="flex w-full items-center gap-3 rounded-xl border-2 border-dashed border-zam-line bg-zam-canvas p-4 text-left transition hover:border-zam-orange/50 hover:bg-zam-orange-soft/40 disabled:opacity-60"
      >
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white text-zam-muted">
          {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <UploadCloud className="h-5 w-5" />}
        </span>
        <span className="min-w-0">
          <span className="block text-sm font-semibold text-zam-ink">{busy ? (progress > 0 && progress < 1 ? `Uploading… ${Math.round(progress * 100)}%` : "Uploading…") : label}</span>
          <span className="block text-xs text-zam-muted">{hint || "MP3, WAV or M4A"}</span>
        </span>
      </button>
      {error && <p className="mt-1 text-xs text-zam-red">{error}</p>}
      <input
        ref={ref}
        type="file"
        accept={AUDIO_ACCEPT}
        className="hidden"
        onChange={(e) => {
          pick(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
    </div>
  );
}
