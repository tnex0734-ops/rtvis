import { ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { className as classLabel } from "../lib/format";
import type { ViewerState } from "./LiveViewer";
import { Badge, Card, CardHeader } from "./ui";

/** The camera may still be relaying while the independent weapon stage is disabled or broken. */
export function LiveWeaponPanel({ view, active, cameraId }: { view: ViewerState | null; active: boolean; cameraId: string }) {
  const meta = view?.meta;
  const [stale, setStale] = useState(false);
  useEffect(() => {
    setStale(false);
    if (!meta || !active) return;
    const timeout = window.setTimeout(() => setStale(true), 4000);
    return () => window.clearTimeout(timeout);
  }, [meta, active]);

  const current = active && view?.connection === "open" && !view.status && !stale ? meta : null;
  const stage = current?.weapon;
  const state = stage?.state;
  const hits = (state === "ready" || state === "reduced") ? current?.detections.filter((d) => d.kind === "weapon") ?? [] : [];
  const labels = [...new Set(hits.map((d) => (d.label || classLabel(d.class)).toLowerCase()))];
  const warning = state === "reduced" || state === "disabled" || state === "unavailable" || state === "error";
  const running = (state === "ready" || state === "reduced") && (stage?.frames_analysed ?? 0) > 0;
  const status = !active ? "Camera off" : state === "disabled" ? "Switched off" : state === "unavailable" ? "Unavailable" : state === "error" ? "Retrying" : state === "reduced" ? "Limited coverage" : running ? "Scanning" : "Waiting for analysis";
  const hint = !active ? "Start the camera to check for possible weapons. No face registration is needed." : state === "disabled" ? "Detection is off. Check Weapon-class detection in processing settings." : state === "unavailable" || state === "error" ? "The detector is not producing usable results. Check System & models." : !current ? "Waiting for fresh analysed frames from this camera." : state === "reduced" ? "The fallback model checks for fewer object types. Review any alert against the image." : running ? "No weapon flagged in the latest analysis. The detector can miss objects." : "Waiting for the weapon detector to analyse a frame.";

  return (
    <Card data-testid="weapon-camera-panel">
      <CardHeader title="Live weapon detection" actions={<Badge tone={warning ? "warn" : running ? "signal" : "neutral"} dot={running}>{status}</Badge>} />
      <div className="space-y-2 border-t border-ink-700 px-4 py-3 text-[13px]">
        {labels.length > 0 && <div role="status" className="rounded-md border border-warn-400/35 bg-warn-400/8 px-3 py-2 text-ink-100">
          <p className="flex items-center gap-2 font-semibold"><ShieldAlert aria-hidden className="size-4 shrink-0 text-warn-400" />{labels.map((label) => `Possible ${label}`).join(" · ")}</p>
          <p className="mt-1 text-ink-300">{hits.some((d) => !d.confirmed) ? "A dashed box marks an initial match. The camera checks another frame before saving an alert." : "The object matched across frames. Review the image before taking any action."}</p>
          <p className="mt-1 text-ink-300">An object detection is not a judgment about a person.</p>
        </div>}
        {(labels.length === 0 || warning) && <p className="text-ink-300">{hint}</p>}
        {stage && stage.alerts > 0 && <p className="text-ink-300">{stage.alerts} {stage.alerts === 1 ? "alert" : "alerts"} saved in this camera run.</p>}
        <div className="flex flex-wrap gap-x-4 gap-y-2 font-medium text-signal-300">
          <Link to={`/sightings?tab=weapons&camera_id=${encodeURIComponent(cameraId)}`} className="hover:underline">Review camera alerts</Link>
          {warning && <Link to={`/settings?tab=${state === "disabled" ? "processing" : "system"}`} className="hover:underline">{state === "disabled" ? "Processing settings" : "System & models"}</Link>}
        </div>
      </div>
    </Card>
  );
}
