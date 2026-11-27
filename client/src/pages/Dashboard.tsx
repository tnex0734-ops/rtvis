import clsx from "clsx";
import { Activity, Camera, Gauge, ScanFace, Users } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, BarList, CHART, ChartTooltip } from "../components/charts";
import { CameraStateBadge, EventTypeBadge, IdentityBadge, ModeBadge, ReviewBadge } from "../components/domain";
import { useSystem } from "../components/Layout";
import { PageHelp } from "../components/PageHelp";
import { EventDrawer, SightingDrawer } from "../components/RecordDrawers";
import { Badge, Card, CardHeader, EmptyState, ErrorState, Mono, PageHeader, Select, Skeleton, Stat } from "../components/ui";
import { api } from "../lib/api";
import { className, fmt, PRIORITY_CLASSES, WEAPON_REVIEW_LABELS } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { Dashboard as DashboardData, EventCounts } from "../lib/types";
import { useBusMessages, useEventStream } from "../realtime/EventStream";

const WINDOWS = [
  { value: 24, label: "Last 24 hours" },
  { value: 72, label: "Last 3 days" },
  { value: 168, label: "Last 7 days" },
];

function sumCounts(c: EventCounts): number {
  return Object.values(c).reduce((a, b) => a + (b ?? 0), 0);
}

