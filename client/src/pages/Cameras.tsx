import { Film, MonitorPlay, Octagon, Pencil, Play, PlugZap, Plus, RefreshCw, Square, Trash2, Upload } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { CameraStateBadge, ModeBadge } from "../components/domain";
import { useSystem } from "../components/Layout";
import { Badge, Button, Card, Checkbox, ConfirmDialog, EmptyState, ErrorState, Field, Input, KeyValue, LinkButton, Modal, Mono, Notice, PageHeader, Select, SkeletonRows } from "../components/ui";
import { useLeaveWarning } from "../components/UploadProgress";
import { api, ApiError, errorMessage } from "../lib/api";
import { fmt, SOURCE_LABELS } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { Camera, CameraTestResult, SourceType } from "../lib/types";
import { chunkedUpload, type UploadProgress } from "../lib/upload";
import { useBusMessages } from "../realtime/EventStream";

interface CameraFormValues {
  camera_code: string;
  name: string;
  location_label: string;
  source_type: SourceType;
  source_uri: string;
  webcam_index: string;
  enabled: boolean;
  loop_video: boolean;
}

const EMPTY: CameraFormValues = { camera_code: "", name: "", location_label: "", source_type: "upload", source_uri: "", webcam_index: "0", enabled: true, loop_video: true };

