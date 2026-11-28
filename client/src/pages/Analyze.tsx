import clsx from "clsx";
import { ArrowLeft, Download, Film, Image as ImageIcon, Play, RotateCcw, ShieldAlert, Square, Trash2, Upload } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type DragEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { LiveViewer } from "../components/LiveViewer";
import { CameraStateBadge, EvidenceImage, ModeBadge, ReviewBadge } from "../components/domain";
import { PageHelp } from "../components/PageHelp";
import { Badge, Button, Card, CardHeader, ConfirmDialog, EmptyState, ErrorState, Field, Input, LinkButton, Notice, PageHeader, SkeletonRows, Table, Tabs, Td, Th } from "../components/ui";
import { UploadProgressBar, useLeaveWarning } from "../components/UploadProgress";
import { api, downloadFile, errorMessage, fetchFile } from "../lib/api";
import { className as classLabel, fileSize, fmt, WEAPON_ADVISORY, WEAPON_REVIEW_LABELS } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { Camera, CameraRuntime, PhotoAnalysis, SampleItem, VideoAnalysisItem, VideoResults } from "../lib/types";
import { chunkedUpload, type UploadProgress } from "../lib/upload";
import { useBusMessages, useEventStream } from "../realtime/EventStream";

const VIDEO_ACCEPT = ".mp4,.avi,.mov,.mkv,.webm,.m4v,.mpg,.mpeg,video/*";
const PHOTO_ACCEPT = ".jpg,.jpeg,.png,.webp,.bmp,image/jpeg,image/png,image/webp,image/bmp";

type TabValue = "video" | "photo";

function DropZone({ accept, disabled, onFile, title, hint, busy, testId }: { accept: string; disabled?: boolean; onFile: (file: File) => void; title: string; hint: ReactNode; busy?: boolean; testId: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const drop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    if (disabled) return;
    const file = event.dataTransfer.files?.[0];
    if (file) onFile(file);
  };
  return (
    <div
      data-testid={testId}
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
      className={clsx(
        "flex flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-10 text-center transition-colors",
        over ? "border-signal-400 bg-signal-400/5" : "border-ink-600 bg-ink-850/60",
        disabled && "opacity-60",
      )}
    >
      <Upload className="size-7 text-ink-300" aria-hidden />
      <p className="mt-3 text-[15px] font-semibold text-ink-50">{title}</p>
      <p className="mt-1 max-w-md text-[12.5px] text-ink-400">{hint}</p>
      <input
        ref={input}
        type="file"
        accept={accept}
        className="sr-only"
        aria-label={title}
        disabled={disabled}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) onFile(file);
          e.target.value = "";
        }}
      />
      <Button className="mt-4" variant="primary" disabled={disabled} loading={busy} onClick={() => input.current?.click()} icon={<Upload className="size-4" />}>
        Choose a file
      </Button>
    </div>
  );
}

function RoleGate({ need, children }: { need: "operator" | "admin"; children: ReactNode }) {
  const { can, user } = useAuth();
  if (can(need)) return <>{children}</>;
  return (
    <Notice tone="warn" title={need === "admin" ? "Admin role needed" : "Operator role needed"}>
      {need === "admin" ? "Uploading and analysing videos is limited to administrators." : "Checking photos is limited to operators and administrators."}{" "}
      {user?.is_demo ? "Change “Viewing as” in the top bar to try it." : "Ask an administrator for access."}
    </Notice>
  );
}

// ------------------------------------------------------------------ video: start

