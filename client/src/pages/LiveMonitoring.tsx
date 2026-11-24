import clsx from "clsx";
import { Grid2x2, Play, PlugZap, RefreshCw, Square, Square as SingleIcon } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { BrowserRelay } from "../components/BrowserRelay";
import { CameraStateBadge, EventTypeBadge, ModeBadge } from "../components/domain";
import { useSystem } from "../components/Layout";
import { LiveViewer, type ViewerState } from "../components/LiveViewer";
import { EventDrawer } from "../components/RecordDrawers";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorState, KeyValue, LinkButton, Mono, Notice, PageHeader, SkeletonRows } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { className, fmt, SOURCE_LABELS } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { Camera, CameraTestResult, DetectionEvent, Page } from "../lib/types";
import { useBusMessages, useEventStream } from "../realtime/EventStream";

function CameraControls({ camera, onChanged }: { camera: Camera; onChanged: () => void }) {
  const { can } = useAuth();
  const { status, refresh } = useSystem();
  const [busy, setBusy] = useState<string | null>(null);
  if (!can("operator")) return <p className="text-[12.5px] text-ink-400">Viewer role: stream controls are disabled.</p>;

  const act = async (action: "start" | "stop" | "reconnect" | "test") => {
    setBusy(action);
    try {
      if (action === "test") {
        const r = await api.post<CameraTestResult>(`/api/cameras/${camera.id}/test`);
        if (r.ok) toast.success(`Connection OK · ${r.width}×${r.height}${r.fps ? ` @ ${r.fps.toFixed(0)} fps` : ""} · ${r.elapsed_ms} ms`);
        else toast.error(r.message);
      } else {
        await api.post(`/api/cameras/${camera.id}/${action}`);
        toast.success(action === "start" ? `${camera.camera_code} starting…` : action === "stop" ? `${camera.camera_code} stopped.` : `${camera.camera_code} reconnecting…`);
      }
      onChanged();
      refresh();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(null);
    }
  };

  const halted = status && !status.processing_enabled;
  const needsVideo = camera.source_type === "upload" && !camera.has_video;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {camera.runtime.running ? (
          <Button size="sm" variant="danger" icon={<Square className="size-3.5" />} loading={busy === "stop"} onClick={() => act("stop")}>
            Stop
          </Button>
        ) : (
          camera.source_type !== "browser" && (
            <Button size="sm" variant="primary" icon={<Play className="size-3.5" />} loading={busy === "start"} disabled={!!halted || needsVideo || !camera.enabled} onClick={() => act("start")}>
              Start
            </Button>
          )
        )}
        {camera.runtime.running && camera.source_type !== "browser" && (
          <Button size="sm" variant="outline" icon={<RefreshCw className="size-3.5" />} loading={busy === "reconnect"} onClick={() => act("reconnect")}>
            Reconnect
          </Button>
        )}
        {camera.source_type !== "browser" && camera.source_type !== "demo" && (
          <Button size="sm" variant="ghost" icon={<PlugZap className="size-3.5" />} loading={busy === "test"} onClick={() => act("test")}>
            Test connection
          </Button>
        )}
      </div>
      {halted && <Notice tone="fault">Processing is halted by the kill switch. Resume it from the top bar to start streams.</Notice>}
      {needsVideo && (
        <Notice tone="warn">
          No video uploaded yet. <Link to="/cameras" className="underline">Upload one in Camera management</Link>.
        </Notice>
      )}
      {!camera.enabled && <Notice tone="warn">This camera is disabled. Enable it in Camera management.</Notice>}
      {camera.source_type === "browser" && !halted && <BrowserRelay cameraId={camera.id} running={camera.runtime.running} onChanged={onChanged} />}
      {camera.runtime.state === "error" && camera.runtime.message && <Notice tone="fault">{camera.runtime.message}</Notice>}
    </div>
  );
}