function CameraForm({ initial, editing, onSubmit, onCancel }: { initial: CameraFormValues; editing?: Camera; onSubmit: (v: CameraFormValues) => Promise<void>; onCancel: () => void }) {
  const [v, setV] = useState(initial);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof CameraFormValues>(k: K, value: CameraFormValues[K]) => setV((s) => ({ ...s, [k]: value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const found: Record<string, string> = {};
    if (!editing && !/^[A-Za-z0-9][A-Za-z0-9_-]{1,31}$/.test(v.camera_code.trim())) found.camera_code = "2–32 letters, digits, '-' or '_'.";
    if (v.name.trim().length < 2) found.name = "Enter a descriptive name.";
    if (v.source_type === "rtsp" && !editing && !/^(rtsp|rtsps|http|https):\/\//i.test(v.source_uri.trim())) found.source_uri = "Enter an rtsp:// (or http[s]://) stream URL.";
    if (v.source_type === "webcam" && !/^\d+$/.test(v.webcam_index)) found.webcam_index = "Device index is a number, usually 0.";
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      await onSubmit(v);
    } catch (err) {
      if (err instanceof ApiError) {
        setFormError(err.detail);
        const fe: Record<string, string> = {};
        err.fields.forEach((f) => f.field && (fe[f.field] = f.message));
        if (err.status === 409) fe.camera_code = err.detail;
        setErrors(fe);
      } else setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const type = editing?.source_type ?? v.source_type;
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {formError && <Notice tone="fault">{formError}</Notice>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Camera ID" required={!editing} htmlFor="cf-code" error={errors.camera_code} hint={editing ? "Camera IDs cannot be changed." : "Shown on every sighting, e.g. GATE-01."}>
          <Input id="cf-code" value={v.camera_code} disabled={!!editing} onChange={(e) => set("camera_code", e.target.value.toUpperCase())} className="font-mono" maxLength={32} />
        </Field>
        <Field label="Name" required htmlFor="cf-name" error={errors.name}>
          <Input id="cf-name" value={v.name} onChange={(e) => set("name", e.target.value)} maxLength={120} />
        </Field>
      </div>
      <Field label="Location label" htmlFor="cf-loc" hint="Free text set by an administrator (e.g. 'Block A – Gate'). It is not GPS.">
        <Input id="cf-loc" value={v.location_label} onChange={(e) => set("location_label", e.target.value)} maxLength={160} />
      </Field>
      {!editing && (
        <Field label="Source type" htmlFor="cf-type">
          <Select id="cf-type" value={v.source_type} onChange={(e) => set("source_type", e.target.value as SourceType)}>
            <option value="upload">Uploaded video file (MP4/AVI/MOV/MKV)</option>
            <option value="rtsp">RTSP / IP camera (authorized CCTV)</option>
            <option value="webcam">Webcam attached to the server</option>
            <option value="browser">Browser camera (operator's device)</option>
            <option value="demo">Demo generator (synthetic, labelled DEMO)</option>
          </Select>
        </Field>
      )}
      {type === "rtsp" && (
        <Field
          label={editing ? "New stream URL (leave empty to keep the current one)" : "Stream URL"}
          required={!editing}
          htmlFor="cf-uri"
          error={errors.source_uri}
          hint="Encrypted at rest. Credentials are masked everywhere in the UI and logs."
        >
          <Input id="cf-uri" value={v.source_uri} onChange={(e) => set("source_uri", e.target.value)} placeholder="rtsp://user:password@10.0.0.5:554/stream1" className="font-mono" autoComplete="off" />
        </Field>
      )}
      {type === "webcam" && (
        <Field label="Device index" htmlFor="cf-idx" error={errors.webcam_index} hint="OpenCV device index on the server machine.">
          <Input id="cf-idx" inputMode="numeric" value={v.webcam_index} onChange={(e) => set("webcam_index", e.target.value)} className="w-28 font-mono" />
        </Field>
      )}
      {type === "upload" && !editing && <Notice tone="info">After creating the camera, upload a video file from its card.</Notice>}
      {type === "browser" && <Notice tone="info">Operators stream their own device camera from Live monitoring. Requires HTTPS and camera permission.</Notice>}
      {type === "demo" && <Notice tone="warn">Demo cameras run a scripted generator. Their records are stored with source mode DEMO and never presented as model output.</Notice>}
      <div className="space-y-2">
        <Checkbox checked={v.enabled} onChange={(x) => set("enabled", x)} label="Enabled (disabled cameras cannot be started)" />
        {type === "upload" && <Checkbox checked={v.loop_video} onChange={(x) => set("loop_video", x)} label="Loop the video when it ends" />}
      </div>
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" loading={busy}>
          {editing ? "Save changes" : "Add camera"}
        </Button>
      </div>
    </form>
  );
}

function VideoUpload({ camera, onUploaded }: { camera: Camera; onUploaded: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [progress, setProgress] = useState<UploadProgress | null>(null);
  useLeaveWarning(progress !== null);
  const upload = async (file: File) => {
    setProgress({ fraction: 0, sentBytes: 0, totalBytes: file.size, phase: "starting" });
    try {
      await chunkedUpload<Camera>({ file, cameraId: camera.id, start: false, onProgress: setProgress });
      toast.success(`Video uploaded to ${camera.camera_code}.`);
      onUploaded();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setProgress(null);
      if (input.current) input.current.value = "";
    }
  };
  return (
    <>
      <input ref={input} type="file" hidden accept=".mp4,.avi,.mov,.mkv,.webm,.m4v,video/*" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
      <Button size="sm" variant="outline" icon={<Upload className="size-3.5" />} loading={progress !== null} onClick={() => input.current?.click()} title={progress ? "Keep this page open until the upload finishes" : undefined}>
        {progress !== null ? (progress.phase === "finishing" ? "Checking video…" : `Uploading ${Math.round(progress.fraction * 100)}%`) : camera.has_video ? "Replace video" : "Upload video"}
      </Button>
    </>
  );
}

function CameraCard({ camera, onChanged, onEdit, onDelete }: { camera: Camera; onChanged: () => void; onEdit: () => void; onDelete: () => void }) {
  const { can } = useAuth();
  const { status, refresh } = useSystem();
  const [busy, setBusy] = useState<string | null>(null);
  const [test, setTest] = useState<CameraTestResult | null>(null);
  const halted = status ? !status.processing_enabled : false;

  const act = async (action: "start" | "stop" | "reconnect" | "test") => {
    setBusy(action);
    try {
      if (action === "test") {
        const r = await api.post<CameraTestResult>(`/api/cameras/${camera.id}/test`);
        setTest(r);
        (r.ok ? toast.success : toast.error)(r.ok ? `${camera.camera_code}: connection OK` : `${camera.camera_code}: ${r.message}`);
      } else {
        await api.post(`/api/cameras/${camera.id}/${action}`);
        toast.success(`${camera.camera_code}: ${action === "start" ? "starting" : action === "stop" ? "stopped" : "reconnecting"}.`);
      }
      onChanged();
      refresh();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(null);
    }
  };

  const running = camera.runtime.running;
  return (
    <Card className="flex flex-col">
      <div className="flex items-start justify-between gap-3 border-b border-ink-700/70 px-5 py-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Mono className="text-[13.5px] text-ink-50">{camera.camera_code}</Mono>
            <CameraStateBadge state={running ? camera.runtime.state : camera.enabled ? "stopped" : "offline"} />
            {camera.is_demo && <ModeBadge mode="demo" />}
            {!camera.enabled && <Badge tone="muted">Disabled</Badge>}
          </div>
          <p className="mt-1 truncate text-[14px] font-medium text-ink-100">{camera.name}</p>
          <p className="text-[12.5px] text-ink-400">{camera.location_label ?? "No location label"}</p>
        </div>
        {can("admin") && (
          <div className="flex shrink-0 gap-1">
            <Button size="sm" variant="ghost" aria-label={`Edit ${camera.camera_code}`} onClick={onEdit}>
              <Pencil className="size-3.5" />
            </Button>
            <Button size="sm" variant="ghost" aria-label={`Delete ${camera.camera_code}`} onClick={onDelete}>
              <Trash2 className="size-3.5" />
            </Button>
          </div>
        )}
      </div>
      <div className="flex-1 space-y-4 px-5 py-4">
        <KeyValue
          items={[
            ["Source", SOURCE_LABELS[camera.source_type]],
            ["Target", <Mono key="t" className="break-all">{camera.source_display ?? (camera.source_type === "upload" ? "No video uploaded" : "—")}</Mono>],
            ["Telemetry", running ? `${camera.runtime.fps?.toFixed(1) ?? "—"} fps · ${camera.runtime.latency_ms ? Math.round(camera.runtime.latency_ms) : "—"} ms · ${camera.runtime.active_tracks} tracks` : "—"],
            ["Frames processed", fmt.int(camera.runtime.frames_processed)],
            ["Last seen", fmt.relative(camera.last_seen_at)],
          ]}
        />
        {(camera.runtime.state === "error" || camera.last_error) && <Notice tone="fault">{camera.runtime.message ?? camera.last_error}</Notice>}
        {test && (
          <Notice tone={test.ok ? "signal" : "fault"} title={test.ok ? "Connection test passed" : "Connection test failed"}>
            {test.message}
            {test.ok && test.width ? ` · ${test.width}×${test.height}${test.fps ? ` @ ${test.fps.toFixed(0)} fps` : ""}` : ""} · {test.elapsed_ms} ms
          </Notice>
        )}
      </div>
      {can("operator") && (
        <div className="flex flex-wrap gap-2 border-t border-ink-700/70 px-5 py-3">
          {camera.source_type === "browser" ? (
            <LinkButton to={`/live?camera=${camera.id}`} size="sm" variant="primary" icon={<MonitorPlay className="size-3.5" />}>
              Open in live view
            </LinkButton>
          ) : running ? (
            <>
              <Button size="sm" variant="danger" icon={<Square className="size-3.5" />} loading={busy === "stop"} onClick={() => act("stop")}>
                Stop
              </Button>
              <Button size="sm" variant="outline" icon={<RefreshCw className="size-3.5" />} loading={busy === "reconnect"} onClick={() => act("reconnect")}>
                Reconnect
              </Button>
              <LinkButton to={`/live?camera=${camera.id}`} size="sm" variant="ghost" icon={<MonitorPlay className="size-3.5" />}>
                Watch
              </LinkButton>
            </>
          ) : (
            <Button
              size="sm"
              variant="primary"
              icon={<Play className="size-3.5" />}
              loading={busy === "start"}
              disabled={halted || !camera.enabled || (camera.source_type === "upload" && !camera.has_video)}
              title={halted ? "Processing is halted by the kill switch" : undefined}
              onClick={() => act("start")}
            >
              Start
            </Button>
          )}
          {["webcam", "rtsp", "upload"].includes(camera.source_type) && (
            <Button size="sm" variant="ghost" icon={<PlugZap className="size-3.5" />} loading={busy === "test"} onClick={() => act("test")}>
              Test
            </Button>
          )}
          {camera.source_type === "upload" && can("admin") && <VideoUpload camera={camera} onUploaded={onChanged} />}
        </div>
      )}
    </Card>
  );
}

export default function Cameras() {
  const { can } = useAuth();
  const { status, refresh } = useSystem();
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Camera | null>(null);
  const [deleting, setDeleting] = useState<Camera | null>(null);
  const [busy, setBusy] = useState(false);
  const cameras = useAsync((signal) => api.get<Camera[]>("/api/cameras", undefined, signal), [], 10000);
  useBusMessages((m) => {
    if (m.type === "camera_status") cameras.setData((prev) => prev?.map((c) => (c.id === m.camera_id ? { ...c, runtime: { ...c.runtime, ...m.data } } : c)));
  });

  const create = async (v: CameraFormValues) => {
    const camera = await api.post<Camera>("/api/cameras", {
      camera_code: v.camera_code.trim().toUpperCase(),
      name: v.name.trim(),
      location_label: v.location_label.trim() || null,
      source_type: v.source_type,
      source_uri: v.source_type === "rtsp" ? v.source_uri.trim() : null,
      webcam_index: v.source_type === "webcam" ? Number(v.webcam_index) : null,
      enabled: v.enabled,
      loop_video: v.loop_video,
    });
    toast.success(`${camera.camera_code} added.${camera.source_type === "upload" ? " Upload a video to start it." : ""}`);
    setCreating(false);
    cameras.reload();
  };

  const update = async (v: CameraFormValues) => {
    if (!editing) return;
    const body: Record<string, unknown> = { name: v.name.trim(), location_label: v.location_label.trim() || null, enabled: v.enabled, loop_video: v.loop_video };
    if (editing.source_type === "rtsp" && v.source_uri.trim()) body.source_uri = v.source_uri.trim();
    if (editing.source_type === "webcam") body.webcam_index = Number(v.webcam_index);
    await api.patch(`/api/cameras/${editing.id}`, body);
    toast.success(`${editing.camera_code} updated.`);
    setEditing(null);
    cameras.reload();
  };

  const remove = async () => {
    if (!deleting) return;
    setBusy(true);
    try {
      const r = await api.del<{ events_deleted: number }>(`/api/cameras/${deleting.id}`);
      toast.success(`${deleting.camera_code} deleted with ${r.events_deleted} event(s).`);
      setDeleting(null);
      cameras.reload();
      refresh();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const list = cameras.data ?? [];
  return (
    <div>
      <PageHeader
        eyebrow="Registry"
        title="Camera management"
        description="Configure authorized sources: server webcams, RTSP/IP cameras, uploaded video files and operator browser cameras. Stream credentials are encrypted and masked."
        actions={
          <>
            {status && !status.processing_enabled && (
              <Badge tone="fault" dot>
                <Octagon className="size-3" /> Kill switch active
              </Badge>
            )}
            {can("admin") && (
              <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setCreating(true)}>
                Add camera
              </Button>
            )}
          </>
        }
      />
      {cameras.error && !cameras.data ? (
        <Card>
          <ErrorState message={cameras.error} onRetry={cameras.reload} />
        </Card>
      ) : !cameras.data ? (
        <Card>
          <SkeletonRows rows={5} />
        </Card>
      ) : list.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Film className="size-5" />}
            title="No cameras yet"
            description="Add an uploaded video camera to try the pipeline with the bundled sample videos, or connect an authorized RTSP stream."
            action={can("admin") ? <Button variant="primary" onClick={() => setCreating(true)}>Add camera</Button> : undefined}
          />
        </Card>
      ) : (
        <div className="grid gap-5 md:grid-cols-2 2xl:grid-cols-3">
          {list.map((c) => (
            <CameraCard key={c.id} camera={c} onChanged={cameras.reload} onEdit={() => setEditing(c)} onDelete={() => setDeleting(c)} />
          ))}
        </div>
      )}

      <Modal open={creating} onClose={() => setCreating(false)} title="Add camera" description="Only connect cameras you are authorized to process.">
        <CameraForm initial={EMPTY} onSubmit={create} onCancel={() => setCreating(false)} />
      </Modal>
      <Modal open={!!editing} onClose={() => setEditing(null)} title={`Edit ${editing?.camera_code ?? "camera"}`}>
        {editing && (
          <CameraForm
            editing={editing}
            initial={{ ...EMPTY, camera_code: editing.camera_code, name: editing.name, location_label: editing.location_label ?? "", source_type: editing.source_type, enabled: editing.enabled, loop_video: editing.loop_video }}
            onSubmit={update}
            onCancel={() => setEditing(null)}
          />
        )}
      </Modal>
      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        busy={busy}
        onConfirm={remove}
        title={`Delete ${deleting?.camera_code}?`}
        confirmLabel="Delete camera"
        message="The camera, its uploaded video and all of its detection events, sightings and evidence are permanently deleted."
      />
    </div>
  );
}