function VideoStart({ samples, onStarted }: { samples: SampleItem[]; onStarted: (camera: Camera) => void }) {
  const { can } = useAuth();
  const [name, setName] = useState("");
  const [progress, setProgress] = useState<UploadProgress | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  useLeaveWarning(progress !== null);
  useEffect(() => () => abort.current?.abort(), []);
  const upload = async (file: File) => {
    const controller = new AbortController();
    abort.current = controller;
    setProgress({ fraction: 0, sentBytes: 0, totalBytes: file.size, phase: "starting" });
    try {
      const camera = await chunkedUpload<Camera>({ file, name: name.trim() || undefined, loopVideo: false, start: true, onProgress: setProgress, signal: controller.signal });
      toast.success(`${camera.name} uploaded. Analysis started.`);
      setName("");
      onStarted(camera);
    } catch (error) {
      if ((error as Error).name === "AbortError") toast.info("Upload cancelled.");
      else toast.error(errorMessage(error));
    } finally {
      abort.current = null;
      setProgress(null);
    }
  };
  const runSample = async (sample: SampleItem) => {
    setBusyKey(sample.key);
    try {
      const camera = await api.post<Camera>("/api/analyze/sample", { key: sample.key });
      toast.success(`Analysing “${sample.title}”.`);
      onStarted(camera);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusyKey(null);
    }
  };
  const videos = samples.filter((s) => s.kind === "video");
  return (
    <div className="grid gap-4 lg:grid-cols-5">
      <Card className="lg:col-span-3">
        <CardHeader title="Step 1 · Upload your video" subtitle="It is processed by the real models at about 10 frames per second, so a 1-minute clip takes roughly 1–2 minutes." />
        <div className="space-y-4 p-5">
          <RoleGate need="admin">
            <Field label="Name (optional)" hint="Shown in the list of analysed videos. Defaults to the file name." htmlFor="video-name">
              <Input id="video-name" value={name} maxLength={120} placeholder="e.g. Gate camera, Monday morning" onChange={(e) => setName(e.target.value)} />
            </Field>
            <DropZone
              testId="video-dropzone"
              accept={VIDEO_ACCEPT}
              disabled={!can("admin") || progress !== null}
              busy={progress !== null}
              onFile={(file) => void upload(file)}
              title={progress !== null ? `Uploading… ${Math.round(progress.fraction * 100)}%` : "Drop a video here"}
              hint="MP4, AVI, MOV, MKV, WEBM, M4V or MPG, up to 500 MB (large files are sent in pieces). Only use video you are allowed to process."
            />
            {progress !== null && <UploadProgressBar progress={progress} onCancel={() => abort.current?.abort()} testId="video-upload-progress" />}
          </RoleGate>
        </div>
      </Card>
      <Card className="lg:col-span-2">
        <CardHeader title="Or try a sample video" subtitle="Bundled with RTVIS, so you can test without your own footage." />
        <ul className="divide-y divide-ink-700">
          {videos.map((sample) => (
            <li key={sample.key} className="px-5 py-4" data-testid={`sample-${sample.key}`}>
              <p className="text-[14px] font-medium text-ink-50">{sample.title}</p>
              <p className="mt-1 text-[12.5px] leading-snug text-ink-300">{sample.description}</p>
              {sample.expected && <p className="mt-1 text-[12px] text-ink-400">Expected: {sample.expected}</p>}
              <p className="mt-1 text-[11.5px] text-ink-400">{sample.credit}</p>
              <div className="mt-2.5 flex flex-wrap gap-2">
                <Button size="sm" variant="primary" disabled={!can("admin") || !sample.available} loading={busyKey === sample.key} onClick={() => void runSample(sample)} icon={<Play className="size-3.5" />}>
                  Analyse this sample
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={!sample.available}
                  onClick={() => downloadFile(`/api/analyze/samples/${sample.key}/file`, undefined, sample.filename).catch((e) => toast.error(errorMessage(e)))}
                  icon={<Download className="size-3.5" />}
                >
                  Download ({fileSize(sample.bytes)})
                </Button>
              </div>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function PastVideos({ onOpen }: { onOpen: (id: string) => void }) {
  const list = useAsync((signal) => api.get<VideoAnalysisItem[]>("/api/analyze/videos", undefined, signal), [], 10000);
  return (
    <Card className="mt-4">
      <CardHeader title="Analysed videos" subtitle="Every uploaded video stays here (and under Cameras) until an admin deletes it." />
      {list.error && !list.data ? (
        <ErrorState message={list.error} onRetry={list.reload} />
      ) : !list.data ? (
        <SkeletonRows rows={3} />
      ) : list.data.length === 0 ? (
        <EmptyState icon={<Film className="size-5" />} title="No videos analysed yet" description="Upload a video or run a sample above. Results will be listed here." />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Video</Th>
              <Th>Status</Th>
              <Th className="text-right">People</Th>
              <Th className="text-right">Recognised</Th>
              <Th className="text-right">Objects</Th>
              <Th className="text-right">Weapon alerts</Th>
              <Th>Added</Th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((v) => (
              <tr key={v.id} className="cursor-pointer hover:bg-ink-850" onClick={() => onOpen(v.id)}>
                <Td>
                  <button type="button" className="text-left font-medium text-ink-50 hover:text-signal-300" onClick={() => onOpen(v.id)}>
                    {v.name}
                  </button>
                  <span className="ml-2 font-mono text-[11.5px] text-ink-400">{v.camera_code}</span>
                </Td>
                <Td>
                  <CameraStateBadge state={v.runtime.state} running={v.runtime.running} />
                </Td>
                <Td className="text-right font-mono">{fmt.int(v.counts.track_entered ?? 0)}</Td>
                <Td className="text-right font-mono">{fmt.int(v.counts.face_recognized ?? 0)}</Td>
                <Td className="text-right font-mono">{fmt.int(v.counts.object_detected ?? 0)}</Td>
                <Td className={clsx("text-right font-mono", (v.counts.weapon_detected ?? 0) > 0 && "text-fault-300")}>{fmt.int(v.counts.weapon_detected ?? 0)}</Td>
                <Td className="text-ink-300">{fmt.relative(v.created_at)}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ video: results

function clock(seconds?: number | null) {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return "--:--";
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function Count({ label, value, tone, hint, className }: { label: string; value: number; tone?: "fault" | "signal"; hint?: string; className?: string }) {
  return (
    <div className={clsx("rounded-md border border-ink-700 bg-ink-850 px-3 py-2.5", className)} title={hint}>
      <p className="text-[11.5px] font-medium tracking-wide text-ink-400 uppercase">{label}</p>
      <p className={clsx("tabular mt-1 font-display text-[22px] font-semibold", tone === "fault" ? "text-fault-300" : tone === "signal" ? "text-signal-300" : "text-ink-50")}>{fmt.int(value)}</p>
    </div>
  );
}

function VideoDetail({ id, onBack }: { id: string; onBack: () => void }) {
  const { can } = useAuth();
  const navigate = useNavigate();
  const { runtimes } = useEventStream();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const results = useAsync((signal) => api.get<VideoResults>(`/api/analyze/videos/${id}`, undefined, signal), [id]);
  const [runtime, setRuntime] = useState<CameraRuntime | null>(null);
  useEffect(() => {
    if (results.data) setRuntime((prev) => prev ?? results.data!.camera.runtime);
  }, [results.data]);
  useEffect(() => {
    if (runtimes[id]) setRuntime((prev) => ({ ...(prev ?? ({} as CameraRuntime)), ...runtimes[id] }));
  }, [runtimes, id]);
  useBusMessages((message) => {
    if (message.type === "event" && message.data.camera_id === id) {
      window.clearTimeout(reloadTimer.current);
      reloadTimer.current = window.setTimeout(results.reload, 1200);
    }
  });
  const reloadTimer = useRef<number | undefined>(undefined);
  // Terminal states are never "running", even if a late status message says so.
  const running = (runtime?.running ?? false) && !["completed", "error", "stopped"].includes(runtime?.state ?? "");
  // While running, poll status for progress (the bus only pushes state changes).
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(async () => {
      try {
        const status = await api.get<{ runtime: CameraRuntime }>(`/api/cameras/${id}/status`);
        setRuntime(status.runtime);
        if (!status.runtime.running) results.reload();
      } catch {
        /* transient */
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [running, id, results]);

  const control = async (action: "start" | "stop") => {
    setBusy(true);
    try {
      const camera = await api.post<Camera>(`/api/cameras/${id}/${action}`);
      setRuntime(camera.runtime);
      toast.success(action === "start" ? "Analysis restarted from the beginning." : "Analysis stopped.");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    setBusy(true);
    try {
      await api.del(`/api/cameras/${id}`);
      toast.success("Video and its analysis entry deleted. Recorded events are kept for the audit trail.");
      onBack();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
      setConfirmDelete(false);
    }
  };
  const [reupload, setReupload] = useState<UploadProgress | null>(null);
  const reuploadInput = useRef<HTMLInputElement>(null);
  useLeaveWarning(reupload !== null);
  const uploadAgain = async (file: File) => {
    setReupload({ fraction: 0, sentBytes: 0, totalBytes: file.size, phase: "starting" });
    try {
      const camera = await chunkedUpload<Camera>({ file, cameraId: id, start: true, onProgress: setReupload });
      setRuntime(camera.runtime);
      toast.success("Video uploaded again. Analysis restarted.");
      results.reload();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setReupload(null);
      if (reuploadInput.current) reuploadInput.current.value = "";
    }
  };

  if (results.error && !results.data) return <ErrorState message={results.error} onRetry={results.reload} />;
  if (!results.data) return <SkeletonRows rows={6} />;
  const data = results.data;
  const counts = { ...data.counts, ...(runtime?.counts ?? {}) };
  const percent = runtime?.progress?.percent ?? (runtime?.state === "completed" ? 100 : null);
  const state = runtime?.state ?? data.camera.runtime.state;
  const fileMissing = !running && data.camera.has_video === false;

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Button variant="ghost" size="sm" icon={<ArrowLeft className="size-4" />} onClick={onBack}>
          All videos
        </Button>
        <h2 className="text-lg font-semibold text-ink-50">{data.camera.name}</h2>
        <span className="font-mono text-[12px] text-ink-400">{data.camera.camera_code}</span>
        <CameraStateBadge state={state} running={running} />
        <span className="flex-1" />
        {can("operator") && running && (
          <Button size="sm" variant="outline" loading={busy} onClick={() => void control("stop")} icon={<Square className="size-3.5" />}>
            Stop
          </Button>
        )}
        {can("operator") && !running && !fileMissing && (
          <Button size="sm" variant="outline" loading={busy} onClick={() => void control("start")} icon={<RotateCcw className="size-3.5" />}>
            Analyse again
          </Button>
        )}
        {can("admin") && fileMissing && (
          <>
            <input ref={reuploadInput} type="file" hidden accept={VIDEO_ACCEPT} onChange={(e) => e.target.files?.[0] && void uploadAgain(e.target.files[0])} />
            <Button size="sm" variant="outline" loading={reupload !== null} onClick={() => reuploadInput.current?.click()} icon={<Upload className="size-3.5" />}>
              Upload the video again
            </Button>
          </>
        )}
        {can("admin") && (
          <Button size="sm" variant="danger" disabled={busy} onClick={() => setConfirmDelete(true)} icon={<Trash2 className="size-3.5" />}>
            Delete
          </Button>
        )}
      </div>
      {fileMissing && (
        <Notice tone="info" title="The results are saved, but the video file is no longer on the server" className="mb-4">
          Uploaded video files are temporary: they are cleared when the hosted server restarts (it sleeps when nobody is using it). Everything found in the video (sightings, weapon alerts, evidence pictures) is kept.
          {can("admin") ? " To replay the video with boxes, upload the same file again." : " An administrator can upload the file again to replay it."}
        </Notice>
      )}
      {reupload && <UploadProgressBar progress={reupload} testId="reupload-progress" />}

      <div className="grid gap-4 xl:grid-cols-5">
        <Card className="overflow-hidden xl:col-span-3">
          <LiveViewer
            cameraId={id}
            idleMessage={
              state === "error"
                ? undefined
                : `${state === "completed" ? "Analysis finished. The results are on the right and below." : "Not being analysed right now."}${
                    can("operator") ? " Press “Analyse again” to replay the video with its boxes." : ""
                  }`
            }
          />
          <div className="border-t border-ink-700 px-4 py-3">
            <div className="flex items-center justify-between text-[12.5px] text-ink-300">
              <span>
                {state === "completed" ? "Finished" : running ? "Analysing" : state === "error" ? "Stopped with an error" : "Not running"}
                {runtime?.message ? ` · ${runtime.message}` : ""}
              </span>
              <span className="font-mono">
                {clock(runtime?.progress?.position_seconds)} / {clock(runtime?.progress?.duration_seconds)}
              </span>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-ink-700" role="progressbar" aria-label="Video analysis progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent ?? 0}>
              <div className={clsx("h-full transition-[width]", state === "error" ? "bg-fault-400" : "bg-signal-400")} style={{ width: `${Math.min(100, Math.max(0, percent ?? 0))}%` }} />
            </div>
            <p className="mt-2 text-[12px] text-ink-400">
              Boxes: lime = registered person (AI match), white = person not recognised, cyan = object, red = possible weapon (verify), dashed = not yet confirmed. The picture only plays while the analysis runs.
            </p>
          </div>
        </Card>
        <div className="space-y-4 xl:col-span-2">
          <Card className="p-4">
            <h3 className="text-[14px] font-semibold text-ink-50">What was found</h3>
            <div className="mt-3 grid grid-cols-2 gap-2.5">
              <Count label="People tracked" value={counts.track_entered ?? data.people_tracked} hint="Separate person tracks (one person can produce several tracks)" />
              <Count label="Recognised" value={counts.face_recognized ?? 0} tone="signal" hint="AI face matches with registered people" />
              <Count label="Unknown faces" value={counts.face_unknown ?? 0} hint="Faces that matched nobody registered" />
              <Count label="Objects" value={counts.object_detected ?? 0} />
              <Count className="col-span-2" label="Weapon-class alerts" hint="Possible weapon-class objects (verify each one)" value={counts.weapon_detected ?? data.weapon_alerts.length} tone={(counts.weapon_detected ?? data.weapon_alerts.length) > 0 ? "fault" : undefined} />
            </div>
            <p className="mt-3 text-[12px] text-ink-400">All results are AI suggestions. Review them before relying on them.</p>
          </Card>
          <Card className="p-4">
            <h3 className="text-[14px] font-semibold text-ink-50">Next steps</h3>
            <div className="mt-3 flex flex-wrap gap-2">
              <LinkButton size="sm" variant="primary" to="/sightings?tab=weapons" icon={<ShieldAlert className="size-3.5" />}>
                Review weapon alerts
              </LinkButton>
              <LinkButton size="sm" variant="outline" to={`/sightings?camera_id=${id}`}>
                Sightings from this video
              </LinkButton>
              <LinkButton size="sm" variant="ghost" to="/reports">
                Make a report
              </LinkButton>
              <Button size="sm" variant="ghost" onClick={() => navigate("/analyze")}>
                Analyse another video
              </Button>
            </div>
          </Card>
        </div>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title={`Weapon-class alerts (${data.weapon_alerts.length})`} subtitle="Each alert is an object seen in at least two analysed frames. It says nothing about any person." />
          {data.weapon_alerts.length === 0 ? (
            <p className="px-5 py-6 text-[13px] text-ink-400">{running ? "None so far." : "No weapon-class objects were reported in this video. Small or partly hidden objects can be missed."}</p>
          ) : (
            <ul className="divide-y divide-ink-700">
              {data.weapon_alerts.map((alert) => (
                <li key={alert.id} className="flex items-center gap-3 px-5 py-3">
                  <EvidenceImage path={`/api/events/${alert.id}/evidence`} available={alert.has_evidence} alt={`Evidence for ${classLabel(alert.detection_class)} alert`} className="h-14 w-24 shrink-0" />
                  <div className="min-w-0 flex-1">
                    <p className="text-[13.5px] font-medium text-fault-300">Possible {classLabel(alert.detection_class).toLowerCase()} · {fmt.pct(alert.detection_confidence)}</p>
                    <p className="text-[12px] text-ink-400">{fmt.dateTime(alert.event_time)}</p>
                  </div>
                  <span title={WEAPON_REVIEW_LABELS[alert.human_review_status]}>
                    <ReviewBadge status={alert.human_review_status} />
                  </span>
                </li>
              ))}
            </ul>
          )}
          {data.weapon_alerts.length > 0 && <p className="border-t border-ink-700 px-5 py-3 text-[12px] text-ink-400">{WEAPON_ADVISORY}</p>}
        </Card>
        <Card>
          <CardHeader title="People and objects" subtitle="Recognition only works for people registered (with consent) before the video was analysed." />
          <div className="space-y-4 p-5">
            <div>
              <p className="text-[12px] font-medium tracking-wide text-ink-400 uppercase">Recognised people</p>
              {data.recognized_people.length === 0 ? (
                <p className="mt-1 text-[13px] text-ink-400">
                  Nobody recognised. {data.unidentified_people > 0 ? `${data.unidentified_people} person track(s) stayed Unknown.` : ""} To test recognition, register a face first (Start here › Register a face).
                </p>
              ) : (
                <ul className="mt-1.5 space-y-1.5">
                  {data.recognized_people.map((p) => (
                    <li key={p.person_id} className="flex items-center gap-2 text-[13px]">
                      <Link to={`/people/${p.person_id}`} className="font-medium text-ink-50 hover:text-signal-300">
                        {p.full_name}
                      </Link>
                      <span className="font-mono text-[11.5px] text-ink-400">{p.roll_number}</span>
                      {p.is_synthetic && <ModeBadge mode="demo" />}
                      <span className="text-ink-400">· {p.sightings} sighting(s) · best match {fmt.score(p.best_match)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div>
              <p className="text-[12px] font-medium tracking-wide text-ink-400 uppercase">Objects</p>
              {data.objects.length === 0 ? (
                <p className="mt-1 text-[13px] text-ink-400">No objects from the selected classes.</p>
              ) : (
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {data.objects.map((o) => (
                    <Badge key={o.class} tone="neutral">
                      {classLabel(o.class)} · {o.count}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          </div>
        </Card>
      </div>
      <ConfirmDialog
        open={confirmDelete}
        title="Delete this video?"
        confirmLabel="Delete video"
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setConfirmDelete(false)}
        message="The uploaded file and its entry are removed. Events already recorded from it stay in the history for the audit trail."
      />
    </div>
  );
}

// ------------------------------------------------------------------ photo

// Same palette as the live overlay (LiveViewer) so the meaning of each colour never changes.
const BOX_COLOURS = { weapon: "#f87171", face_match: "#c5f277", face_unknown: "#e4e8e6", object: "#6cc4d9" };

function PhotoResult({ url, result }: { url: string; result: PhotoAnalysis }) {
  const [showObjects, setShowObjects] = useState(true);
  const boxes = useMemo(() => {
    const items: { key: string; bbox: [number, number, number, number]; colour: string; label: string; dashed?: boolean }[] = [];
    result.weapons.forEach((w, i) =>
      items.push({ key: `w${i}`, bbox: w.bbox, colour: BOX_COLOURS.weapon, label: `${w.below_threshold ? "Low-confidence" : "Possible"} ${w.label.toLowerCase()} ${Math.round(w.confidence * 100)}%`, dashed: w.below_threshold }),
    );
    result.faces.forEach((f, i) =>
      items.push({ key: `f${i}`, bbox: f.bbox, colour: f.matched ? BOX_COLOURS.face_match : BOX_COLOURS.face_unknown, label: f.matched ? `${f.full_name} ${fmt.score(f.similarity)}` : f.result === "face_too_small" ? "Face too small" : "Unknown face" }),
    );
    if (showObjects) result.objects.forEach((o, i) => items.push({ key: `o${i}`, bbox: o.bbox, colour: BOX_COLOURS.object, label: `${classLabel(o.class)} ${Math.round(o.confidence * 100)}%` }));
    return items;
  }, [result, showObjects]);
  const alerts = result.weapons.filter((w) => !w.below_threshold);
  const low = result.weapons.filter((w) => w.below_threshold);
  return (
    <div className="grid gap-4 xl:grid-cols-5">
      <Card className="overflow-hidden xl:col-span-3">
        <div className="relative bg-black">
          <img src={url} alt="Checked photo" className="block h-auto w-full" />
          <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden>
            {boxes.map((b) => (
              <rect key={b.key} x={b.bbox[0] * 1000} y={b.bbox[1] * 1000} width={(b.bbox[2] - b.bbox[0]) * 1000} height={(b.bbox[3] - b.bbox[1]) * 1000} fill="none" stroke={b.colour} strokeWidth={b.colour === BOX_COLOURS.weapon ? 5 : 3} strokeDasharray={b.dashed ? "12 8" : undefined} vectorEffect="non-scaling-stroke" />
            ))}
          </svg>
          {boxes.map((b) => (
            <span key={`${b.key}-label`} className="absolute rounded px-1.5 py-0.5 text-[11px] font-semibold text-ink-950" style={{ left: `${b.bbox[0] * 100}%`, top: `max(0px, calc(${b.bbox[1] * 100}% - 20px))`, background: b.colour }}>
              {b.label}
            </span>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-4 border-t border-ink-700 px-4 py-2.5 text-[12px] text-ink-300">
          <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: BOX_COLOURS.weapon }} /> possible weapon</span>
          <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: BOX_COLOURS.face_match }} /> registered face</span>
          <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: BOX_COLOURS.face_unknown }} /> unknown face</span>
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={showObjects} onChange={(e) => setShowObjects(e.target.checked)} /> show people & objects (cyan)
          </label>
        </div>
      </Card>
      <div className="space-y-4 xl:col-span-2">
        <Card className="p-4" data-testid="photo-findings">
          <h3 className="text-[14px] font-semibold text-ink-50">What the models found</h3>
          <ul className="mt-3 space-y-2 text-[13.5px]">
            <li className={clsx(alerts.length ? "text-fault-300" : "text-ink-200")}>
              {alerts.length
                ? `${alerts.length} possible weapon-class object${alerts.length > 1 ? "s" : ""}: ${alerts.map((w) => `${w.label} (${Math.round(w.confidence * 100)}%)`).join(", ")}.`
                : "No weapon-class object above the alert threshold."}
            </li>
            {low.length > 0 && (
              <li className="text-ink-300">
                {low.length} low-confidence candidate{low.length > 1 ? "s" : ""} below the {Math.round(result.weapon_threshold * 100)}% threshold (dashed): {low.map((w) => `${w.label} ${Math.round(w.confidence * 100)}%`).join(", ")}. Cameras would not alert on these.
              </li>
            )}
            <li className="text-ink-200">
              {result.summary.faces === 0
                ? "No face found."
                : `${result.summary.faces} face${result.summary.faces > 1 ? "s" : ""}: ${result.summary.recognized} recognised, ${result.summary.faces - result.summary.recognized} not registered or too small.`}
            </li>
            {result.faces
              .filter((f) => f.matched)
              .map((f, i) => (
                <li key={i} className="text-signal-300">
                  AI match: {f.full_name} ({f.roll_number}), similarity {fmt.score(f.similarity)} vs threshold {fmt.score(result.recognition_threshold)}.
                </li>
              ))}
            <li className="text-ink-200">
              {result.summary.people} {result.summary.people === 1 ? "person" : "people"} and {result.summary.objects} other object{result.summary.objects === 1 ? "" : "s"} detected.
            </li>
          </ul>
          {Object.keys(result.errors).length > 0 && (
            <Notice tone="warn" title="Some checks could not run" className="mt-3">
              {Object.entries(result.errors).map(([k, v]) => (
                <span key={k} className="block">
                  {k}: {v}
                </span>
              ))}
            </Notice>
          )}
          <p className="mt-3 text-[12px] text-ink-400">{result.advisory}</p>
          <p className="mt-1 text-[12px] text-ink-400">{result.note} The photo was not stored.</p>
        </Card>
        <Card className="p-4 text-[12.5px] text-ink-300">
          <h3 className="text-[13px] font-semibold text-ink-100">Models used</h3>
          <ul className="mt-2 space-y-1">
            {Object.entries(result.models).map(([k, v]) => (
              <li key={k}>
                <span className="text-ink-400">{k}:</span> <span className="font-mono">{v}</span> {result.timings_ms[k] !== undefined && <span className="text-ink-400">({Math.round(result.timings_ms[k])} ms)</span>}
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

function PhotoTab({ samples }: { samples: SampleItem[] }) {
  const { can } = useAuth();
  const [busy, setBusy] = useState<string | null>(null);
  const [result, setResult] = useState<{ url: string; data: PhotoAnalysis; name: string } | null>(null);
  useEffect(() => () => void (result && URL.revokeObjectURL(result.url)), [result]);
  const check = async (file: File, label: string) => {
    setBusy(label);
    try {
      const form = new FormData();
      form.append("file", file);
      const data = await api.upload<PhotoAnalysis>("/api/analyze/photo", form);
      setResult({ url: URL.createObjectURL(file), data, name: file.name });
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(null);
    }
  };
  const photos = samples.filter((s) => s.kind !== "video");
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader title="Check one photo" subtitle="Finds possible weapons, people, objects and registered faces. Nothing is saved." />
          <div className="p-5">
            <RoleGate need="operator">
              <DropZone testId="photo-dropzone" accept={PHOTO_ACCEPT} disabled={!can("operator") || busy !== null} busy={busy === "upload"} onFile={(file) => void check(file, "upload")} title="Drop a photo here" hint="JPG, PNG, WEBP or BMP up to 15 MB." />
            </RoleGate>
          </div>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Or use a sample photo" subtitle="Real photos (CC BY 2.0) and AI-generated fictional faces." />
          <ul className="divide-y divide-ink-700">
            {photos.map((sample) => (
              <li key={sample.key} className="flex items-start gap-3 px-5 py-3" data-testid={`sample-${sample.key}`}>
                <div className="min-w-0 flex-1">
                  <p className="text-[13.5px] font-medium text-ink-50">{sample.title}</p>
                  <p className="text-[12px] leading-snug text-ink-400">{sample.description}</p>
                  <p className="text-[11px] text-ink-400">{sample.credit}</p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!can("operator") || !sample.available || busy !== null}
                  loading={busy === sample.key}
                  onClick={async () => {
                    try {
                      setBusy(sample.key);
                      const file = await fetchFile(`/api/analyze/samples/${sample.key}/file`, sample.filename);
                      await check(file, sample.key);
                    } catch (error) {
                      toast.error(errorMessage(error));
                      setBusy(null);
                    }
                  }}
                >
                  Check
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      {result && (
        <div>
          <p className="mb-2 text-[12.5px] text-ink-400">
            Result for <span className="font-mono text-ink-200">{result.name}</span>
          </p>
          <PhotoResult url={result.url} result={result.data} />
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ page

export default function Analyze() {
  const [params, setParams] = useSearchParams();
  const tab: TabValue = params.get("tab") === "photo" ? "photo" : "video";
  const videoId = params.get("video");
  const samples = useAsync((signal) => api.get<SampleItem[]>("/api/analyze/samples", undefined, signal), []);
  const setTab = (value: TabValue) => setParams(value === "photo" ? { tab: "photo" } : {});
  const openVideo = (id: string) => setParams({ video: id });

  return (
    <div>
      <PageHeader
        eyebrow="Analyse media"
        title="Analyse a video or photo"
        description="Use your own footage or the bundled samples. Videos are processed by the same models as live cameras; photos give an instant check."
      />
      <PageHelp
        id="analyze"
        summary="Upload a video (admin) or a photo (operator), or pick a sample. Watch the boxes appear, then read the results and review any weapon-class alerts."
        steps={[
          { title: "Pick a video or photo", body: "Drop your own file, or press “Analyse this sample” to try the 15-second clip with a knife and a handgun." },
          { title: "Watch it being analysed", body: "The video plays with boxes drawn on it and a progress bar. You can leave the page; it keeps running." },
          { title: "Read the results", body: "Counts of people, recognised faces, objects and weapon-class alerts, with evidence pictures." },
          { title: "Review", body: "Open Review weapon alerts and mark each one “Confirm weapon present” or “False alarm”." },
        ]}
        tips={[
          "To see face recognition work, first register a face (Start here › Register a face), then analyse the synthetic walkthrough video.",
          "Weapon detection is advisory: in photo tests it caught about two thirds of knives and three quarters of handguns, and missed objects smaller than about 1% of the picture.",
        ]}
        role="Videos: Admin · Photos: Operator or Admin · Results: everyone"
      />
      {!videoId && (
        <div className="mb-4">
          <Tabs<TabValue>
            tabs={[
              { value: "video", label: "Video" },
              { value: "photo", label: "Photo" },
            ]}
            value={tab}
            onChange={setTab}
          />
        </div>
      )}
      {samples.error && <Notice tone="warn" className="mb-4">Samples could not be loaded: {samples.error}</Notice>}
      {videoId ? (
        <VideoDetail id={videoId} onBack={() => setParams({})} />
      ) : tab === "video" ? (
        <>
          <VideoStart samples={samples.data ?? []} onStarted={(camera) => openVideo(camera.id)} />
          <PastVideos onOpen={openVideo} />
        </>
      ) : (
        <PhotoTab samples={samples.data ?? []} />
      )}
      <p className="mt-6 flex items-center gap-2 text-[12px] text-ink-400">
        <ImageIcon className="size-3.5" aria-hidden /> Sample photo credits are listed with each sample. Only analyse media you are authorised to process.
      </p>
    </div>
  );
}
