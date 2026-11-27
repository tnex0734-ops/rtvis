// Formatting helpers. Timestamps are stored in UTC and displayed in the browser's local zone.

const dateTime = new Intl.DateTimeFormat(undefined, {
  year: "numeric",
  month: "short",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
const dateOnly = new Intl.DateTimeFormat(undefined, { year: "numeric", month: "short", day: "2-digit" });
const timeOnly = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });

function toDate(value: string | number | Date): Date {
  if (value instanceof Date) return value;
  // Backend values are UTC; some summary fields are serialized without an offset.
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(value)) return new Date(`${value.replace(" ", "T")}Z`);
  return new Date(value);
}

export const fmt = {
  dateTime: (v?: string | null) => (v ? dateTime.format(toDate(v)) : "—"),
  date: (v?: string | null) => (v ? dateOnly.format(toDate(v)) : "—"),
  time: (v?: string | null) => (v ? timeOnly.format(toDate(v)) : "—"),
  score: (v?: number | null, digits = 2) => (v === null || v === undefined ? "—" : v.toFixed(digits)),
  pct: (v?: number | null) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`),
  int: (v?: number | null) => (v === null || v === undefined ? "—" : new Intl.NumberFormat().format(v)),
  duration: (seconds?: number | null) => {
    if (seconds === null || seconds === undefined) return "—";
    if (seconds < 60) return `${Math.round(seconds)}s`;
    const m = Math.floor(seconds / 60);
    const s = Math.round(seconds % 60);
    if (m < 60) return `${m}m ${s}s`;
    return `${Math.floor(m / 60)}h ${m % 60}m`;
  },
  relative: (v?: string | null) => {
    if (!v) return "never";
    const diff = (Date.now() - toDate(v).getTime()) / 1000;
    if (diff < 0) return "just now";
    if (diff < 60) return `${Math.round(diff)}s ago`;
    if (diff < 3600) return `${Math.round(diff / 60)}m ago`;
    if (diff < 86400) return `${Math.round(diff / 3600)}h ago`;
    return `${Math.round(diff / 86400)}d ago`;
  },
};

/** `<input type="datetime-local">` value <-> ISO UTC. */
export function toLocalInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function localInputToIso(value: string): string | undefined {
  if (!value) return undefined;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString();
}

export const EVENT_LABELS: Record<string, string> = {
  track_entered: "Entered view",
  track_exited: "Left view",
  face_recognized: "AI match",
  face_unknown: "Unknown face",
  object_detected: "Object detected",
  weapon_detected: "Weapon-class alert",
};

export const EVENT_TYPES = Object.keys(EVENT_LABELS);

export const CLASS_LABELS: Record<string, string> = {
  "cell phone": "Mobile phone",
  person: "Person",
  backpack: "Backpack",
  laptop: "Laptop",
  handbag: "Handbag",
  suitcase: "Suitcase",
  book: "Book",
  bottle: "Bottle",
  knife: "Knife",
  "kitchen knife": "Kitchen knife",
  dagger: "Dagger",
  sword: "Sword",
  axe: "Axe",
  handgun: "Handgun",
  rifle: "Rifle",
  shotgun: "Shotgun",
  weapon: "Weapon (unspecified)",
  "baseball bat": "Baseball bat",
  scissors: "Scissors",
  hammer: "Hammer",
  chainsaw: "Chainsaw",
  "bow and arrow": "Bow and arrow",
};

/** Plain-language review labels for weapon-class alerts (objects, never people). */
export const WEAPON_REVIEW_LABELS: Record<string, string> = {
  unreviewed: "Not reviewed",
  verified: "Confirmed weapon present",
  rejected: "False alarm",
};

export const WEAPON_ADVISORY =
  "Possible weapon-class object reported by an AI model. It describes an object in a frame, says nothing about any person, and must be verified by a human before any action.";

export function fileSize(bytes?: number | null): string {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export const PRIORITY_CLASSES = ["person", "laptop", "cell phone", "backpack"];

export const SOURCE_LABELS: Record<string, string> = {
  webcam: "Server webcam",
  rtsp: "RTSP / IP camera",
  upload: "Uploaded video",
  browser: "Browser camera",
  demo: "Demo generator",
};

export const STATE_LABELS: Record<string, string> = {
  running: "Running",
  connecting: "Connecting",
  loading_models: "Loading models",
  reconnecting: "Reconnecting",
  waiting_for_browser: "Waiting for browser",
  error: "Error",
  completed: "Completed",
  stopped: "Stopped",
  online: "Online",
  offline: "Offline",
};

export function className(name?: string | null): string {
  if (!name) return "—";
  return CLASS_LABELS[name] ?? name.charAt(0).toUpperCase() + name.slice(1);
}

export function shortTrack(key?: string | null): string {
  if (!key) return "—";
  const parts = key.split(":");
  return parts.length >= 3 ? `${parts[0]} #${parts[parts.length - 1]}` : key;
}
