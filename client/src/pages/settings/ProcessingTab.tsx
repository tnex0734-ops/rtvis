import { Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { useAuth } from "../../auth/AuthProvider";
import { Button, ConfirmDialog, ErrorState, KeyValue, Notice, SkeletonRows } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { fmt } from "../../lib/format";
import { useAsync } from "../../lib/hooks";
import type { SettingsResponse } from "../../lib/types";
import { SettingsForm } from "./SettingsForm";

function useSettings() {
  return useAsync((signal) => api.get<SettingsResponse>("/api/settings", undefined, signal), []);
}

export function ProcessingTab() {
  const { can } = useAuth();
  const settings = useSettings();
  if (settings.error && !settings.data) return <ErrorState message={settings.error} onRetry={settings.reload} />;
  if (!settings.data) return <SkeletonRows rows={6} />;
  return (
    <SettingsForm
      formId="proc"
      data={settings.data}
      editable={can("admin")}
      onSaved={(response) => settings.setData(response)}
      sections={[
        {
          title: "Recognition and unknown handling",
          subtitle: "The threshold decides when a face is shown as an AI match. Anything below it stays Unknown.",
          keys: ["recognition_threshold", "face_min_size", "identity_cache_seconds", "sighting_dedupe_seconds"],
          footer: (
            <Notice tone="warn" title="Calibrate before relying on matches">
              The similarity score is a cosine similarity, not a probability. Raising the threshold produces more Unknown results and fewer false matches. Every AI match should be verified by a person before it is acted on.
            </Notice>
          ),
        },
        {
          title: "Detection and tracking",
          subtitle: "Controls how YOLOv8 detections are filtered and how ByteTrack tracks are opened and closed.",
          keys: ["detection_confidence", "object_classes", "min_track_frames", "track_ttl_seconds"],
        },
        {
          title: "Weapon-class detection",
          subtitle: "Looks for selected weapon-class objects in camera frames. An alert requires the same object to be seen in at least two analysed frames, then the cooldown limits repeated alerts; every result is advisory and needs human verification.",
          keys: ["weapon_detection_enabled", "weapon_confidence", "weapon_classes", "weapon_frame_interval", "weapon_min_hits", "weapon_alert_cooldown_seconds"],
        },
        {
          title: "Throughput",
          subtitle: "Lower these on CPU-only machines to keep the live view responsive.",
          keys: ["max_processing_fps", "frame_skip"],
        },
        {
          title: "Low-light handling",
          subtitle: "Dark person crops are contrast-enhanced (CLAHE) before face analysis. Enhancement can raise recognition rates in dim scenes but never lowers the threshold.",
          keys: ["low_light_enhancement", "low_light_brightness_threshold"],
        },
        {
          title: "Processing switch",
          subtitle: "Global kill switch, also available from the top bar.",
          keys: ["processing_enabled"],
        },
      ]}
    />
  );
}

export function RetentionTab() {
  const { can } = useAuth();
  const settings = useSettings();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Record<string, number> | null>(null);

  const purge = async () => {
    setBusy(true);
    try {
      const stats = await api.post<Record<string, number>>("/api/system/retention/run");
      setResult(stats);
      toast.success("Retention purge completed.");
      setConfirm(false);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  if (settings.error && !settings.data) return <ErrorState message={settings.error} onRetry={settings.reload} />;
  if (!settings.data) return <SkeletonRows rows={4} />;
  const days = Number(settings.data.values.retention_days);
  const cutoff = new Date(Date.now() - days * 86_400_000).toISOString();

  return (
    <>
      <SettingsForm
        formId="ret"
        data={settings.data}
        editable={can("admin")}
        onSaved={(response) => settings.setData(response)}
        sections={[
          {
            title: "Retention policy",
            subtitle: "Records older than the retention period are deleted automatically every 6 hours (first run about a minute after start-up) and on demand.",
            keys: ["retention_days", "store_evidence"],
            footer: (
              <Notice tone="info">
                With the current setting, records before <strong>{fmt.dateTime(cutoff)}</strong> are eligible for deletion: events, sightings, recognition records, tracking sessions, evidence images and generated reports. Enrolled people and their consent records are kept until an administrator deletes them on the People &amp; faces page.
              </Notice>
            ),
          },
        ]}
      />
      {can("admin") && (
        <div className="mt-5 rounded-lg border border-ink-700 bg-ink-900 p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="font-display text-[15px] font-semibold text-ink-50">Run retention now</h3>
              <p className="mt-0.5 text-[13px] text-ink-300">Deletes everything older than {days} day{days === 1 ? "" : "s"} immediately. This cannot be undone.</p>
            </div>
            <Button variant="danger" icon={<Trash2 className="size-3.5" />} onClick={() => setConfirm(true)}>
              Run purge
            </Button>
          </div>
          {result && (
            <div className="mt-4 border-t border-ink-700 pt-4">
              <p className="mb-2 text-[12px] font-semibold tracking-wide text-ink-300 uppercase">Last purge result</p>
              <KeyValue items={Object.entries(result).map(([k, v]) => [k.replace(/_/g, " "), <span key={k} className="tabular font-mono">{String(v)}</span>])} />
            </div>
          )}
        </div>
      )}
      <ConfirmDialog
        open={confirm}
        onClose={() => setConfirm(false)}
        onConfirm={purge}
        busy={busy}
        title="Delete records past the retention period?"
        confirmLabel="Delete now"
        message={`All events, sightings, recognition records, evidence and reports older than ${days} day${days === 1 ? "" : "s"} will be permanently removed. The action is written to the audit log.`}
      />
    </>
  );
}
