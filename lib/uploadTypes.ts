// What a member may upload, in one place for the browser and the server.
//
// Phones are the main reason this exists. Android and some iOS browsers hand
// over many perfectly good files with NO mime type (or "application/octet-stream")
// — .m4a, .aac, .amr, .flac, .opus, .docx from a file manager. Judging only by
// `file.type` turned those into "please choose an audio file" on the member's
// side and "Unsupported file type" on the server's, which is how members came
// to be refused for files that were fine. So the extension counts too.

export const AUDIO_EXTENSIONS = [
  "mp3", "wav", "m4a", "aac", "flac", "ogg", "oga", "opus", "amr", "wma", "aif", "aiff", "caf", "mp4", "3gp",
] as const;
export const IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp", "heic", "heif", "gif"] as const;
export const DOCUMENT_EXTENSIONS = ["pdf", "doc", "docx", "rtf", "txt", "odt"] as const;

// Value for an <input accept>: mime wildcards plus extensions, so a picker that
// filters by mime still offers files the phone could not label.
export const AUDIO_ACCEPT = `audio/*,${AUDIO_EXTENSIONS.map((e) => `.${e}`).join(",")}`;
export const DOCUMENT_ACCEPT = `application/pdf,image/*,${DOCUMENT_EXTENSIONS.map((e) => `.${e}`).join(",")}`;

export const extensionOf = (fileName: string): string => {
  const m = /\.([A-Za-z0-9]+)$/.exec(fileName.trim());
  return m ? m[1].toLowerCase() : "";
};

const MIME_BY_EXTENSION: Record<string, string> = {
  mp3: "audio/mpeg", wav: "audio/wav", m4a: "audio/mp4", aac: "audio/aac", flac: "audio/flac",
  ogg: "audio/ogg", oga: "audio/ogg", opus: "audio/ogg", amr: "audio/amr", wma: "audio/x-ms-wma",
  aif: "audio/aiff", aiff: "audio/aiff", caf: "audio/x-caf", mp4: "audio/mp4", "3gp": "audio/3gpp",
  jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp", heic: "image/heic",
  heif: "image/heif", gif: "image/gif",
  pdf: "application/pdf", doc: "application/msword",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  rtf: "application/rtf", txt: "text/plain", odt: "application/vnd.oasis.opendocument.text",
};

/** The mime type to send: the browser's own when it gave a real one, else one
 *  worked out from the extension, else the generic binary type. */
export function mimeFor(fileName: string, reported?: string): string {
  const r = (reported || "").trim().toLowerCase();
  if (r && r !== "application/octet-stream") return r;
  return MIME_BY_EXTENSION[extensionOf(fileName)] || "application/octet-stream";
}

export const isAudioFile = (fileName: string, mime?: string): boolean =>
  (mime || "").toLowerCase().startsWith("audio/") || (AUDIO_EXTENSIONS as readonly string[]).includes(extensionOf(fileName));

export const isImageFile = (fileName: string, mime?: string): boolean =>
  (mime || "").toLowerCase().startsWith("image/") || (IMAGE_EXTENSIONS as readonly string[]).includes(extensionOf(fileName));

export const isDocumentFile = (fileName: string, mime?: string): boolean => {
  const m = (mime || "").toLowerCase();
  if (isImageFile(fileName, m)) return true;
  if (m === "application/pdf" || m === "application/msword" || m === "application/rtf" || m === "text/plain") return true;
  if (m.startsWith("application/vnd.")) return true;
  return (DOCUMENT_EXTENSIONS as readonly string[]).includes(extensionOf(fileName));
};

/** Server-side gate for the presign route: any audio, image or document, by
 *  mime type or — when the phone reported none — by extension. */
export const isUploadAllowed = (fileName: string, mime?: string): boolean =>
  isAudioFile(fileName, mime) || isDocumentFile(fileName, mime);
