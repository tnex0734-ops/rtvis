import { X } from "lucide-react";
import { useEffect } from "react";
import { formatBytes, type UploadProgress } from "../lib/upload";
import { Button } from "./ui";

/** Warn before closing or reloading the tab while ``active`` (for example during an upload). */
export function useLeaveWarning(active: boolean): void {
  useEffect(() => {
    if (!active) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [active]);
}

function statusText(progress: UploadProgress): string {
  const percent = Math.round(progress.fraction * 100);
  switch (progress.phase) {
    case "starting":
      return "Preparing the upload…";
    case "retrying":
      return `Connection problem at ${percent}%. Retrying (attempt ${(progress.attempt ?? 1) + 1})…`;
    case "finishing":
      return "Upload complete. Checking the video and starting the analysis…";
    default:
      return `Uploading ${percent}% · ${formatBytes(progress.sentBytes)} of ${formatBytes(progress.totalBytes)}`;
  }
}

/** Progress bar with plain-language status for a chunked upload. */
export function UploadProgressBar({ progress, onCancel, testId = "upload-progress" }: { progress: UploadProgress; onCancel?: () => void; testId?: string }) {
  const percent = Math.round(progress.fraction * 100);
  return (
    <div className="space-y-2 rounded-lg border border-ink-700 bg-ink-850/60 p-3" data-testid={testId} aria-live="polite">
      <div className="flex items-center justify-between gap-3">
        <p className="text-[13px] font-medium text-ink-100" data-testid={`${testId}-text`}>
          {statusText(progress)}
        </p>
        {onCancel && progress.phase !== "finishing" && (
          <Button size="sm" variant="ghost" onClick={onCancel} icon={<X className="size-3.5" />}>
            Cancel
          </Button>
        )}
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-ink-700" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
        <div className={progress.phase === "retrying" ? "h-full bg-warn-400 transition-[width]" : "h-full bg-signal-400 transition-[width]"} style={{ width: `${percent}%` }} />
      </div>
      <p className="text-[12px] text-ink-400">Keep this page open until the upload finishes. Large videos are sent in small pieces, so a brief connection drop is retried automatically.</p>
    </div>
  );
}
