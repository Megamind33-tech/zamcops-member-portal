export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8020";
const TOKEN_KEY = "zamcops_token";

export class ApiError extends Error {
  status: number;
  fields: Record<string, string>;
  constructor(message: string, status: number, fields: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.fields = fields;
  }
}

export const tokenStore = {
  get: () => (typeof window === "undefined" ? null : localStorage.getItem(TOKEN_KEY)),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

async function toError(res: Response): Promise<ApiError> {
  let message = res.statusText || "Something went wrong.";
  const fields: Record<string, string> = {};
  try {
    const body = (await res.json()) as Record<string, unknown>;
    if (typeof body.detail === "string") message = body.detail;
    else {
      const parts: string[] = [];
      for (const [k, v] of Object.entries(body)) {
        const text = Array.isArray(v) ? v.map(String).join(" ") : typeof v === "string" ? v : "";
        if (text) {
          fields[k] = text;
          parts.push(text);
        }
      }
      if (parts.length) message = parts.join(" ");
    }
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(message, res.status, fields);
}

/** Calls /api/zam/<path> (or any /api path when it starts with "/api"). */
export async function api<T>(path: string, init: RequestInit = {}, token = tokenStore.get()): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Token ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const url = path.startsWith("/api") ? path : `/api/zam${path}`;
  const res = await fetch(`${API_URL}${url}`, { ...init, headers });
  if (!res.ok) throw await toError(res);
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export const post = <T,>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
export const patch = <T,>(path: string, body: unknown) => api<T>(path, { method: "PATCH", body: JSON.stringify(body) });
export const upload = <T,>(path: string, form: FormData) => api<T>(path, { method: "POST", body: form });

/** Authenticated file download (PDF / CSV). The token never goes in a URL. */
/** Resolves to a note about anything the server could not include (used by the document pack). */
export async function download(path: string, fallbackName: string): Promise<string> {
  const token = tokenStore.get();
  const res = await fetch(`${API_URL}/api/zam${path}`, { headers: token ? { Authorization: `Token ${token}` } : {} });
  if (!res.ok) throw await toError(res);
  const blob = await res.blob();
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  const missing = res.headers.get("X-Documents-Missing");
  return missing ? decodeURIComponent(missing) : "";
}

/** Open a private staff file in a new tab. Fetched with the token; the token never appears in a URL. */
export async function openFile(path: string): Promise<void> {
  const tab = window.open("", "_blank");
  try {
    const token = tokenStore.get();
    const res = await fetch(`${API_URL}/api/zam${path}`, { headers: token ? { Authorization: `Token ${token}` } : {} });
    if (!res.ok) throw await toError(res);
    const url = URL.createObjectURL(await res.blob());
    if (tab) tab.location.href = url;
    else window.location.href = url;
  } catch (e) {
    tab?.close();
    throw e;
  }
}
