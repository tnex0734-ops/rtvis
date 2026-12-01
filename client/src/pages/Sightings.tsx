import { Download, Filter, RotateCcw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { EventTypeBadge, EvidenceImage, IdentityBadge, ModeBadge, ReviewBadge, WeaponReviewBadge } from "../components/domain";
import { EventDrawer } from "../components/RecordDrawers";
import { PageHelp } from "../components/PageHelp";
import { Button, Card, EmptyState, ErrorState, Field, Input, Mono, Notice, PageHeader, Pagination, Select, SkeletonRows, Table, Tabs, Td, Th } from "../components/ui";
import { api, downloadFile, errorMessage } from "../lib/api";
import { className, EVENT_LABELS, EVENT_TYPES, fmt, localInputToIso, PRIORITY_CLASSES } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { Camera, DetectionEvent, Page } from "../lib/types";

const PAGE_SIZE = 25;
type View = "events" | "objects" | "weapons";

interface Filters {
  q: string;
  camera: string;
  eventType: string;
  identity: string;
  source: string;
  review: string;
  detectionClass: string;
  start: string;
  end: string;
}
const EMPTY: Filters = { q: "", camera: "", eventType: "", identity: "", source: "", review: "", detectionClass: "", start: "", end: "" };

export default function Sightings() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const [view, setView] = useState<View>(() => (params.get("tab") === "weapons" ? "weapons" : "events"));
  const initialFilters = () => ({ ...EMPTY, camera: params.get("camera_id") ?? "" });
  const [filters, setFilters] = useState<Filters>(initialFilters);
  const [applied, setApplied] = useState<Filters>(initialFilters);
  const [page, setPage] = useState(1);
  const [eventId, setEventId] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const set = (key: keyof Filters, value: string) => setFilters((f) => ({ ...f, [key]: value }));

  useEffect(() => {
    if (params.get("tab") === "weapons" && view !== "weapons") {
      setView("weapons");
      setPage(1);
    }
  }, [params, view]);

  const cameras = useAsync((signal) => api.get<Camera[]>("/api/cameras", undefined, signal), []);
  const classes = useAsync(
    (signal) => api.get<{ class: string; count: number }[]>("/api/events/classes", { event_type: view === "weapons" ? "weapon_detected" : "object_detected" }, signal),
    [view],
  );

  const query = useMemo(() => {
    const looksLikeRoll = /^[A-Za-z0-9/_.-]+\d[A-Za-z0-9/_.-]*$/.test(applied.q.trim());
    return {
      roll_number: applied.q && looksLikeRoll ? applied.q.trim() : undefined,
      name: applied.q && !looksLikeRoll ? applied.q.trim() : undefined,
      camera_id: applied.camera || undefined,
      event_type: view === "objects" ? "object_detected" : view === "weapons" ? "weapon_detected" : applied.eventType || undefined,
      identity: view === "objects" || view === "weapons" ? undefined : applied.identity || undefined,
      source_mode: applied.source || undefined,
      review_status: applied.review || undefined,
      detection_class: applied.detectionClass || undefined,
      start: localInputToIso(applied.start),
      end: localInputToIso(applied.end),
      order: "desc",
    };
  }, [applied, view]);

  const events = useAsync((signal) => api.get<Page<DetectionEvent>>("/api/events", { ...query, page, page_size: PAGE_SIZE }, signal), [query, page]);

  const objectClasses = useMemo(() => {
    const list = classes.data ?? [];
    return [...list].sort((a, b) => {
      const pa = PRIORITY_CLASSES.indexOf(a.class);
      const pb = PRIORITY_CLASSES.indexOf(b.class);
      if (pa !== -1 || pb !== -1) return (pa === -1 ? 99 : pa) - (pb === -1 ? 99 : pb);
      return b.count - a.count;
    });
  }, [classes.data]);

  const apply = () => {
    setApplied(filters);
    setPage(1);
  };
  const reset = () => {
    setFilters(EMPTY);
    setApplied(EMPTY);
    setPage(1);
  };
  const changeView = (next: View) => {
    setView(next);
    setPage(1);
    const nextParams = new URLSearchParams(params);
    if (next === "weapons") nextParams.set("tab", "weapons");
    else nextParams.delete("tab");
    setParams(nextParams, { replace: true });
  };

  const exportCsv = async () => {
    setExporting(true);
    try {
      await downloadFile(
        "/api/events-export.csv",
        { camera_id: query.camera_id, event_type: query.event_type, detection_class: query.detection_class, source_mode: query.source_mode, start: query.start, end: query.end },
        "rtvis-events.csv",
      );
      toast.success("Events exported. The export was recorded in the audit log.");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setExporting(false);
    }
  };

  const filtersActive = JSON.stringify(applied) !== JSON.stringify(EMPTY);
  return (
    <div>
      <PageHelp
        id="sightings"
        summary="Sightings are saved records from camera processing. Use filters to find a camera, time, class, or review state; the Weapon alerts tab keeps possible weapon-class objects separate from person records."
        steps={[
          { title: "Choose a view", body: "All events and Objects show regular pipeline records; Weapon alerts shows weapon-class alerts." },
          { title: "Filter and open", body: "Choose review status or class, then select a row to see evidence and details." },
          { title: "Review carefully", body: "Operators can record Confirmed weapon present or False alarm. Viewers can read but not review." },
        ]}
        tips={["AI output is advisory, and every weapon-class alert must be verified by a human. DEMO rows are synthetic and visibly labelled."]}
      />
      <PageHeader
        eyebrow="Records"
        title="Sightings & alerts"
        description="Every detection event the pipeline recorded: people entering and leaving view, AI face matches, unknown faces and detected objects."
        actions={
          can("operator") && (
            <Button variant="outline" icon={<Download className="size-4" />} loading={exporting} onClick={exportCsv}>
              Export CSV
            </Button>
          )
        }
      />
      <Card>
        <div className="px-3 pt-1">
          <Tabs<View>
            value={view}
            onChange={changeView}
            tabs={[
              { value: "events", label: "All events" },
              { value: "objects", label: "Objects", count: objectClasses.reduce((a, c) => a + c.count, 0) || undefined },
              { value: "weapons", label: "Weapon alerts" },
            ]}
          />
        </div>

        <form
          className="grid gap-3 border-b border-ink-700 p-4 sm:grid-cols-2 lg:grid-cols-4"
          onSubmit={(e) => {
            e.preventDefault();
            apply();
          }}
        >
          {view === "events" && (
            <Field label="Name or roll number" htmlFor="sh-q">
              <Input id="sh-q" value={filters.q} onChange={(e) => set("q", e.target.value)} placeholder="e.g. DEMO0001 or Asha" />
            </Field>
          )}
          <Field label="Camera" htmlFor="sh-cam">
            <Select id="sh-cam" value={filters.camera} onChange={(e) => set("camera", e.target.value)}>
              <option value="">All cameras</option>
              {(cameras.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.camera_code} — {c.name}
                </option>
              ))}
            </Select>
          </Field>
          {view === "events" ? (
            <>
              <Field label="Event type" htmlFor="sh-type">
                <Select id="sh-type" value={filters.eventType} onChange={(e) => set("eventType", e.target.value)}>
                  <option value="">All types</option>
                  {EVENT_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {EVENT_LABELS[t]}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Identity" htmlFor="sh-id">
                <Select id="sh-id" value={filters.identity} onChange={(e) => set("identity", e.target.value)}>
                  <option value="">Known and unknown</option>
                  <option value="known">AI-matched only</option>
                  <option value="unknown">Unknown only</option>
                </Select>
              </Field>
            </>
          ) : (
            <Field label={view === "weapons" ? "Weapon class" : "Object class"} htmlFor="sh-class">
              <Select id="sh-class" value={filters.detectionClass} onChange={(e) => set("detectionClass", e.target.value)}>
                <option value="">All classes</option>
                {objectClasses.map((c) => (
                  <option key={c.class} value={c.class}>
                    {className(c.class)} ({c.count})
                  </option>
                ))}
              </Select>
            </Field>
          )}
          <Field label="From" htmlFor="sh-from">
            <Input id="sh-from" type="datetime-local" value={filters.start} onChange={(e) => set("start", e.target.value)} />
          </Field>
          <Field label="To" htmlFor="sh-to">
            <Input id="sh-to" type="datetime-local" value={filters.end} onChange={(e) => set("end", e.target.value)} />
          </Field>
          <Field label="Data source" htmlFor="sh-src">
            <Select id="sh-src" value={filters.source} onChange={(e) => set("source", e.target.value)}>
              <option value="">Live and demo</option>
              <option value="live">Live pipeline only</option>
              <option value="demo">Demo data only</option>
            </Select>
          </Field>
          <Field label="Review" htmlFor="sh-rev">
            <Select id="sh-rev" value={filters.review} onChange={(e) => set("review", e.target.value)}>
              <option value="">Any review status</option>
              <option value="unreviewed">Needs review</option>
              <option value="verified">Human verified</option>
              <option value="rejected">Rejected</option>
            </Select>
          </Field>
          <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-4 lg:justify-end">
            {filtersActive && (
              <Button variant="ghost" icon={<RotateCcw className="size-3.5" />} onClick={reset}>
                Reset
              </Button>
            )}
            <Button type="submit" variant="primary" icon={<Filter className="size-3.5" />}>
              Apply filters
            </Button>
          </div>
        </form>

        {view === "objects" && (
          <div className="border-b border-ink-700 px-4 py-3">
            <Notice tone="info">
              Objects are reported as detections in a frame only. No ownership, intent or association with a person is inferred. Small items such as phones are often missed by the lightweight yolov8n model.
            </Notice>
          </div>
        )}
        {view === "weapons" && (
          <div className="border-b border-ink-700 px-4 py-3">
            <Notice tone="fault">
              Possible weapon-class objects are AI advisories about an object in a frame, never a person. Verify every alert by a human before any action.
            </Notice>
          </div>
        )}

        {events.error && !events.data ? (
          <ErrorState message={events.error} onRetry={events.reload} />
        ) : !events.data ? (
          <SkeletonRows rows={8} />
        ) : events.data.items.length === 0 ? (
          <EmptyState title="No events match" description={filtersActive ? "Loosen the filters or widen the date range." : "Events appear after a camera runs or demo data is loaded from System settings."} />
        ) : (
          <>
            <Table>
              <thead>
                {view === "weapons" ? (
                  <tr>
                    <Th>Evidence</Th>
                    <Th>Class</Th>
                    <Th className="text-right">Confidence</Th>
                    <Th>Camera</Th>
                    <Th>Time</Th>
                    <Th>Source</Th>
                    <Th>Review</Th>
                  </tr>
                ) : (
                  <tr>
                    <Th>Time</Th>
                    <Th>Event</Th>
                    <Th>{view === "objects" ? "Object" : "Identity"}</Th>
                    <Th>Camera</Th>
                    <Th className="text-right">Det. conf.</Th>
                    <Th className="text-right">Match sim.</Th>
                    <Th>Source</Th>
                    <Th>Review</Th>
                  </tr>
                )}
              </thead>
              <tbody>
                {view === "weapons"
                  ? events.data.items.map((e) => (
                      <tr key={e.id} className="cursor-pointer transition-colors duration-150 hover:bg-ink-850" onClick={() => setEventId(e.id)} tabIndex={0} onKeyDown={(k) => k.key === "Enter" && setEventId(e.id)}>
                        <Td>
                          <EvidenceImage path={`/api/events/${e.id}/evidence`} available={e.has_evidence} alt={`Evidence for ${className(e.detection_class)} alert`} className="h-12 w-[76px]" />
                        </Td>
                        <Td>
                          <span className="font-medium text-ink-50">{className(typeof e.metadata?.label === "string" ? e.metadata.label : e.detection_class)}</span>
                        </Td>
                        <Td className="tabular text-right font-mono text-fault-300">{fmt.pct(e.detection_confidence)}</Td>
                        <Td><Mono className="text-ink-100">{e.camera?.camera_code ?? "—"}</Mono></Td>
                        <Td className="tabular font-mono text-[12.5px] whitespace-nowrap">{fmt.dateTime(e.event_time)}</Td>
                        <Td><ModeBadge mode={e.source_mode} /></Td>
                        <Td><WeaponReviewBadge status={e.human_review_status} /></Td>
                      </tr>
                    ))
                  : events.data.items.map((e) => (
                      <tr key={e.id} className="cursor-pointer transition-colors duration-150 hover:bg-ink-850" onClick={() => setEventId(e.id)} tabIndex={0} onKeyDown={(k) => k.key === "Enter" && setEventId(e.id)}>
                        <Td className="tabular font-mono text-[12.5px] whitespace-nowrap">{fmt.dateTime(e.event_time)}</Td>
                        <Td>
                          <EventTypeBadge type={e.event_type} />
                        </Td>
                        <Td>
                          {e.event_type === "object_detected" ? (
                            <span className="text-ink-100">{className(e.detection_class)}</span>
                          ) : e.person ? (
                            <span className="flex items-center gap-2">
                              <span className="text-ink-50">{e.person.full_name}</span>
                              <Mono className="text-ink-400">{e.person.roll_number}</Mono>
                            </span>
                          ) : e.event_type === "face_unknown" ? (
                            <IdentityBadge />
                          ) : (
                            <span className="text-ink-400">{className(e.detection_class)}</span>
                          )}
                        </Td>
                        <Td>
                          <Mono className="text-ink-100">{e.camera?.camera_code ?? "—"}</Mono>
                        </Td>
                        <Td className="tabular text-right font-mono">{fmt.score(e.detection_confidence)}</Td>
                        <Td className="tabular text-right font-mono">{fmt.score(e.face_match_confidence)}</Td>
                        <Td>
                          <ModeBadge mode={e.source_mode} />
                        </Td>
                        <Td>
                          <ReviewBadge status={e.human_review_status} />
                        </Td>
                      </tr>
                    ))}
              </tbody>
            </Table>
            <Pagination page={page} pageSize={PAGE_SIZE} total={events.data.total} onPage={setPage} />
          </>
        )}
      </Card>
      <EventDrawer eventId={eventId} onClose={() => setEventId(null)} onChanged={events.reload} />
    </div>
  );
}
