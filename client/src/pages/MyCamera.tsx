import clsx from "clsx";
import { Camera as CameraIcon, ScanFace, ShieldAlert, UserPlus, UserRound } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { BrowserRelay } from "../components/BrowserRelay";
import { LiveViewer, type ViewerState } from "../components/LiveViewer";
import { PageHelp } from "../components/PageHelp";
import { Badge, Card, CardHeader, ErrorState, LinkButton, Notice, PageHeader, SkeletonRows } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { className as classLabel, fmt, WEAPON_ADVISORY } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { Camera, CameraRuntime, DetectionEvent, OverlayDetection, Page, Person } from "../lib/types";
import { useBusMessages, useEventStream } from "../realtime/EventStream";

const RECENT_LIMIT = 12;

function PersonRow({ d }: { d: OverlayDetection }) {
  const matched = d.identity_status === "matched" && d.identity;
  const status = matched
    ? `AI match · similarity ${d.identity!.similarity.toFixed(2)}`
    : d.identity_status === "unknown"
      ? "Face seen, matches nobody registered"
      : d.identity_status === "no_face"
        ? "Face not visible: look at the camera"
        : "Checking the face…";
  return (
    <li className="flex items-center gap-3 px-4 py-3" data-testid={matched ? "in-view-matched" : "in-view-person"}>
      <span className={clsx("grid size-9 shrink-0 place-items-center rounded-full", matched ? "bg-signal-400/15 text-signal-300" : "bg-ink-700 text-ink-300")}>
        <UserRound className="size-4.5" aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <p className={clsx("truncate text-[14px] font-semibold", matched ? "text-signal-200" : "text-ink-100")}>
          {matched ? (
            <Link to={`/people/${d.identity!.person_id}`} className="hover:underline">
              {d.identity!.name}
            </Link>
          ) : d.identity_status === "unknown" ? (
            "Unknown person"
          ) : (
            "Person"
          )}
          {matched && (
            <>
              {" "}
              <span className="ml-1 font-mono text-[12px] font-normal text-ink-400">{d.identity!.roll_number}</span>
            </>
          )}
        </p>
        <p className="text-[12px] text-ink-400">{status}</p>
      </div>
      {d.track_number !== null && <span className="font-mono text-[11.5px] text-ink-500">#{d.track_number}</span>}
    </li>
  );
}

function InView({ view, active }: { view: ViewerState | null; active: boolean }) {
  const detections = view?.meta?.detections ?? [];
  const people = detections
    .filter((d) => d.class === "person" && d.kind !== "weapon")
    .sort((a, b) => Number(b.identity_status === "matched") - Number(a.identity_status === "matched"));
  const weapons = detections.filter((d) => d.kind === "weapon");
  const objects = detections.filter((d) => d.class !== "person" && d.kind !== "weapon");
  const objectCounts = objects.reduce<Record<string, number>>((acc, d) => ({ ...acc, [d.class]: (acc[d.class] ?? 0) + 1 }), {});
  const live = active && view?.connection === "open" && !!view.meta;
  return (
    <Card data-testid="in-view-panel">
      <CardHeader
        title="In view now"
        subtitle={live ? `${people.length} ${people.length === 1 ? "person" : "people"} in the picture` : "Starts when your camera is on"}
        actions={live ? <Badge tone="signal" dot>Live</Badge> : <Badge>Idle</Badge>}
      />
      {!live ? (
        <p className="px-4 pb-4 text-[13px] text-ink-400">Press “Start my camera”. Everyone the AI sees is listed here, with a name if their face matches someone registered.</p>
      ) : people.length === 0 && objects.length === 0 && weapons.length === 0 ? (
        <p className="px-4 pb-4 text-[13px] text-ink-400">Nobody in the picture right now.</p>
      ) : (
        <>
          {people.length > 0 && <ul className="divide-y divide-ink-700 border-t border-ink-700">{people.map((d, i) => <PersonRow key={d.track_id ?? `p${i}`} d={d} />)}</ul>}
          {objects.length > 0 && (
            <div className="flex flex-wrap gap-1.5 border-t border-ink-700 px-4 py-3">
              <span className="mr-1 text-[12px] text-ink-400">Objects:</span>
              {Object.entries(objectCounts).map(([name, count]) => (
                <Badge key={name} tone="info">
                  {classLabel(name)}
                  {count > 1 ? ` × ${count}` : ""}
                </Badge>
              ))}
            </div>
          )}
          {weapons.length > 0 && (
            <div className="border-t border-ink-700 p-3">
              <Notice tone="fault" title={`Possible weapon-class object in view (${weapons.map((w) => w.label ?? classLabel(w.class)).join(", ")})`}>
                {WEAPON_ADVISORY}
              </Notice>
            </div>
          )}
        </>
      )}
    </Card>
  );
}

function RecentRecognitions({ cameraId }: { cameraId: string }) {
  const initial = useAsync(
    (signal) => api.get<Page<DetectionEvent>>("/api/events", { camera_id: [cameraId], event_type: ["face_recognized"], page_size: RECENT_LIMIT }, signal),
    [cameraId],
  );
  const [live, setLive] = useState<DetectionEvent[]>([]);
  useBusMessages(
    useCallback(
      (message) => {
        if (message.type === "event" && message.data.camera_id === cameraId && message.data.event_type === "face_recognized")
          setLive((prev) => [message.data, ...prev.filter((e) => e.id !== message.data.id)].slice(0, RECENT_LIMIT));
      },
      [cameraId],
    ),
  );
  const items = useMemo(() => {
    const seen = new Set<string>();
    return [...live, ...(initial.data?.items ?? [])].filter((e) => (seen.has(e.id) ? false : (seen.add(e.id), true))).slice(0, RECENT_LIMIT);
  }, [live, initial.data]);
  return (
    <Card data-testid="recent-recognitions">
      <CardHeader
        title="Recognised on this camera"
        subtitle="Saved as sightings, with an evidence picture"
        actions={
          <LinkButton size="sm" variant="ghost" to={`/sightings?camera_id=${cameraId}`}>
            All sightings
          </LinkButton>
        }
      />
      {initial.loading && !initial.data ? (
        <div className="px-4 pb-4">
          <SkeletonRows rows={3} />
        </div>
      ) : items.length === 0 ? (
        <p className="px-4 pb-4 text-[13px] text-ink-400">Nobody has been recognised on your camera yet.</p>
      ) : (
        <ul className="divide-y divide-ink-700 border-t border-ink-700">
          {items.map((event) => (
            <li key={event.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
              <div className="min-w-0">
                <p className="truncate text-[13.5px] font-medium text-ink-50">
                  {event.person ? (
                    <Link to={`/people/${event.person.id}`} className="hover:underline">
                      {event.person.full_name}
                    </Link>
                  ) : (
                    "Registered person"
                  )}
                  {event.person && <span className="ml-2 font-mono text-[11.5px] text-ink-400">{event.person.roll_number}</span>}
                </p>
                <p className="text-[12px] text-ink-400">
                  {fmt.dateTime(event.event_time)} · similarity {fmt.score(event.face_match_confidence)}
                </p>
              </div>
              <Badge tone="signal">AI match</Badge>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function MyCameraPage() {
  const { can, user } = useAuth();
  const { runtimes } = useEventStream();
  const [camera, setCamera] = useState<Camera | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<ViewerState | null>(null);
  const [active, setActive] = useState(false);
  const allowed = can("operator");
  const enrolled = useAsync((signal) => api.get<Page<Person>>("/api/people", { page: 1, page_size: 200, active: true }, signal), []);
  const withFace = enrolled.data?.items.filter((p) => p.enrollment_count > 0) ?? [];

  const load = useCallback(async () => {
    setError(null);
    try {
      setCamera(await api.post<Camera>("/api/cameras/personal"));
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);
  useEffect(() => {
    if (allowed) void load();
  }, [allowed, load]);

  const refresh = useCallback(async () => {
    if (!camera) return;
    try {
      const status = await api.get<{ runtime: CameraRuntime }>(`/api/cameras/${camera.id}/status`);
      setCamera((prev) => (prev ? { ...prev, runtime: status.runtime } : prev));
    } catch {
      /* transient */
    }
  }, [camera]);
  const runtime: Partial<CameraRuntime> = { ...(camera?.runtime ?? {}), ...(camera ? (runtimes[camera.id] ?? {}) : {}) };
  const running = Boolean(runtime.running) && !["stopped", "error"].includes(runtime.state ?? "");

  return (
    <div>
      <PageHeader
        eyebrow="Live recognition"
        title="Use my camera"
        description="Point this device's camera at people. Anyone whose face is registered gets a name tag; everyone else is shown as unknown. Matches are AI suggestions, so check before acting on them."
      />
      <PageHelp
        id="my-camera"
        summary="Your browser sends the camera picture to the RTVIS server, which runs the same person detection, tracking and face matching as for any other camera, and draws the results back on the picture."
        steps={[
          { title: "Register a face first", body: "Under People › Register a face, add the person and upload one or more clear photos of their face (or take one with your camera)." },
          { title: "Start my camera", body: "Press “Start my camera” and allow camera access when the browser asks." },
          { title: "Look at the camera", body: "Face the camera in good light, about an arm's length away. A dashed box means the AI is still confirming; it turns solid in a second or two." },
          { title: "See who was recognised", body: "Names appear on the picture and in “In view now”. Each recognition is saved as a sighting you can review later." },
        ]}
        tips={[
          "Lime box = registered person, white = Unknown Face, grey = detecting, orange = possible weapon-class object (verify).",
          "If the browser does not ask for permission, check the camera icon in the address bar. Embedded previews often block cameras; open the site in its own tab.",
          "Stop the camera when you are done. Leaving this page also stops it.",
        ]}
        role="Operator or Admin"
        links={[
          { to: "/people?register=1", label: "Register a face" },
          { to: "/sightings", label: "Sightings" },
        ]}
      />

      {!allowed ? (
        <Notice tone="warn" title="Operator role needed">
          Using a camera for recognition is limited to operators and administrators. {user?.is_demo ? "Change “Viewing as” in the top bar to try it." : "Ask an administrator for access."}
        </Notice>
      ) : error ? (
        <ErrorState message={error} onRetry={() => void load()} />
      ) : !camera ? (
        <SkeletonRows rows={5} />
      ) : (
        <>
          {enrolled.data && withFace.length === 0 && (
            <Notice tone="warn" title="Nobody has a registered face yet" className="mb-4">
              Until a face is registered, everyone will show as “Unknown person”.{" "}
              {can("admin") ? (
                <Link to="/people?register=1" className="font-medium text-signal-300 underline">
                  Register a face now
                </Link>
              ) : (
                "Ask an administrator to register faces."
              )}
            </Notice>
          )}
          <div className="grid gap-4 xl:grid-cols-5">
            <Card className="overflow-hidden xl:col-span-3">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-ink-700 px-4 py-3">
                <div className="flex items-center gap-2">
                  <CameraIcon className="size-4 text-ink-300" aria-hidden />
                  <span className="text-[14px] font-semibold text-ink-50">{camera.name}</span>
                  <span className="font-mono text-[11.5px] text-ink-400">{camera.camera_code}</span>
                  <span data-testid="camera-state">
                    {running ? (
                      runtime.state === "running" ? (
                        <Badge tone="signal" dot>
                          Analysing
                        </Badge>
                      ) : (
                        <Badge tone="warn">{runtime.state === "loading_models" ? "Loading AI models…" : "Starting…"}</Badge>
                      )
                    ) : (
                      <Badge>Off</Badge>
                    )}
                  </span>
                </div>
                {enrolled.data && (
                  <span className="text-[12px] text-ink-400" data-testid="registered-count">
                    {withFace.length} registered {withFace.length === 1 ? "face" : "faces"} to look for
                  </span>
                )}
              </div>
              <div className="px-4 py-3">
                <BrowserRelay
                  cameraId={camera.id}
                  onChanged={() => void refresh()}
                  startLabel="Start my camera"
                  stopLabel="Stop my camera"
                  stopOnLeave
                  onActiveChange={setActive}
                  showPreviewOverlay
                  overlayMeta={view?.meta}
                  overlayStatus={view?.status}
                  idleMessage="Press “Start my camera” above and allow camera access. Live face and object boxes appear directly on the camera preview."
                />
              </div>
              <LiveViewer cameraId={camera.id} onUpdate={setView} headless />
              <p className="border-t border-ink-700 px-4 py-2.5 text-[12px] text-ink-400">
                Bounding boxes and identity tags update in real time directly over your camera video. Lime = registered face, white = Unknown Face, orange = possible weapon (verify).
              </p>
            </Card>
            <div className="space-y-4 xl:col-span-2">
              <InView view={view} active={active} />
              <RecentRecognitions cameraId={camera.id} />
              <Card className="p-4">
                <h3 className="flex items-center gap-2 text-[14px] font-semibold text-ink-50">
                  <ScanFace className="size-4 text-ink-300" aria-hidden /> Not recognised?
                </h3>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-[12.5px] text-ink-300">
                  <li>Face the camera directly, with light in front of you rather than behind.</li>
                  <li>Register two or three photos of the person, taken from slightly different angles.</li>
                  <li>Only people marked “Authorised” with consent recorded are matched.</li>
                </ul>
                <div className="mt-3 flex flex-wrap gap-2">
                  {can("admin") && (
                    <LinkButton size="sm" variant="outline" to="/people?register=1" icon={<UserPlus className="size-3.5" />}>
                      Register a face
                    </LinkButton>
                  )}
                  <LinkButton size="sm" variant="ghost" to="/sightings?tab=weapons" icon={<ShieldAlert className="size-3.5" />}>
                    Weapon alerts
                  </LinkButton>
                </div>
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
