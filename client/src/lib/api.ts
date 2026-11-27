// Thin fetch wrapper. All URLs are relative so the app works behind the Preview proxy and
// when FastAPI serves the built bundle. Bearer tokens live in sessionStorage (per tab).

const TOKEN_KEY = "rtvis.token";

export class ApiError extends Error {
  status: number;
  detail: string;
  fields: { field: string | null; message: string }[];

  constructor(status: number, detail: string, fields: { field: string | null; message: string }[] = []) {
    super(detail);
    this.status = status;
    this.detail = detail;
    this.fields = fields;
  }
}

export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token: string) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

type QueryValue = string | number | boolean | null | undefined | (string | number)[];
export type Query = Record<string, QueryValue>;

export function buildQuery(query?: Query): string {
  if (!query) return "";
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => params.append(key, String(v)));
    else params.append(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

interface RequestOptions {
  query?: Query;
  body?: unknown;
  form?: FormData;
  signal?: AbortSignal;
}

function authHeaders(): Record<string, string> {
  const token = tokenStore.get();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function parseError(response: Response): Promise<ApiError> {
  let detail = `${response.status} ${response.statusText || "Request failed"}`;
  let fields: { field: string | null; message: string }[] = [];
  try {
    const data = await response.json();
    if (typeof data?.detail === "string") detail = data.detail;
    if (Array.isArray(data?.errors)) fields = data.errors;
  } catch {
    /* non-JSON error body */
  }
  if (response.status === 401 && tokenStore.get()) {
    tokenStore.clear();
    window.dispatchEvent(new CustomEvent("rtvis:session-expired", { detail }));
  }
  if (response.status === 429) {
    const retry = response.headers.get("Retry-After");
    if (retry) detail = `${detail} Try again in about ${Math.ceil(Number(retry) / 60)} minute(s).`;
  }
  return new ApiError(response.status, detail, fields);
}

export async function request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { ...authHeaders() };
  let body: BodyInit | undefined;
  if (options.form) body = options.form;
  else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  let response: Response;
  try {
    response = await fetch(`${path}${buildQuery(options.query)}`, { method, headers, body, signal: options.signal });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiError(0, "Cannot reach the RTVIS server. Check that the backend is running.");
  }
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  const type = response.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? await response.json() : await response.text()) as T;
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => request<T>("GET", path, { query, signal }),
  post: <T>(path: string, body?: unknown, query?: Query) => request<T>("POST", path, { body, query }),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, { body }),
  del: <T>(path: string, query?: Query) => request<T>("DELETE", path, { query }),
  upload: <T>(path: string, form: FormData) => request<T>("POST", path, { form }),
};

/** Fetches a protected binary resource and returns an object URL (caller revokes it). */
export async function fetchBlobUrl(path: string, signal?: AbortSignal): Promise<string | null> {
  const response = await fetch(path, { headers: authHeaders(), signal });
  if (response.status === 404) return null;
  if (!response.ok) throw await parseError(response);
  return URL.createObjectURL(await response.blob());
}

/** Downloads a protected file (CSV/PDF) with the session token and saves it. */
export async function downloadFile(path: string, query?: Query, fallbackName = "download"): Promise<void> {
  const response = await fetch(`${path}${buildQuery(query)}`, { headers: authHeaders() });
  if (!response.ok) throw await parseError(response);
  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = match?.[1] ?? fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Multipart upload via XHR so large videos can report progress (0–1). */
export function uploadWithProgress<T>(path: string, form: FormData, onProgress: (fraction: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", path);
    const token = tokenStore.get();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onerror = () => reject(new ApiError(0, "Upload failed: the server could not be reached."));
    xhr.onload = () => {
      let data: unknown = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* ignore */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data as T);
      else {
        const body = data as { detail?: string; errors?: { field: string | null; message: string }[] } | null;
        if (xhr.status === 401) {
          tokenStore.clear();
          window.dispatchEvent(new CustomEvent("rtvis:session-expired", { detail: body?.detail }));
        }
        reject(new ApiError(xhr.status, body?.detail ?? `Upload failed (${xhr.status}).`, body?.errors ?? []));
      }
    };
    xhr.send(form);
  });
}

/** One-time WebSocket ticket so the bearer token never appears in a URL. */
export async function wsUrl(path: string): Promise<string> {
  const { ticket } = await api.post<{ ticket: string; expires_in: number }>("/api/auth/ws-ticket");
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}${path}?ticket=${encodeURIComponent(ticket)}`;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail;
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

/** Fetches a protected file (for example a bundled sample) and wraps it as a File for uploads. */
export async function fetchFile(path: string, filename: string): Promise<File> {
  const response = await fetch(path, { headers: authHeaders() });
  if (!response.ok) throw await parseError(response);
  const blob = await response.blob();
  return new File([blob], filename, { type: blob.type || "application/octet-stream" });
}