function Telemetry() {
  const { status } = useSystem();
  const running = status?.running_cameras ?? [];
  return (
    <Card>
      <CardHeader title="Pipeline telemetry" subtitle="Throughput of running camera workers" actions={<Link to="/live" className="text-[12.5px] text-signal-300 hover:underline">Open live view</Link>} />
      <div className="p-5">
        {!status ? (
          <Skeleton className="h-24" />
        ) : running.length === 0 ? (
          <EmptyState title="No streams running" description="Start a camera from Live monitoring to see FPS and latency here." icon={<Gauge className="size-5" />} />
        ) : (
          <ul className="divide-y divide-ink-800">
            {running.map((cam) => (
              <li key={cam.camera_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2.5">
                <Mono className="w-28 text-ink-100">{cam.camera_code}</Mono>
                <ModeBadge mode={cam.mode} />
                <CameraStateBadge state={cam.state} />
                <span className="tabular ml-auto font-mono text-[12.5px] text-ink-200">
                  {cam.fps !== null ? `${cam.fps.toFixed(1)} fps` : "— fps"} · {cam.latency_ms !== null ? `${Math.round(cam.latency_ms)} ms` : "— ms"}
                </span>
              </li>
            ))}
          </ul>
        )}
        {status && (
          <div className="mt-4 grid grid-cols-2 gap-3 border-t border-ink-800 pt-4 text-[12.5px]">
            <div>
              <p className="text-ink-400">Detector</p>
              <p className="mt-0.5 font-mono text-ink-100">
                {status.vision.detector.model} · <span className={status.vision.detector.state === "ready" ? "text-signal-300" : "text-ink-300"}>{status.vision.detector.state}</span>
              </p>
            </div>
            <div>
              <p className="text-ink-400">Face model</p>
              <p className="mt-0.5 font-mono text-ink-100">
                buffalo_l · <span className={status.vision.face.state === "ready" ? "text-signal-300" : "text-ink-300"}>{status.vision.face.state}</span>
              </p>
            </div>
          </div>
        )}
      </div>
    </Card>
  );
}

function LiveRail({ onSelect }: { onSelect: (id: string) => void }) {
  const { recent, connected } = useEventStream();
  const interesting = recent.filter((e) => e.event_type !== "track_exited").slice(0, 14);
  return (
    <Card className="flex flex-col">
      <CardHeader
        title="Live event feed"
        subtitle="Pushed over WebSocket as the pipeline records them"
        actions={
          <Badge tone={connected ? "signal" : "warn"} dot>
            {connected ? "Connected" : "Reconnecting"}
          </Badge>
        }
      />
      {interesting.length === 0 ? (
        <EmptyState title="Waiting for events" description="New detections, AI matches and unknown faces appear here in real time." icon={<Activity className="size-5" />} />
      ) : (
        <ol className="max-h-[420px] divide-y divide-ink-800 overflow-y-auto">
          {interesting.map((e) => (
            <li key={e.id}>
              <button type="button" onClick={() => onSelect(e.id)} className="flex w-full items-start gap-3 px-5 py-2.5 text-left transition-colors duration-150 hover:bg-ink-850">
                <span className="tabular mt-0.5 w-16 shrink-0 font-mono text-[11.5px] text-ink-400">{fmt.time(e.event_time)}</span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-1.5">
                    <EventTypeBadge type={e.event_type} />
                    <ModeBadge mode={e.source_mode} />
                  </span>
                  <span className="mt-1 block truncate text-[12.5px] text-ink-300">
                    {e.person ? `${e.person.full_name} · ${e.person.roll_number}` : e.event_type === "object_detected" ? className(e.detection_class) : "Unidentified person"} — {e.camera?.camera_code}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

export default function Dashboard() {
  const [hours, setHours] = useState(24);
  const [sightingId, setSightingId] = useState<string | null>(null);
  const [eventId, setEventId] = useState<string | null>(null);
  const { status } = useSystem();
  const state = useAsync((signal) => api.get<DashboardData>("/api/dashboard", { hours }, signal), [hours], 30000);
  const refreshTimer = useRef<number | undefined>(undefined);
  useBusMessages((m) => {
    if (m.type === "event" && m.data.event_type !== "track_exited") {
      window.clearTimeout(refreshTimer.current);
      refreshTimer.current = window.setTimeout(state.reload, 2500);
    }
  });

  const d = state.data;
  const liveTotal = d ? sumCounts(d.window.counts.live) : 0;
  const demoTotal = d ? sumCounts(d.window.counts.demo) : 0;
  const weaponWindow = d?.weapon_alerts?.window ?? d?.window.counts.all.weapon_detected ?? 0;
  const weaponUnreviewed = d?.weapon_alerts?.unreviewed_all_time ?? 0;
  const objects = d
    ? Object.entries(d.window.object_classes)
        .sort((a, b) => {
          const pa = PRIORITY_CLASSES.indexOf(a[0]);
          const pb = PRIORITY_CLASSES.indexOf(b[0]);
          if (pa !== -1 || pb !== -1) return (pa === -1 ? 99 : pa) - (pb === -1 ? 99 : pb);
          return b[1] - a[1];
        })
        .map(([k, v]) => ({ key: k, label: className(k), value: v }))
    : [];

  return (
    <div>
      <PageHeader
        eyebrow="Overview"
        title="Operations dashboard"
        description="Registered people, camera activity and recent sightings. AI matches are advisory until a person verifies them."
        actions={
          <Select aria-label="Time window" value={hours} onChange={(e) => setHours(Number(e.target.value))} className="w-44">
            {WINDOWS.map((w) => (
              <option key={w.value} value={w.value}>
                {w.label}
              </option>
            ))}
          </Select>
        }
      />
      <PageHelp
        id="dashboard"
        summary="Use this page to see camera activity, person sightings, object detections and weapon-class alerts for the selected time window. AI output is advisory: a human must verify records before any action."
        steps={[
          { title: "Choose a window", body: "Change the time range to compare recent activity." },
          { title: "Check the counters", body: "The cards show totals for cameras, detections, sightings and weapon-class alerts." },
          { title: "Open a record", body: "Select a sighting or use the weapon-alert link to review object records." },
        ]}
        tips={["DEMO rows are synthetic and stay labelled DEMO; they are not model output.", "Weapon-class alerts describe objects in frames and are never linked to a person."]}
        links={[{ to: "/sightings?tab=weapons", label: "Review weapon-class alerts" }]}
      />

      {state.error && !d ? (
        <Card>
          <ErrorState message={state.error} onRetry={state.reload} />
        </Card>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
            {d ? (
              <>
                <Stat label="Registered people" value={fmt.int(d.people.total)} hint={`${d.people.authorized} authorized for recognition`} icon={<Users className="size-4" />} />
                <Stat
                  label="Active cameras"
                  value={`${status?.running_cameras.length ?? 0}`}
                  tone={(status?.running_cameras.length ?? 0) > 0 ? "signal" : "default"}
                  hint={`${d.cameras.enabled} enabled of ${d.cameras.total} configured`}
                  icon={<Camera className="size-4" />}
                />
                <Stat label="Total detection events" value={fmt.int(d.events_total)} hint={`${fmt.int(liveTotal + demoTotal)} in the selected window`} icon={<Activity className="size-4" />} />
                <Stat label="Sightings in window" value={fmt.int(d.window.sightings)} hint={`${d.window.distinct_people} distinct enrolled people`} icon={<ScanFace className="size-4" />} />
                <Link to="/sightings?tab=weapons" className="block rounded-lg transition-colors hover:border-warn-500/50">
                  <Stat
                    label="Weapon-class alerts"
                    value={fmt.int(weaponWindow)}
                    tone={weaponUnreviewed > 0 ? "fault" : "default"}
                    hint={`${fmt.int(weaponUnreviewed)} not reviewed all-time`}
                    icon={<Activity className="size-4" />}
                  />
                </Link>
              </>
            ) : (
              Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-[112px]" />)
            )}
          </div>

          {d && (liveTotal > 0 || demoTotal > 0) && (
            <div className="flex flex-wrap items-center gap-3 rounded-lg border border-ink-700 bg-ink-900 px-5 py-3 text-[13px]">
              <span className="text-ink-300">Data provenance in window:</span>
              <span className="flex items-center gap-2">
                <ModeBadge mode="live" /> <span className="tabular font-mono text-ink-100">{fmt.int(liveTotal)}</span> events from the AI pipeline
              </span>
              <span className="flex items-center gap-2">
                <ModeBadge mode="demo" /> <span className="tabular font-mono text-ink-100">{fmt.int(demoTotal)}</span> synthetic demo events
              </span>
              {demoTotal > 0 && <span className="text-[12px] text-warn-300">Demo records are generated by a script and are never model output.</span>}
            </div>
          )}

          <div className="grid gap-6 xl:grid-cols-[1.6fr_1fr]">
            <Card>
              <CardHeader title="Activity by hour" subtitle="People tracks entering view, AI matches, unknown faces and object detections" />
              <div className="h-[290px] px-2 pt-4 pb-2">
                {d ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={d.series} margin={{ left: 0, right: 16, top: 6, bottom: 0 }}>
                      <defs>
                        <linearGradient id="gPersons" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={CHART.muted} stopOpacity={0.25} />
                          <stop offset="100%" stopColor={CHART.muted} stopOpacity={0} />
                        </linearGradient>
                        <linearGradient id="gRecognized" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={CHART.signal} stopOpacity={0.35} />
                          <stop offset="100%" stopColor={CHART.signal} stopOpacity={0} />
                        </linearGradient>
                        <linearGradient id="gWeapons" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={CHART.warn} stopOpacity={0.3} />
                          <stop offset="100%" stopColor={CHART.warn} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid stroke={CHART.grid} vertical={false} />
                      <XAxis dataKey="hour" {...axisProps} tickFormatter={(v: string) => new Date(v).toLocaleTimeString([], { hour: "2-digit" })} minTickGap={28} />
                      <YAxis {...axisProps} allowDecimals={false} width={34} />
                      <Tooltip content={<ChartTooltip labelFormatter={(l) => fmt.dateTime(String(l))} />} />
                      <Area type="monotone" dataKey="persons" name="Person tracks" stroke={CHART.muted} fill="url(#gPersons)" strokeWidth={1.5} />
                      <Area type="monotone" dataKey="recognized" name="AI matches" stroke={CHART.signal} fill="url(#gRecognized)" strokeWidth={2} />
                      <Area type="monotone" dataKey="unknown" name="Unknown faces" stroke={CHART.warn} fill="transparent" strokeWidth={1.5} />
                      <Area type="monotone" dataKey="objects" name="Objects" stroke={CHART.info} fill="transparent" strokeWidth={1.5} strokeDasharray="4 3" />
                      <Area type="monotone" dataKey="weapons" name="Weapon-class alerts" stroke={CHART.fault} fill="url(#gWeapons)" strokeWidth={1.8} />
                    </AreaChart>
                  </ResponsiveContainer>
                ) : (
                  <Skeleton className="h-full" />
                )}
              </div>
            </Card>
            <Telemetry />
          </div>

          <div className="grid gap-6 lg:grid-cols-2 xl:grid-cols-3">
            <Card>
              <CardHeader title="Sightings per camera" subtitle="Within the selected window" />
              <div className="h-[240px] px-2 pt-4 pb-2">
                {d && d.per_camera.length ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={d.per_camera} layout="vertical" margin={{ left: 8, right: 16 }}>
                      <CartesianGrid stroke={CHART.grid} horizontal={false} />
                      <XAxis type="number" {...axisProps} allowDecimals={false} />
                      <YAxis type="category" dataKey="camera_code" {...axisProps} width={96} tick={{ fill: CHART.muted, fontSize: 11, fontFamily: "IBM Plex Mono" }} />
                      <Tooltip cursor={{ fill: "rgba(255,255,255,0.03)" }} content={<ChartTooltip />} />
                      <Bar dataKey="count" name="Sightings" fill={CHART.signal} radius={[0, 4, 4, 0]} barSize={14} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : d ? (
                  <EmptyState title="No sightings yet" description="Sightings appear once a camera records people." />
                ) : (
                  <Skeleton className="h-full" />
                )}
              </div>
            </Card>
            <Card>
              <CardHeader title="Objects detected" subtitle="Priority classes first · no ownership is inferred" />
              <div className="p-5">{d ? <BarList rows={objects} color={CHART.info} empty="No object detections in this window." /> : <Skeleton className="h-40" />}</div>
            </Card>
            <LiveRail onSelect={setEventId} />
          </div>

          <Card>
            <CardHeader title="Recent weapon-class alerts" subtitle="Objects reported by the AI model; open the review queue to verify them" actions={<Link to="/sightings?tab=weapons" className="text-[12.5px] text-signal-300 hover:underline">Review all</Link>} />
            {d ? (
              d.weapon_alerts?.recent.length ? (
                <ul className="divide-y divide-ink-800">
                  {d.weapon_alerts.recent.slice(0, 5).map((event) => (
                    <li key={event.id}>
                      <Link to="/sightings?tab=weapons" className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 transition-colors duration-150 hover:bg-ink-850">
                        <span className="tabular w-36 font-mono text-[12px] text-ink-300">{fmt.dateTime(event.event_time)}</span>
                        <span className="min-w-0 flex-1 truncate text-[13.5px] font-medium text-ink-50">{className(event.detection_class)}</span>
                        <span className="text-[12.5px] text-ink-400">{event.camera?.camera_code ?? "Unknown camera"}</span>
                        <Badge tone={event.human_review_status === "verified" ? "signal" : event.human_review_status === "rejected" ? "fault" : "muted"}>
                          {WEAPON_REVIEW_LABELS[event.human_review_status] ?? event.human_review_status}
                        </Badge>
                        <ModeBadge mode={event.source_mode} />
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState title="No weapon-class alerts" description="Alerts will appear here when enabled camera workers report selected objects." />
              )
            ) : (
              <div className="space-y-2 p-5">
                {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-10" />)}
              </div>
            )}
          </Card>

          <div className="grid gap-6 xl:grid-cols-[1.6fr_1fr]">
            <Card>
              <CardHeader title="Recent sightings" subtitle="Most recent first" actions={<Link to="/sightings" className="text-[12.5px] text-signal-300 hover:underline">All sighting history</Link>} />
              {d ? (
                d.recent_sightings.length ? (
                  <ul className="divide-y divide-ink-800">
                    {d.recent_sightings.map((s) => (
                      <li key={s.id}>
                        <button type="button" onClick={() => setSightingId(s.id)} className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 text-left transition-colors duration-150 hover:bg-ink-850">
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-[13.5px] font-medium text-ink-50">{s.person?.full_name ?? "Unknown person"}</span>
                            <span className="block font-mono text-[11.5px] text-ink-400">
                              {s.person?.roll_number ?? "no identity"} · {s.camera?.camera_code}
                            </span>
                          </span>
                          <IdentityBadge name={s.person?.full_name} similarity={s.face_match_confidence} />
                          <ModeBadge mode={s.source_mode} />
                          <span className="hidden sm:inline-flex">
                            <ReviewBadge status={s.human_review_status} />
                          </span>
                          <span className="tabular w-36 text-right font-mono text-[12px] text-ink-300">{fmt.dateTime(s.first_seen_at)}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState title="No sightings recorded" description="Start a camera or load demo data from System settings." />
                )
              ) : (
                <div className="space-y-2 p-5">
                  {Array.from({ length: 5 }).map((_, i) => (
                    <Skeleton key={i} className="h-12" />
                  ))}
                </div>
              )}
            </Card>
            <Card>
              <CardHeader title="Recent system activity" subtitle="From the audit log" actions={<Link to="/settings?tab=audit" className="text-[12.5px] text-signal-300 hover:underline">Audit log</Link>} />
              {d ? (
                d.recent_audit.length ? (
                  <ol className="divide-y divide-ink-800">
                    {d.recent_audit.map((a) => (
                      <li key={a.id} className="flex items-center gap-3 px-5 py-2.5">
                        <span className={clsx("size-1.5 shrink-0 rounded-full", a.action.includes("failed") ? "bg-fault-400" : "bg-ink-500")} />
                        <span className="min-w-0 flex-1">
                          <Mono className="block truncate text-ink-100">{a.action}</Mono>
                          <span className="block text-[11.5px] text-ink-400">{a.actor_username ?? "system"}</span>
                        </span>
                        <span className="tabular font-mono text-[11.5px] text-ink-400">{fmt.relative(a.created_at)}</span>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <EmptyState title="No activity yet" />
                )
              ) : (
                <div className="space-y-2 p-5">
                  {Array.from({ length: 5 }).map((_, i) => (
                    <Skeleton key={i} className="h-9" />
                  ))}
                </div>
              )}
            </Card>
          </div>
        </div>
      )}
      <SightingDrawer sightingId={sightingId} onClose={() => setSightingId(null)} onChanged={state.reload} />
      <EventDrawer eventId={eventId} onClose={() => setEventId(null)} onChanged={state.reload} />
    </div>
  );
}
