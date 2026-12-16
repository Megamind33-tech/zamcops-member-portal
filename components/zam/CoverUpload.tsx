"use client";

import React, { useRef, useState } from "react";
import { uploadBlobForUrl } from "@/lib/uploadClient";
import { IMAGE_EXTENSIONS, isImageFile } from "@/lib/uploadTypes";
import { ImagePlus, Trash2, Loader2 } from "lucide-react";

// Resize an image to fit within `max`px (keeping aspect — no crop, so the full
// artwork is preserved) onto a canvas.
function resizeToCanvas(file: File, max = 1200, quality = 0.85): Promise<{ canvas: HTMLCanvasElement; quality: number }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Could not read the file."));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error("That file is not a valid image."));
      img.onload = () => {
        const scale = Math.min(1, max / Math.max(img.width, img.height));
        const w = Math.round(img.width * scale);
        const h = Math.round(img.height * scale);
        const canvas = document.createElement("canvas");
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext("2d");
        if (!ctx) return reject(new Error("Canvas not supported."));
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, w, h);
        ctx.drawImage(img, 0, 0, w, h);
        resolve({ canvas, quality });
      };
      img.src = reader.result as string;
    };
    reader.readAsDataURL(file);
  });
}

// Resized artwork goes to storage when it is connected, else is embedded as a
// compact JPEG. A storage hiccup must not block the submission, so any failure
// here falls back to the embedded copy rather than refusing the cover.
async function processCover(file: File): Promise<string> {
  const { canvas, quality } = await resizeToCanvas(file);
  const blob: Blob | null = await new Promise((res) => canvas.toBlob((b) => res(b), "image/jpeg", quality));
  if (blob) {
    const stored = await uploadBlobForUrl(blob, `cover-${Date.now()}.jpg`, "image/jpeg").catch(() => null);
    if (stored) return stored;
  }
  return canvas.toDataURL("image/jpeg", quality);
}

export function CoverUpload({
  label,
  hint,
  value,
  onChange,
}: {
  label: string;
  hint?: string;
  value?: string;
  onChange: (dataUrl: string) => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const pick = async (file: File | undefined | null) => {
    if (!file) return;
    setError("");
    if (!isImageFile(file.name, file.type)) return setError("Please choose an image file (JPG, PNG…).");
    if (file.size > 15 * 1024 * 1024) return setError("Image is too large (max 15MB).");
    setBusy(true);
    try {
      onChange(await processCover(file));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not process the image.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <span className="mb-1.5 block text-sm font-semibold text-zam-ink">{label}</span>
      <div className="flex items-start gap-3">
        <button
          type="button"
          onClick={() => ref.current?.click()}
          className="group relative grid h-40 w-40 shrink-0 place-items-center overflow-hidden rounded-xl border-2 border-dashed border-zam-line bg-[#2c241c] text-white/70 transition hover:border-zam-orange/60"
        >
          {value ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={value} alt={label} className="h-full w-full object-cover" />
          ) : busy ? (
            <Loader2 className="h-6 w-6 animate-spin" />
          ) : (
            <ImagePlus className="h-6 w-6" />
          )}
          {value && (
            <span className="absolute inset-0 hidden place-items-center bg-zam-ink/45 text-white group-hover:grid">
              <ImagePlus className="h-5 w-5" />
            </span>
          )}
        </button>

        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => ref.current?.click()}
              disabled={busy}
              className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-zam-line bg-white px-3 text-sm font-semibold text-zam-ink transition hover:bg-zam-canvas disabled:opacity-50"
            >
              <ImagePlus className="h-4 w-4" /> {value ? "Replace" : "Upload"}
            </button>
            {value && (
              <button
                type="button"
                onClick={() => onChange("")}
                disabled={busy}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl px-2.5 text-sm font-semibold text-zam-muted transition hover:bg-red-50 hover:text-zam-red disabled:opacity-50"
              >
                <Trash2 className="h-4 w-4" /> Remove
              </button>
            )}
          </div>
          {hint && <p className="mt-1.5 text-xs text-zam-muted">{hint}</p>}
          {error && <p className="mt-1 text-xs text-zam-red">{error}</p>}
        </div>
      </div>

      <input
        ref={ref}
        type="file"
        accept={`image/*,${IMAGE_EXTENSIONS.map((e) => `.${e}`).join(",")}`}
        className="hidden"
        onChange={(e) => {
          pick(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
    </div>
  );
}
