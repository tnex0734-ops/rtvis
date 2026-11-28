import { Camera as CameraIcon, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { errorMessage } from "../lib/api";
import { Button, Notice } from "./ui";

function cameraError(error: unknown): string {
  const name = (error as Error)?.name;
  if (name === "NotAllowedError") return "Camera permission was denied. Allow camera access for this site in the address bar (embedded previews often block cameras: open the site in its own tab).";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "No camera was found on this device.";
  if (name === "NotReadableError") return "The camera is busy in another app or tab. Close it there and try again.";
  return errorMessage(error);
}

/**
 * Live webcam preview with a "Take photo" button. Each capture is passed to ``onCapture`` as a
 * JPEG ``File``. The camera is released when the component unmounts or ``onClose`` is pressed.
 */
export function WebcamCapture({ onCapture, onClose, disabled, captureLabel = "Take photo" }: { onCapture: (file: File) => void; onClose: () => void; disabled?: boolean; captureLabel?: string }) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState(false);
  const [count, setCount] = useState(0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error("This browser does not allow camera access here (HTTPS or localhost is required).");
        const media = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: "user" }, audio: false });
        if (cancelled) return media.getTracks().forEach((t) => t.stop());
        stream.current = media;
        if (video.current) {
          video.current.srcObject = media;
          await video.current.play().catch(() => undefined);
        }
        setReady(true);
      } catch (err) {
        if (!cancelled) setError(cameraError(err));
      }
    })();
    return () => {
      cancelled = true;
      stream.current?.getTracks().forEach((t) => t.stop());
      stream.current = null;
    };
  }, []);

  const capture = () => {
    const v = video.current;
    if (!v || v.readyState < 2 || !v.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    canvas.getContext("2d")?.drawImage(v, 0, 0);
    canvas.toBlob(
      (blob) => {
        if (!blob) return;
        const stamp = new Date().toISOString().replace(/[-:T]/g, "").slice(0, 14);
        const next = count + 1;
        setCount(next);
        onCapture(new File([blob], `webcam-${stamp}-${next}.jpg`, { type: "image/jpeg" }));
        setFlash(true);
        window.setTimeout(() => setFlash(false), 180);
      },
      "image/jpeg",
      0.92,
    );
  };

  return (
    <div className="space-y-2 rounded-lg border border-ink-700 bg-ink-850/60 p-3" data-testid="webcam-capture">
      {error ? (
        <Notice tone="fault" title="Camera not available">
          {error}
        </Notice>
      ) : (
        <div className="relative overflow-hidden rounded-md border border-ink-700 bg-black">
          {/* Mirrored like a selfie camera; the captured photo is not mirrored. */}
          <video ref={video} muted playsInline className="aspect-video w-full -scale-x-100 object-cover" aria-label="Webcam preview" />
          {!ready && <p className="absolute inset-0 grid place-items-center text-[13px] text-ink-300">Starting the camera… allow access if the browser asks.</p>}
          {flash && <span className="absolute inset-0 bg-white/60" aria-hidden />}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="primary" icon={<CameraIcon className="size-3.5" />} disabled={!ready || disabled} onClick={capture}>
          {captureLabel}
        </Button>
        <Button size="sm" variant="ghost" icon={<X className="size-3.5" />} onClick={onClose}>
          Close camera
        </Button>
        {count > 0 && <span className="text-[12px] text-signal-300" aria-live="polite">{count} photo{count > 1 ? "s" : ""} taken</span>}
      </div>
      <p className="text-[12px] text-ink-400">Look straight at the camera with light on your face. Take 2–3 photos, turning your head slightly between them.</p>
    </div>
  );
}
