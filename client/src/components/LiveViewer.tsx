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
};

function colorFor(d: OverlayDetection): string {
  if (d.class !== "person") return COLORS.object;
  if (d.identity_status === "matched") return COLORS.matched;
  if (d.identity_status === "unknown") return COLORS.unknown;
  return COLORS.pending;
}

function labelFor(d: OverlayDetection): string[] {
  const head = `${d.track_number !== null ? `#${d.track_number} ` : ""}${classLabel(d.class)} ${d.confidence.toFixed(2)}`;
  if (d.class !== "person") return [head];
  if (d.identity_status === "matched" && d.identity)
    return [head, `AI match: ${d.identity.name} (${d.identity.roll_number}) ${d.identity.similarity.toFixed(2)}`];
  if (d.identity_status === "unknown") return [head, "Unknown"];
  if (d.identity_status === "no_face") return [head, "face not visible"];
  return [head, "identifying…"];
}

function drawOverlay(ctx: CanvasRenderingContext2D, meta: FrameMeta, w: number, h: number) {
  const scale = Math.max(1, w / 960);
  ctx.lineWidth = 2 * scale;
  ctx.font = `${12 * scale}px "IBM Plex Mono", monospace`;
  ctx.textBaseline = "top";
  for (const d of meta.detections) {
    const [x1, y1, x2, y2] = d.bbox;
    const bx = x1 * w;
    const by = y1 * h;
    const bw = (x2 - x1) * w;
    const bh = (y2 - y1) * h;
    const color = colorFor(d);
    ctx.strokeStyle = color;
    ctx.setLineDash(d.confirmed ? [] : [6 * scale, 4 * scale]);
    ctx.strokeRect(bx, by, bw, bh);
    ctx.setLineDash([]);
    if (d.face_bbox) {
      const [fx1, fy1, fx2, fy2] = d.face_bbox;
      ctx.lineWidth = 1.2 * scale;
      ctx.strokeRect(fx1 * w, fy1 * h, (fx2 - fx1) * w, (fy2 - fy1) * h);
      ctx.lineWidth = 2 * scale;
    }
    const lines = labelFor(d);
    const pad = 4 * scale;
    const lh = 15 * scale;
    const tw = Math.max(...lines.map((l) => ctx.measureText(l).width)) + pad * 2;
    const th = lines.length * lh + pad;
    const ty = by - th >= 0 ? by - th : by;
    ctx.fillStyle = "rgba(11,13,14,0.82)";
    ctx.fillRect(bx, ty, tw, th);
    ctx.fillStyle = color;
    ctx.fillRect(bx, ty, 3 * scale, th);
    lines.forEach((line, i) => {
      ctx.fillStyle = i === 0 ? "#f3f5f2" : color;
      ctx.fillText(line, bx + pad + 2 * scale, ty + pad / 2 + i * lh);
    });
  }
  if (meta.mode === "demo") {
    const text = "DEMO · scripted generator — not model output";
    ctx.font = `600 ${13 * scale}px Inter, sans-serif`;
    const tw = ctx.measureText(text).width + 20 * scale;
    ctx.fillStyle = "rgba(242,184,75,0.92)";
    ctx.fillRect(w - tw - 12 * scale, 12 * scale, tw, 24 * scale);
    ctx.fillStyle = "#0b0d0e";
    ctx.fillText(text, w - tw - 2 * scale, 17 * scale);
  }
}

export interface ViewerState {
  connection: "connecting" | "open" | "closed";
  meta: FrameMeta | null;
  status: (Partial<CameraRuntime> & { state?: string }) | null;
}

/** Subscribes to `/ws/cameras/{id}/stream` and paints JPEG frames with model overlays. */
export function LiveViewer({ cameraId, className, onUpdate, compact }: { cameraId: string; className?: string; onUpdate?: (state: ViewerState) => void; compact?: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [state, setState] = useState<ViewerState>({ connection: "connecting", meta: null, status: null });
  const onUpdateRef = useRef(onUpdate);
  onUpdateRef.current = onUpdate;

  useEffect(() => {
    onUpdateRef.current?.(state);
  }, [state]);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let cancelled = false;
    let pendingMeta: FrameMeta | null = null;
    let retry: number | undefined;
    let attempt = 0;
    let drawing = false;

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
      socket.onmessage = async (event) => {
        if (typeof event.data === "string") {
          const message = JSON.parse(event.data);
          if (message.type === "frame") pendingMeta = message as FrameMeta;
          else if (message.type === "status") setState((s) => ({ ...s, status: message, meta: message.state === "stopped" ? null : s.meta }));
          return;
        }
        const meta = pendingMeta;
        if (!meta || drawing) return;
        drawing = true;
        try {
          const bitmap = await createImageBitmap(event.data as Blob);
          const canvas = canvasRef.current;
          if (canvas) {
            if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
              canvas.width = bitmap.width;
              canvas.height = bitmap.height;
            }
            const ctx = canvas.getContext("2d");
            if (ctx) {
              ctx.drawImage(bitmap, 0, 0);
              drawOverlay(ctx, meta, bitmap.width, bitmap.height);
            }
          }
          bitmap.close();
          setState((s) => ({ ...s, meta, status: null }));
        } catch {
          /* skip undecodable frame */
        } finally {
          drawing = false;
        }
      };
      socket.onclose = () => {
        if (cancelled) return;
        setState((s) => ({ ...s, connection: "closed" }));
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

  const hasFrame = !!state.meta;
  const message =
    state.connection !== "open"
      ? "Connecting to stream…"
      : state.status?.state === "stopped" || !state.status
        ? "Camera is not running"
        : state.status.state === "waiting_for_browser"
          ? "Waiting for browser camera frames"
          : state.status.state === "loading_models"
            ? "Loading AI models…"
            : state.status.state === "error"
              ? state.status.message ?? "Camera error"
              : state.status.state === "completed"
                ? "Video finished"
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
    </div>
  );
}