function DetectionsPanel({ view }: { view: ViewerState | null }) {
  const detections = view?.meta?.detections ?? [];
  return (
    <Card>
      <CardHeader title="In frame now" subtitle={view?.meta ? `${detections.length} detection(s) · threshold ${fmt.score(view.meta.threshold)}` : "No frame yet"} />
      {detections.length === 0 ? (
        <p className="px-5 py-6 text-center text-[13px] text-ink-400">No detections in the current frame.</p>
      ) : (
        <ul className="max-h-[300px] divide-y divide-ink-800 overflow-y-auto">
          {detections.map((d, i) => (
            <li key={`${d.track_id ?? "x"}-${i}`} className="flex items-center gap-3 px-5 py-2">
              <Mono className="w-10 text-ink-400">{d.track_number !== null ? `#${d.track_number}` : "—"}</Mono>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] text-ink-100">
                  {d.class === "person" ? (d.identity ? d.identity.name : d.identity_status === "unknown" ? "Unknown" : "Person") : className(d.class)}
                </span>
                <span className="block font-mono text-[11px] text-ink-400">
                  det {d.confidence.toFixed(2)}
                  {d.identity ? ` · sim ${d.identity.similarity.toFixed(2)} · ${d.identity.roll_number}` : d.class === "person" ? ` · ${d.identity_status ?? "pending"}` : ""}
                </span>
              </span>
              {d.class === "person" && d.identity_status === "matched" && <Badge tone="signal">AI match</Badge>}
              {d.class === "person" && d.identity_status === "unknown" && <Badge tone="muted">Unknown</Badge>}
              {!d.confirmed && <Badge tone="muted">tentative</Badge>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function LiveMonitoring() {
  const [params, setParams] = useSearchParams();
  const [layout, setLayout] = useState<"single" | "grid">("single");
  const [view, setView] = useState<ViewerState | null>(null);
  const [eventId, setEventId] = useState<string | null>(null);
  const { runtimes, recent } = useEventStream();
  const cameras = useAsync((signal) => api.get<Camera[]>("/api/cameras", undefined, signal), [], 15000);
  useBusMessages((m) => {
    if (m.type === "camera_status") cameras.setData((prev) => prev?.map((c) => (c.id === m.camera_id ? { ...c, runtime: { ...c.runtime, ...m.data } } : c)));
  });

  const list = useMemo(() => (cameras.data ?? []).map((c) => ({ ...c, runtime: runtimes[c.id] ? { ...c.runtime, ...runtimes[c.id] } : c.runtime })), [cameras.data, runtimes]);
  const selectedId = params.get("camera") ?? list.find((c) => c.runtime.running)?.id ?? list[0]?.id ?? null;
  const selected = list.find((c) => c.id === selectedId) ?? null;
  const running = list.filter((c) => c.runtime.running);
  const select = useCallback((id: string) => setParams({ camera: id }, { replace: true }), [setParams]);
  useEffect(() => setView(null), [selectedId]);

  // Stored history for the selected camera (so the panel is filled after a page load),
  // merged with events pushed over the WebSocket since then.
  const history = useAsync(
    (signal) =>
      selectedId
        ? api.get<Page<DetectionEvent>>(
            "/api/events",
            { camera_id: [selectedId], event_type: ["track_entered", "object_detected", "face_recognized", "face_unknown"], page_size: 10, order: "desc" },
            signal,
          )
        : Promise.resolve(null),
    [selectedId],
    30000,
  );
  const cameraEvents = useMemo(() => {
    const seen = new Set<string>();
    const merged: DetectionEvent[] = [];
    const live = recent.filter((e) => e.camera_id === selectedId && e.event_type !== "track_exited");
    for (const e of [...live, ...(history.data?.items ?? [])]) {
      if (seen.has(e.id)) continue;
      seen.add(e.id);
      merged.push(e);
    }
    return merged.sort((a, b) => Date.parse(b.event_time) - Date.parse(a.event_time)).slice(0, 10);
  }, [recent, history.data, selectedId]);
  const meta = view?.meta;

  return (
    <div>
      <PageHeader
        eyebrow="Monitor"
        title="Live monitoring"
        description="Frames are processed server-side by YOLOv8 + ByteTrack, with ArcFace matching for enrolled, authorized individuals. Boxes, confidences and track IDs come straight from the pipeline."
        actions={
          <div className="flex rounded-md border border-ink-600 p-0.5" role="group" aria-label="Layout">
            <Button size="sm" variant={layout === "single" ? "secondary" : "ghost"} icon={<SingleIcon className="size-3.5" />} onClick={() => setLayout("single")}>
              Single
            </Button>
            <Button size="sm" variant={layout === "grid" ? "secondary" : "ghost"} icon={<Grid2x2 className="size-3.5" />} onClick={() => setLayout("grid")}>
              Grid
            </Button>
          </div>
        }
      />

      {cameras.error && !cameras.data ? (
        <Card>
          <ErrorState message={cameras.error} onRetry={cameras.reload} />
        </Card>
      ) : !cameras.data ? (
        <Card>
          <SkeletonRows rows={6} />
        </Card>
      ) : list.length === 0 ? (
        <Card>
          <EmptyState title="No cameras configured" description="Add a webcam, RTSP stream, uploaded video or browser camera first." action={<LinkButton to="/cameras" variant="primary">Add a camera</LinkButton>} />
        </Card>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[260px_1fr_320px] lg:grid-cols-[240px_1fr]">
          <Card className="h-fit">
            <CardHeader title="Cameras" subtitle={`${running.length} running`} />
            <ul className="divide-y divide-ink-800">
              {list.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    onClick={() => {
                      select(c.id);
                      setLayout("single");
                    }}
                    aria-current={c.id === selectedId}
                    className={clsx("flex w-full flex-col gap-1 px-4 py-3 text-left transition-colors duration-150", c.id === selectedId ? "bg-ink-800" : "hover:bg-ink-850")}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <Mono className="text-ink-50">{c.camera_code}</Mono>
                      <CameraStateBadge state={c.runtime.running ? c.runtime.state : "stopped"} />
                    </span>
                    <span className="truncate text-[12.5px] text-ink-300">{c.name}</span>
                    <span className="flex items-center gap-1.5 text-[11.5px] text-ink-400">
                      {SOURCE_LABELS[c.source_type]}
                      {c.is_demo && <ModeBadge mode="demo" />}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>

          <div className="min-w-0 space-y-4">
            {layout === "grid" ? (
              running.length === 0 ? (
                <Card>
                  <EmptyState title="No running streams" description="Start a camera to see it in the grid." />
                </Card>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2">
                  {running.map((c) => (
                    <button key={c.id} type="button" className="text-left" onClick={() => { select(c.id); setLayout("single"); }}>
                      <LiveViewer cameraId={c.id} compact className="aspect-video" />
                      <span className="mt-1.5 flex items-center gap-2 text-[12.5px] text-ink-300">
                        <Mono className="text-ink-100">{c.camera_code}</Mono> {c.name}
                      </span>
                    </button>
                  ))}
                </div>
              )
            ) : selected ? (
              <>
                <LiveViewer key={selected.id} cameraId={selected.id} onUpdate={setView} className="aspect-video w-full" />
                <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-lg border border-ink-700 bg-ink-900 px-4 py-2.5 font-mono text-[12px] text-ink-300">
                  <span className="text-ink-100">{selected.camera_code}</span>
                  {meta ? <ModeBadge mode={meta.mode} /> : <CameraStateBadge state={selected.runtime.running ? selected.runtime.state : "stopped"} />}
                  <span className="tabular">fps {meta?.fps?.toFixed(1) ?? "—"}</span>
                  <span className="tabular">latency {meta?.latency_ms !== null && meta?.latency_ms !== undefined ? `${Math.round(meta.latency_ms)} ms` : "—"}</span>
                  <span className="tabular">tracks {meta?.active_tracks ?? "—"}</span>
                  <span className="tabular">frames {fmt.int(meta?.frames_processed ?? selected.runtime.frames_processed)}</span>
                  <span className="tabular ml-auto">{meta ? fmt.time(meta.timestamp) : ""}</span>
                </div>
                <Card>
                  <CardHeader title={selected.name} subtitle={`${SOURCE_LABELS[selected.source_type]}${selected.location_label ? ` · ${selected.location_label}` : ""}`} />
                  <div className="space-y-5 p-5">
                    <CameraControls camera={selected} onChanged={cameras.reload} />
                    <KeyValue
                      items={[
                        ["Source", <Mono key="s" className="break-all">{selected.source_display ?? "—"}</Mono>],
                        ["State", <CameraStateBadge key="st" state={selected.runtime.running ? selected.runtime.state : "stopped"} />],
                        ["Started", fmt.dateTime(selected.runtime.started_at)],
                        ["Loop video", selected.source_type === "upload" ? (selected.loop_video ? "Yes" : "No") : "—"],
                        ["Last seen", fmt.relative(selected.last_seen_at)],
                      ]}
                    />
                  </div>
                </Card>
              </>
            ) : null}
            <p className="text-[12px] text-ink-400">
              Legend: <span className="text-signal-300">lime</span> = AI match above threshold · <span className="text-ink-100">white</span> = Unknown · <span className="text-ink-300">grey</span> = identifying or no face · <span className="text-info-400">cyan</span> = object · dashed = tentative track. AI matches need human verification.
            </p>
          </div>

          <div className="space-y-4 lg:col-span-2 xl:col-span-1">
            <DetectionsPanel view={view} />
            <Card>
              <CardHeader title="Recent events" subtitle="This camera · stored history plus real-time updates" />
              {cameraEvents.length === 0 ? (
                <p className="px-5 py-6 text-center text-[13px] text-ink-400">No events from this camera yet.</p>
              ) : (
                <ul className="divide-y divide-ink-800">
                  {cameraEvents.map((e) => (
                    <li key={e.id}>
                      <button type="button" onClick={() => setEventId(e.id)} className="flex w-full items-center gap-3 px-5 py-2 text-left hover:bg-ink-850">
                        <span className="tabular w-16 font-mono text-[11.5px] text-ink-400">{fmt.time(e.event_time)}</span>
                        <EventTypeBadge type={e.event_type} />
                        <span className="min-w-0 flex-1 truncate text-[12.5px] text-ink-300">{e.person?.full_name ?? (e.event_type === "object_detected" ? className(e.detection_class) : "")}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      )}
      <EventDrawer eventId={eventId} onClose={() => setEventId(null)} />
    </div>
  );
}
