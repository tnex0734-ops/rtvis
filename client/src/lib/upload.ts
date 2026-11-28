/**
 * Chunked video upload.
 *
 * The hosting gateway rejects request bodies over ~32 MB, so videos are sent as a sequence of
 * small PUT requests (8 MB by default, size chosen by the server) and then "finished", which
 * attaches the file to an upload camera and starts the analysis. Each chunk is retried a few
 * times on network errors and 5xx/429 responses; a retried chunk that the server already stored
 * is acknowledged without being written twice. If the server lost the upload (it restarted),
 * the user is told to start again.
 */
import { ApiError, api, tokenStore } from "./api";

export interface UploadState {
  upload_id: string;
  filename: string;
  size: number;
  chunk_size: number;
  total_chunks: number;
  received_bytes: number;
  next_index: number;
  complete: boolean;
  max_bytes?: number;
}

export interface UploadProgress {
  /** 0–1 across the whole file. */
  fraction: number;
  sentBytes: number;
  totalBytes: number;
  phase: "starting" | "uploading" | "retrying" | "finishing";
  /** Set while waiting to retry a chunk. */
  attempt?: number;
}

export interface ChunkedUploadOptions {
  file: File;
  /** Display name for the new video entry (defaults to the file name on the server). */
  name?: string;
  loopVideo?: boolean;
  /** Replace the video of an existing upload camera instead of creating one. */
  cameraId?: string;
  /** Start the analysis when the upload finishes (default true). */
  start?: boolean;
  onProgress?: (progress: UploadProgress) => void;
  signal?: AbortSignal;
  /** Attempts per chunk, including the first (default 4). */
  maxAttempts?: number;
}

const RETRYABLE = new Set([0, 408, 429, 500, 502, 503, 504]);
const LOST_UPLOAD = "The upload was interrupted because the server restarted. Choose the file again to restart the upload.";

function abortError(): DOMException {
  return new DOMException("Upload cancelled", "AbortError");
}

function wait(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(abortError());
    const timer = window.setTimeout(resolve, ms);
    signal?.addEventListener(
      "abort",
      () => {
        window.clearTimeout(timer);
        reject(abortError());
      },
      { once: true },
    );
  });
}

/** PUT one chunk with XHR so progress inside the chunk can be reported. */
function putChunk(
  url: string,
  blob: Blob,
  onBytes: (loaded: number) => void,
  signal?: AbortSignal,
): Promise<UploadState> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(abortError());
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    const token = tokenStore.get();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.timeout = 180_000;
    xhr.upload.onprogress = (event) => event.lengthComputable && onBytes(event.loaded);
    const onAbort = () => xhr.abort();
    signal?.addEventListener("abort", onAbort, { once: true });
    const done = () => signal?.removeEventListener("abort", onAbort);
    xhr.onabort = () => {
      done();
      reject(abortError());
    };
    xhr.onerror = () => {
      done();
      reject(new ApiError(0, "The connection dropped while uploading."));
    };
    xhr.ontimeout = () => {
      done();
      reject(new ApiError(408, "The server took too long to answer."));
    };
    xhr.onload = () => {
      done();
      let data: { detail?: string } | UploadState | null = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* non-JSON body, e.g. a gateway error page */
      }
      if (xhr.status >= 200 && xhr.status < 300) return resolve(data as UploadState);
      if (xhr.status === 401) {
        tokenStore.clear();
        window.dispatchEvent(new CustomEvent("rtvis:session-expired", { detail: (data as { detail?: string })?.detail }));
      }
      const detail = (data as { detail?: string } | null)?.detail;
      reject(new ApiError(xhr.status, typeof detail === "string" ? detail : `Upload failed (${xhr.status}).`));
    };
    xhr.send(blob);
  });
}

/**
 * Upload ``file`` in chunks and finish it. Resolves with the server's response to ``finish``
 * (the upload camera). Rejects with an ``ApiError`` (or an ``AbortError`` when cancelled).
 */
export async function chunkedUpload<T>(options: ChunkedUploadOptions): Promise<T> {
  const { file, signal, onProgress } = options;
  const maxAttempts = Math.max(1, options.maxAttempts ?? 4);
  const report = (sentBytes: number, phase: UploadProgress["phase"], attempt?: number) =>
    onProgress?.({ fraction: file.size ? Math.min(1, sentBytes / file.size) : 1, sentBytes, totalBytes: file.size, phase, attempt });

  report(0, "starting");
  let state = await api.post<UploadState>("/api/analyze/uploads", {
    filename: file.name,
    size: file.size,
    name: options.name || undefined,
    loop_video: options.loopVideo ?? false,
    camera_id: options.cameraId || undefined,
  });
  const id = state.upload_id;
  const base = `/api/analyze/uploads/${encodeURIComponent(id)}`;

  try {
    while (!state.complete) {
      const index = state.next_index;
      const startByte = index * state.chunk_size;
      const chunk = file.slice(startByte, Math.min(file.size, startByte + state.chunk_size));
      let attempt = 1;
      for (;;) {
        if (signal?.aborted) throw abortError();
        try {
          state = await putChunk(`${base}/chunks/${index}`, chunk, (loaded) => report(startByte + loaded, "uploading"), signal);
          report(state.received_bytes, "uploading");
          break;
        } catch (error) {
          if (!(error instanceof ApiError)) throw error;
          if (error.status === 404) throw new ApiError(404, LOST_UPLOAD);
          if (error.status === 409) {
            // Out of step with the server (e.g. a reply was lost): ask where it is and carry on.
            state = await api.get<UploadState>(base);
            break;
          }
          if (!RETRYABLE.has(error.status) && error.status !== 400) throw error;
          if (attempt >= maxAttempts) {
            throw new ApiError(error.status, `${error.detail} Upload stopped after ${maxAttempts} attempts at ${Math.round((startByte / file.size) * 100)}%. Check your connection and try again.`);
          }
          report(startByte, "retrying", attempt);
          await wait(Math.min(8000, 1000 * 2 ** (attempt - 1)), signal);
          attempt += 1;
          // The chunk may have been stored even though the reply was lost.
          try {
            state = await api.get<UploadState>(base);
          } catch (statusError) {
            if (statusError instanceof ApiError && statusError.status === 404) throw new ApiError(404, LOST_UPLOAD);
          }
          if (state.next_index !== index || state.complete) break;
        }
      }
    }
    report(file.size, "finishing");
    return await api.post<T>(`${base}/finish`, { start: options.start ?? true });
  } catch (error) {
    // Free the server-side part file; ignore failures (the server also expires it).
    if (!(error instanceof ApiError && error.status === 404)) void api.del(base).catch(() => undefined);
    throw error;
  }
}

/** "12.3 MB" style sizes for progress text. */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 100 ? 0 : 1)} ${units[unit]}`;
}
