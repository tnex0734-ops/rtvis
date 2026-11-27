import clsx from "clsx";
import { ImageOff } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchBlobUrl } from "../lib/api";
import { EVENT_LABELS, STATE_LABELS, WEAPON_REVIEW_LABELS, fmt } from "../lib/format";
import type { ReviewStatus, SourceMode } from "../lib/types";
import { Badge } from "./ui";

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <svg viewBox="0 0 32 32" className="size-7 shrink-0" aria-hidden>
        <rect x="1" y="1" width="30" height="30" rx="7" fill="#131618" stroke="#2d3338" />
        <path d="M8 13V8h5M24 13V8h-5M8 19v5h5M24 19v5h-5" fill="none" stroke="#c5f277" strokeWidth="2.2" strokeLinecap="round" />
        <circle cx="16" cy="16" r="2.6" fill="#c5f277" />
      </svg>
      {!compact && (
        <span className="font-display text-[19px] font-bold tracking-[-0.03em] text-ink-50">
          rtvis<span className="text-signal-400">.</span>
        </span>
      )}
    </span>
  );
}

/** Data provenance. Demo rows are always amber so they are never mistaken for model output. */
export function ModeBadge({ mode }: { mode: SourceMode | string | null | undefined }) {
  if (mode === "demo")
    return (
      <Badge tone="warn" title="Synthetic demo data — not produced by a model">
        DEMO
      </Badge>
    );
  if (mode === "live")
    return (
      <Badge tone="signal" title="Produced by the live AI pipeline">
        LIVE
      </Badge>
    );
  return <Badge tone="muted">—</Badge>;
}

export function IdentityBadge({ name, similarity, threshold }: { name?: string | null; similarity?: number | null; threshold?: number | null }) {
  if (name)
    return (
      <Badge tone="signal" title={threshold ? `Cosine similarity ${fmt.score(similarity)} ≥ threshold ${fmt.score(threshold)}` : undefined}>
        AI match{similarity !== null && similarity !== undefined ? ` · ${fmt.score(similarity)}` : ""}
      </Badge>
    );
  return <Badge tone="muted">Unknown</Badge>;
}

export function ReviewBadge({ status }: { status: ReviewStatus | string }) {
  if (status === "verified") return <Badge tone="signal">Human verified</Badge>;
  if (status === "rejected") return <Badge tone="fault">Rejected by reviewer</Badge>;
  return <Badge tone="muted">Needs review</Badge>;
}

export function WeaponReviewBadge({ status }: { status: ReviewStatus | string }) {
  const tone = status === "verified" ? "signal" : status === "rejected" ? "fault" : "muted";
  return <Badge tone={tone}>{WEAPON_REVIEW_LABELS[status] ?? WEAPON_REVIEW_LABELS.unreviewed}</Badge>;
}

export function EventTypeBadge({ type }: { type: string }) {
  const tone = type === "weapon_detected" ? "fault" : type === "face_recognized" ? "signal" : type === "face_unknown" ? "neutral" : type === "object_detected" ? "info" : "muted";
  return <Badge tone={tone}>{EVENT_LABELS[type] ?? type}</Badge>;
}

export function CameraStateBadge({ state, running }: { state?: string | null; running?: boolean }) {
  const s = state ?? (running ? "running" : "stopped");
  const tone =
    s === "running" ? "signal" : s === "error" ? "fault" : ["connecting", "loading_models", "reconnecting", "waiting_for_browser"].includes(s) ? "warn" : "muted";
  return (
    <Badge tone={tone} dot={s === "running"}>
      {STATE_LABELS[s] ?? s}
    </Badge>
  );
}

export function AuthorizationBadge({ status }: { status: string }) {
  if (status === "authorized") return <Badge tone="signal">Authorized</Badge>;
  if (status === "revoked") return <Badge tone="fault">Revoked</Badge>;
  return <Badge tone="warn">Pending</Badge>;
}

export function EnrollmentBadge({ status, count }: { status: string; count?: number }) {
  if (status === "enrolled") return <Badge tone="info">Enrolled{count ? ` · ${count}` : ""}</Badge>;
  if (status === "revoked") return <Badge tone="fault">Templates revoked</Badge>;
  return <Badge tone="muted">Not enrolled</Badge>;
}

/** Loads a protected evidence JPEG with the session token. */
export function EvidenceImage({ path, alt, className, available = true }: { path: string; alt: string; className?: string; available?: boolean }) {
  const [url, setUrl] = useState<string | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "missing" | "error">(available ? "loading" : "missing");

  useEffect(() => {
    if (!available) {
      setState("missing");
      return;
    }
    const controller = new AbortController();
    let objectUrl: string | null = null;
    setState("loading");
    fetchBlobUrl(path, controller.signal)
      .then((value) => {
        objectUrl = value;
        setUrl(value);
        setState(value ? "ready" : "missing");
      })
      .catch(() => !controller.signal.aborted && setState("error"));
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [path, available]);

  if (state === "ready" && url) return <img src={url} alt={alt} className={clsx("rounded-md bg-ink-800 object-cover", className)} />;
  return (
    <div className={clsx("flex items-center justify-center rounded-md border border-dashed border-ink-600 bg-ink-850 text-ink-400", className)} aria-label={alt}>
      {state === "loading" ? (
        <span className="size-3 animate-pulse rounded-full bg-ink-500" />
      ) : (
        <span className="flex flex-col items-center gap-1 px-2 text-center text-[11px]">
          <ImageOff className="size-4" />
          {state === "error" ? "Unavailable" : "No evidence"}
        </span>
      )}
    </div>
  );
}
