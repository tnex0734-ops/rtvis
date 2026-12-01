import clsx from "clsx";
import { VideoOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { wsUrl } from "../lib/api";
import { className as classLabel } from "../lib/format";
import type { CameraRuntime, FrameMeta, OverlayDetection } from "../lib/types";

const COLORS = {
  matched: "#c5f277",
  unknown: "#e4e8e6",
  pending: "#98a1a7",
  object: "#6cc4d9",
  weapon: "#f97316",
};

export interface OverlayViewport {
  offsetX: number;
  offsetY: number;
  width: number;
  height: number;
  canvasWidth: number;
  canvasHeight: number;
  mirrored?: boolean;
}

function parsePositionToken(token: string | undefined, fallback: number): number {
  if (!token) return fallback;
  if (token === "left" || token === "top") return 0;
  if (token === "center") return 0.5;
  if (token === "right" || token === "bottom") return 1;
  if (token.endsWith("%")) {
    const val = Number.parseFloat(token);
    return Number.isFinite(val) ? Math.max(0, Math.min(1, val / 100)) : fallback;
  }
  return fallback;
}

/**
 * Compute the rendered video rectangle inside a `<video>` element, accounting for intrinsic
 * `videoWidth`/`videoHeight`, CSS `object-fit` (`contain`/`cover`/`fill`/`none`/`scale-down`),
 * `object-position` (cropping or letterboxing), and optional horizontal mirroring.
 */
export function computeVideoViewport(video: HTMLVideoElement, mirrored = false): OverlayViewport | null {
  const vw = video.videoWidth;
  const vh = video.videoHeight;
  const cw = video.clientWidth;
  const ch = video.clientHeight;
  if (vw <= 0 || vh <= 0 || cw <= 0 || ch <= 0) return null;

  const style = getComputedStyle(video);
  const fit = style.objectFit || "fill";
  const [px, py] = (style.objectPosition || "50% 50%").trim().split(/\s+/);
  const posX = parsePositionToken(px, 0.5);
  const posY = parsePositionToken(py, 0.5);

  let drawW = cw;
  let drawH = ch;
  if (fit === "contain" || fit === "scale-down") {
    const rawScale = Math.min(cw / vw, ch / vh);
    const scale = fit === "scale-down" ? Math.min(1, rawScale) : rawScale;
    drawW = vw * scale;
    drawH = vh * scale;
  } else if (fit === "cover") {
    const scale = Math.max(cw / vw, ch / vh);
    drawW = vw * scale;
    drawH = vh * scale;
  } else if (fit === "none") {
    drawW = vw;
    drawH = vh;
  }

  return {
    offsetX: (cw - drawW) * posX,
    offsetY: (ch - drawH) * posY,
    width: drawW,
    height: drawH,
    canvasWidth: cw,
    canvasHeight: ch,
    mirrored,
  };
}

export function mapNormalizedBox(
  bbox: [number, number, number, number],
  vp: OverlayViewport,
): [number, number, number, number] {
  const [rawX1, y1, rawX2, y2] = bbox;
  const x1 = vp.mirrored ? 1 - rawX2 : rawX1;
  const x2 = vp.mirrored ? 1 - rawX1 : rawX2;
  return [
    vp.offsetX + x1 * vp.width,
    vp.offsetY + y1 * vp.height,
    vp.offsetX + x2 * vp.width,
    vp.offsetY + y2 * vp.height,
  ];
}

function colorFor(d: OverlayDetection): string {
  if (d.kind === "weapon") return COLORS.weapon;
  if (d.class !== "person") return COLORS.object;
  if (d.identity_status === "matched") return COLORS.matched;
  if (d.identity_status === "unknown") return COLORS.unknown;
  return COLORS.pending;
}

function faceLabelFor(d: OverlayDetection): string[] {
  if (d.identity_status === "matched" && d.identity) {
    return [`Registered: ${d.identity.name} · ${Math.round(d.identity.similarity * 100)}%`];
  }
  if (d.identity_status === "unknown") return ["Unknown Face"];
  if (d.identity_status === "no_face") {
    return [`${d.track_number !== null ? `#${d.track_number} ` : ""}Person · face not visible`];
  }
  return [`${d.track_number !== null ? `#${d.track_number} ` : ""}Detecting face…`];
}

function labelFor(d: OverlayDetection): string[] {
  if (d.kind === "weapon") {
    const label = d.label ?? classLabel(d.class);
    return [`Possible ${label} · ${Math.round(d.confidence * 100)}%`, "Verify · human review"];
  }
  if (d.class !== "person") {
    return [`${d.track_number !== null ? `#${d.track_number} ` : ""}${classLabel(d.class)} · ${Math.round(d.confidence * 100)}%`];
  }
  return faceLabelFor(d);
}

function drawLabelBox(
  ctx: CanvasRenderingContext2D,
  lines: string[],
  bx: number,
  by: number,
  color: string,
  vp: OverlayViewport,
  scale: number,
) {
  const pad = 4 * scale;
  const lh = 15 * scale;
  const tw = Math.max(...lines.map((l) => ctx.measureText(l).width)) + pad * 2 + 2 * scale;
  const th = lines.length * lh + pad;
  const minX = Math.max(0, vp.offsetX);
  const maxX = Math.min(vp.canvasWidth, vp.offsetX + vp.width) - tw;
  const tx = Math.max(minX, Math.min(maxX, bx));
  const minY = Math.max(0, vp.offsetY);
  const maxY = Math.min(vp.canvasHeight, vp.offsetY + vp.height) - th;
  const ty = Math.max(minY, Math.min(maxY, by - th >= minY ? by - th : by));
  ctx.fillStyle = "rgba(11,13,14,0.84)";
  ctx.fillRect(tx, ty, tw, th);
  ctx.fillStyle = color;
  ctx.fillRect(tx, ty, 3 * scale, th);
  lines.forEach((line, i) => {
    ctx.fillStyle = i === 0 ? "#f3f5f2" : color;
    ctx.fillText(line, tx + pad + 2 * scale, ty + pad / 2 + i * lh);
  });
}

export function drawOverlay(ctx: CanvasRenderingContext2D, meta: FrameMeta, vp: OverlayViewport) {
  const scale = Math.max(0.85, vp.width / 960);
  ctx.font = `${12 * scale}px "IBM Plex Mono", monospace`;
  ctx.textBaseline = "top";
  for (const d of meta.detections) {
    const color = colorFor(d);
    const [bx1, by1, bx2, by2] = mapNormalizedBox(d.bbox, vp);
    const bw = bx2 - bx1;
    const bh = by2 - by1;

    if (d.class === "person" && d.kind !== "weapon" && d.face_bbox) {
      // Subtle outer track outline when we have a dedicated face box (unless bbox === face_bbox).
      const [fx1, fy1, fx2, fy2] = mapNormalizedBox(d.face_bbox, vp);
      const fw = fx2 - fx1;
      const fh = fy2 - fy1;
      if (Math.abs(bw - fw) > 6 || Math.abs(bh - fh) > 6) {
        ctx.lineWidth = 1.2 * scale;
        ctx.strokeStyle = color;
        ctx.setLineDash([4 * scale, 4 * scale]);
        ctx.strokeRect(bx1, by1, bw, bh);
        ctx.setLineDash([]);
      }
      ctx.lineWidth = 2.4 * scale;
      ctx.strokeStyle = color;
      ctx.setLineDash(d.confirmed || d.identity_status === "matched" || d.identity_status === "unknown" ? [] : [6 * scale, 4 * scale]);
      ctx.strokeRect(fx1, fy1, fw, fh);
      ctx.setLineDash([]);
      drawLabelBox(ctx, faceLabelFor(d), fx1, fy1, color, vp, scale);
      continue;
    }

    ctx.lineWidth = d.kind === "weapon" ? 3 * scale : 2 * scale;
    ctx.strokeStyle = color;
    ctx.setLineDash(d.confirmed ? [] : [6 * scale, 4 * scale]);
    ctx.strokeRect(bx1, by1, bw, bh);
    ctx.setLineDash([]);
    drawLabelBox(ctx, labelFor(d), bx1, by1, color, vp, scale);

    if (d.kind === "weapon" && d.alerted) {
      const markerPad = 3 * scale;
      const markerWidth = ctx.measureText("ALERT").width + markerPad * 2;
      const markerHeight = 14 * scale;
      const markerX = Math.max(0, Math.min(vp.canvasWidth - markerWidth, bx1 + bw - markerWidth));
      const markerY = Math.max(0, by1);
      ctx.fillStyle = color;
      ctx.fillRect(markerX, markerY, markerWidth, markerHeight);
      ctx.fillStyle = "#0b0d0e";
      ctx.fillText("ALERT", markerX + markerPad, markerY + 1.5 * scale);
    }
  }
  if (meta.mode === "demo") {
    const text = "DEMO · scripted generator — not model output";
    ctx.font = `600 ${13 * scale}px Inter, sans-serif`;
    const tw = ctx.measureText(text).width + 20 * scale;
    ctx.fillStyle = "rgba(242,184,75,0.92)";
    ctx.fillRect(vp.offsetX + vp.width - tw - 12 * scale, vp.offsetY + 12 * scale, tw, 24 * scale);
    ctx.fillStyle = "#0b0d0e";
    ctx.fillText(text, vp.offsetX + vp.width - tw - 2 * scale, vp.offsetY + 17 * scale);
  }
}

function clock(seconds?: number | null): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return "—";
  const total = Math.max(0, Math.round(seconds));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

export interface ViewerState {
  connection: "connecting" | "open" | "closed";
  meta: FrameMeta | null;
  status: (Partial<CameraRuntime> & { state?: string }) | null;
}

/** Subscribes to `/ws/cameras/{id}/stream` and paints JPEG frames with model overlays. */
export function LiveViewer({
  cameraId,
  className,
  onUpdate,
  compact,
  idleMessage,
  headless = false,
}: {
  cameraId: string;
  className?: string;
  onUpdate?: (state: ViewerState) => void;
  compact?: boolean;
  /** Shown instead of "Camera is not running" / "Video finished" (e.g. on the Analyse page). */
  idleMessage?: string;
  /** Subscribe to stream metadata/status without decoding JPEG frames onto a visible canvas. */
  headless?: boolean;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [state, setState] = useState<ViewerState>({ connection: "connecting", meta: null, status: null });
  const onUpdateRef = useRef(onUpdate);
  onUpdateRef.current = onUpdate;
  const headlessRef = useRef(headless);
  headlessRef.current = headless;

  useEffect(() => {
    onUpdateRef.current?.(state);
  }, [state]);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let cancelled = false;
    let pendingMeta: FrameMeta | null = null;
    let queued: { meta: FrameMeta; blob: Blob } | null = null;
    let retry: number | undefined;
    let attempt = 0;
    let rendering = false;

    const pump = async () => {
      if (rendering) return;
      rendering = true;
      try {
        while (queued && !cancelled) {
          const next = queued;
          queued = null;
          try {
            const bitmap = await createImageBitmap(next.blob);
            if (cancelled) {
              bitmap.close();
              break;
            }
            const canvas = canvasRef.current;
            if (canvas) {
              if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
                canvas.width = bitmap.width;
                canvas.height = bitmap.height;
              }
              const ctx = canvas.getContext("2d");
              if (ctx) {
                ctx.drawImage(bitmap, 0, 0);
                drawOverlay(ctx, next.meta, {
                  offsetX: 0,
                  offsetY: 0,
                  width: bitmap.width,
                  height: bitmap.height,
                  canvasWidth: bitmap.width,
                  canvasHeight: bitmap.height,
                });
              }
            }
            bitmap.close();
            setState((s) => ({ ...s, meta: next.meta, status: null }));
          } catch {
            /* skip undecodable frame */
          }
        }
      } finally {
        rendering = false;
      }
    };

    const connect = async () => {
      setState((s) => ({ ...s, connection: "connecting" }));
      try {
        const url = await wsUrl(`/ws/cameras/${cameraId}/stream`);
        if (cancelled) return;
        socket = new WebSocket(url);
        socket.binaryType = "blob";
      } catch {
        scheduleRetry();
        return;
      }
      socket.onopen = () => {
        attempt = 0;
        setState((s) => ({ ...s, connection: "open" }));
      };
      socket.onmessage = (event) => {
        if (typeof event.data === "string") {
          const message = JSON.parse(event.data);
          if (message.type === "frame") {
            pendingMeta = message as FrameMeta;
          } else if (message.type === "status") {
            pendingMeta = null;
            queued = null;
            setState((s) => ({ ...s, status: message, meta: message.state === "stopped" ? null : s.meta }));
          }
          return;
        }
        const meta = pendingMeta;
        pendingMeta = null;
        if (!meta) return;
        if (headlessRef.current) {
          setState((s) => ({ ...s, meta, status: null }));
          return;
        }
        queued = { meta, blob: event.data as Blob };
        void pump();
      };
      socket.onclose = () => {
        if (cancelled) return;
        pendingMeta = null;
        queued = null;
        setState({ connection: "closed", meta: null, status: null });
        scheduleRetry();
      };
      socket.onerror = () => socket?.close();
    };

    const scheduleRetry = () => {
      attempt += 1;
      retry = window.setTimeout(connect, Math.min(10000, 800 * 2 ** Math.min(attempt, 4)));
    };

    connect();
    return () => {
      cancelled = true;
      window.clearTimeout(retry);
      socket?.close();
    };
  }, [cameraId]);

  if (headless) return null;

  const hasFrame = !!state.meta;
  const message =
    state.connection !== "open"
      ? "Connecting to stream…"
      : state.status?.state === "stopped" || !state.status
        ? idleMessage ?? "Camera is not running"
        : state.status.state === "waiting_for_browser"
          ? "Waiting for browser camera frames"
          : state.status.state === "loading_models"
            ? "Loading AI models…"
            : state.status.state === "error"
              ? state.status.message ?? "Camera error"
              : state.status.state === "completed"
                ? idleMessage ?? "Video finished"
                : state.status.message ?? "Waiting for frames…";

  return (
    <div className={clsx("viewfinder relative overflow-hidden rounded-lg border border-ink-700 bg-black", className)}>
      <canvas ref={canvasRef} className={clsx("block h-full w-full object-contain", !hasFrame && "invisible")} aria-label="Live camera view with detection overlays" role="img" />
      {(!hasFrame || state.status) && (
        <div className={clsx("absolute inset-0 flex flex-col items-center justify-center gap-2 text-center", hasFrame ? "bg-black/55" : "bg-ink-950")}>
          <VideoOff className="size-6 text-ink-400" />
          <p className={clsx("px-4 text-ink-300", compact ? "text-[12px]" : "text-[13px]")}>{message}</p>
        </div>
      )}
      {typeof state.meta?.progress?.percent === "number" && (
        <div className="absolute inset-x-0 bottom-0 bg-ink-950/85 px-3 py-2" aria-label={`Video progress ${clock(state.meta.progress.position_seconds)} of ${clock(state.meta.progress.duration_seconds)}`}>
          <div className="h-1 overflow-hidden rounded-full bg-ink-700" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.max(0, Math.min(100, state.meta.progress.percent))}>
            <div className="h-full rounded-full bg-signal-400 transition-[width]" style={{ width: `${Math.max(0, Math.min(100, state.meta.progress.percent))}%` }} />
          </div>
          <div className="mt-1 text-right font-mono text-[10.5px] text-ink-200">
            {clock(state.meta.progress.position_seconds)} / {clock(state.meta.progress.duration_seconds)}
          </div>
        </div>
      )}
    </div>
  );
}
