import { Square, Video } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { api, errorMessage, wsUrl } from "../lib/api";
import { Badge, Button, Notice } from "./ui";

const SEND_FPS = 8;

/**
 * Captures the operator's camera with getUserMedia and relays JPEG frames to a "browser"
 * camera worker over `/ws/cameras/{id}/ingest`. The server runs the same AI pipeline on them.
 */
export function BrowserRelay({
  cameraId,
  onChanged,
  startLabel = "Share this device's camera",
  stopLabel = "Stop relaying",
  stopOnLeave = false,
  onActiveChange,
}: {
  cameraId: string;
  onChanged: () => void;
  startLabel?: string;
  stopLabel?: string;
  /** Stop the camera worker when this component unmounts while relaying (leaving the page). */
  stopOnLeave?: boolean;
  onActiveChange?: (active: boolean) => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const socketRef = useRef<WebSocket | null>(null);
  const timerRef = useRef<number | undefined>(undefined);
  const [active, setActive] = useState(false);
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

  const teardown = () => {
    window.clearInterval(timerRef.current);
    socketRef.current?.close();
    socketRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setActive(false);
  };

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
        {active && (
          <Badge tone="signal" dot>
            Relaying · {sent} sent · {received} received · {analysed} analysed
          </Badge>
        )}
      </div>
      <video ref={videoRef} muted playsInline className={active ? "w-48 rounded-md border border-ink-700" : "hidden"} aria-label="Local camera preview" />
      {error && <Notice tone="fault">{error}</Notice>}
      <p className="text-[12px] text-ink-400">Frames are sent at about {SEND_FPS} fps to the server, which runs detection, tracking and face matching. Nothing is recorded unless the pipeline produces events.</p>
    </div>
  );
}
