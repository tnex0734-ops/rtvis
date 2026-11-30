import clsx from "clsx";
import { FlipHorizontal2, Square, Video, VideoOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { api, errorMessage, wsUrl } from "../lib/api";
import type { CameraRuntime, FrameMeta } from "../lib/types";
import { computeVideoViewport, drawOverlay } from "./LiveViewer";
import { Badge, Button, Notice } from "./ui";

const SEND_FPS = 8;
const STALE_OVERLAY_MS = 1500;

/**
 * Captures the operator's camera with getUserMedia and relays JPEG frames to a "browser"
 * camera worker over `/ws/cameras/{id}/ingest`. When `showPreviewOverlay` is true (on
 * `/camera`), renders the live camera video with a DPR- and coordinate-aligned detection
 * canvas directly on top.
 */
export function BrowserRelay({
  cameraId,
  onChanged,
  startLabel = "Share this device's camera",
  stopLabel = "Stop relaying",
  stopOnLeave = false,
  onActiveChange,
  showPreviewOverlay = false,
  overlayMeta = null,
  overlayStatus = null,
  idleMessage,
}: {
  cameraId: string;
  onChanged: () => void;
  startLabel?: string;
  stopLabel?: string;
  /** Stop the camera worker when this component unmounts while relaying (leaving the page). */
  stopOnLeave?: boolean;
  onActiveChange?: (active: boolean) => void;
  showPreviewOverlay?: boolean;
  overlayMeta?: FrameMeta | null;
  overlayStatus?: (Partial<CameraRuntime> & { state?: string }) | null;
  idleMessage?: string;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const socketRef = useRef<WebSocket | null>(null);
  const timerRef = useRef<number | undefined>(undefined);
  const [active, setActive] = useState(false);
  const [mirrored, setMirrored] = useState(false);
  const activeRef = useRef(false);
  const onActiveRef = useRef(onActiveChange);
  onActiveRef.current = onActiveChange;
  const stopOnLeaveRef = useRef(stopOnLeave);
  stopOnLeaveRef.current = stopOnLeave;
  const [sent, setSent] = useState(0);
  // received: frames the server accepted; analysed: frames the pipeline actually ran on
  // (it keeps only the latest frame, so analysed can be lower than received when the CPU is busy).
  const [received, setReceived] = useState(0);
  const [analysed, setAnalysed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [staleCleared, setStaleCleared] = useState(false);

  const clearOverlay = useCallback(() => {
    const canvas = overlayRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (ctx) {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
  }, []);

  const paintOverlay = useCallback(() => {
    if (!showPreviewOverlay) return;
    const video = videoRef.current;
    const canvas = overlayRef.current;
    if (!video || !canvas) return;
    const cw = video.clientWidth;
    const ch = video.clientHeight;
    const dpr = Math.max(1, window.devicePixelRatio || 1);
    const targetW = Math.round(cw * dpr);
    const targetH = Math.round(ch * dpr);
    if (targetW > 0 && targetH > 0 && (canvas.width !== targetW || canvas.height !== targetH)) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cw, ch);
    if (!active || !overlayMeta || staleCleared) return;
    const vp = computeVideoViewport(video, mirrored);
    if (vp) drawOverlay(ctx, overlayMeta, vp);
  }, [active, mirrored, overlayMeta, showPreviewOverlay, staleCleared]);

  useEffect(() => {
    if (!overlayMeta || !active) {
      setStaleCleared(false);
      return;
    }
    setStaleCleared(false);
    const timer = window.setTimeout(() => setStaleCleared(true), STALE_OVERLAY_MS);
    return () => window.clearTimeout(timer);
  }, [overlayMeta, active]);

  useEffect(() => {
    paintOverlay();
  }, [paintOverlay]);

  useEffect(() => {
    if (!showPreviewOverlay) return;
    const video = videoRef.current;
    if (!video) return;
    const observer = new ResizeObserver(() => paintOverlay());
    observer.observe(video);
    const onResize = () => paintOverlay();
    video.addEventListener("loadedmetadata", onResize);
    window.addEventListener("resize", onResize);
    return () => {
      observer.disconnect();
      video.removeEventListener("loadedmetadata", onResize);
      window.removeEventListener("resize", onResize);
    };
  }, [paintOverlay, showPreviewOverlay]);

  const teardown = useCallback(() => {
    window.clearInterval(timerRef.current);
    socketRef.current?.close();
    socketRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setActive(false);
    clearOverlay();
  }, [clearOverlay]);

  useEffect(() => {
    activeRef.current = active;
    onActiveRef.current?.(active);
  }, [active]);

  useEffect(
    () => () => {
      const wasActive = activeRef.current;
      teardown();
      if (wasActive && stopOnLeaveRef.current) void api.post(`/api/cameras/${cameraId}/stop`).catch(() => undefined);
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [cameraId],
  );

  const start = async () => {
    setError(null);
    setBusy(true);
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("This browser does not expose camera access (a secure HTTPS context is required).");
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => undefined);
      }
      // Always ask the server to start the worker. It is idempotent (an already running worker is
      // kept), and a status read by the page just after a stop can be out of date, which used to
      // leave frames streaming into a stopped camera after a quick Stop then Start.
      await api.post(`/api/cameras/${cameraId}/start`);
      onChanged();
      const socket = new WebSocket(await wsUrl(`/ws/cameras/${cameraId}/ingest`));
      socket.binaryType = "arraybuffer";
      socketRef.current = socket;
      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data as string);
          if (message.type === "ack") {
            setReceived(message.frames);
            if (typeof message.analysed === "number") setAnalysed(message.analysed);
          } else if (message.type === "status" && message.state === "stopped") {
            // The camera worker was stopped elsewhere (Stop button, kill switch, another operator):
            // stop capturing instead of streaming frames into a stopped camera.
            teardown();
            toast.info("The camera was stopped, so this device's camera is no longer being shared.");
            onChanged();
          }
        } catch {
          /* ignore */
        }
      };
      socket.onclose = (event) => {
        if (event.code === 4401) setError("The ingest channel rejected this session. Operator role is required.");
        if (event.code === 4404) setError("This camera is not configured as a browser camera.");
        teardown();
      };
      const canvas = document.createElement("canvas");
      socket.onopen = () => {
        setActive(true);
        setSent(0);
        setReceived(0);
        setAnalysed(0);
        timerRef.current = window.setInterval(() => {
          const video = videoRef.current;
          if (!video || video.readyState < 2 || socket.readyState !== WebSocket.OPEN || socket.bufferedAmount > 2_000_000) return;
          canvas.width = video.videoWidth;
          canvas.height = video.videoHeight;
          canvas.getContext("2d")?.drawImage(video, 0, 0);
          canvas.toBlob(
            (blob) => {
              if (!blob || socket.readyState !== WebSocket.OPEN) return;
              blob.arrayBuffer().then((buf) => {
                socket.send(buf);
                setSent((n) => n + 1);
              });
            },
            "image/jpeg",
            0.78,
          );
        }, 1000 / SEND_FPS);
      };
    } catch (err) {
      teardown();
      const name = (err as Error).name;
      setError(
        name === "NotAllowedError"
          ? "Camera permission was denied. Allow camera access for this site (if this app is embedded in a preview frame, open it in its own tab)."
          : name === "NotFoundError"
            ? "No camera device was found on this computer."
            : errorMessage(err),
      );
    } finally {
      setBusy(false);
    }
  };

  const stop = async () => {
    teardown();
    try {
      await api.post(`/api/cameras/${cameraId}/stop`);
      toast.success("Browser camera stopped.");
    } catch (err) {
      toast.error(errorMessage(err));
    }
    onChanged();
  };

  const statusBanner =
    active && !overlayMeta && overlayStatus?.state === "loading_models"
      ? "Loading AI models…"
      : active && overlayStatus?.state === "error"
        ? overlayStatus.message ?? "Camera error"
        : null;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {active ? (
          <Button size="sm" variant="danger" icon={<Square className="size-3.5" />} onClick={stop}>
            {stopLabel}
          </Button>
        ) : (
          <Button size="sm" variant="primary" icon={<Video className="size-3.5" />} loading={busy} onClick={start}>
            {startLabel}
          </Button>
        )}
        {showPreviewOverlay && active && (
          <Button
            size="sm"
            variant="ghost"
            icon={<FlipHorizontal2 className="size-3.5" />}
            onClick={() => setMirrored((m) => !m)}
            aria-pressed={mirrored}
          >
            {mirrored ? "Unmirror" : "Mirror"}
          </Button>
        )}
        {active && (
          <Badge tone="signal" dot>
            Relaying · {sent} sent · {received} received · {analysed} analysed
          </Badge>
        )}
      </div>
      {showPreviewOverlay ? (
        <div className="viewfinder relative aspect-video w-full overflow-hidden rounded-lg border border-ink-700 bg-black">
          <video
            ref={videoRef}
            muted
            playsInline
            className={clsx("block h-full w-full object-contain", mirrored && "-scale-x-100", !active && "invisible")}
            aria-label="Live camera preview"
          />
          <canvas
            ref={overlayRef}
            data-testid="camera-overlay-canvas"
            className={clsx("pointer-events-none absolute inset-0 h-full w-full", !active && "hidden")}
            aria-label="Real-time face and object bounding-box overlay"
          />
          {!active && (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-ink-950 text-center">
              <VideoOff className="size-6 text-ink-400" />
              <p className="px-4 text-[13px] text-ink-300">{idleMessage ?? "Press “Start my camera” above and allow camera access."}</p>
            </div>
          )}
          {statusBanner && (
            <div className="pointer-events-none absolute top-3 left-3 rounded-md bg-ink-950/85 px-2.5 py-1 text-[12px] text-warn-300">
              {statusBanner}
            </div>
          )}
        </div>
      ) : (
        <video ref={videoRef} muted playsInline className={active ? "w-48 rounded-md border border-ink-700" : "hidden"} aria-label="Local camera preview" />
      )}
      {error && <Notice tone="fault">{error}</Notice>}
      <p className="text-[12px] text-ink-400">Frames are sent at about {SEND_FPS} fps to the server, which runs detection, tracking and face matching. Nothing is recorded unless the pipeline produces events.</p>
    </div>
  );
}
