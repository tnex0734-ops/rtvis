import { Check, CircleSlash, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { api, errorMessage } from "../lib/api";
import { className, EVENT_LABELS, fmt, shortTrack, WEAPON_ADVISORY } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { DetectionEvent, EventDetail, ReviewStatus, Sighting } from "../lib/types";
import { EventTypeBadge, EvidenceImage, IdentityBadge, ModeBadge, ReviewBadge, WeaponReviewBadge } from "./domain";
import { Button, Drawer, ErrorState, KeyValue, Mono, Notice, SkeletonRows, Textarea } from "./ui";

function ReviewPanel({ current, note: initialNote, onSubmit, weapon = false }: { current: ReviewStatus; note: string | null; onSubmit: (status: ReviewStatus, note: string) => Promise<void>; weapon?: boolean }) {
  const { can } = useAuth();
  const [note, setNote] = useState(initialNote ?? "");
  const [busy, setBusy] = useState<ReviewStatus | null>(null);
  if (!can("operator"))
    return <p className="text-[12.5px] text-ink-400">Only operators and administrators can record a human review.</p>;
  const submit = async (status: ReviewStatus) => {
    setBusy(status);
    try {
      await onSubmit(status, note.trim());
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="space-y-3">
      <Textarea placeholder="Reviewer note (optional) — what was checked and how" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} aria-label="Reviewer note" />
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="primary" icon={<Check className="size-3.5" />} loading={busy === "verified"} disabled={!!busy} onClick={() => submit("verified")}>
          {weapon ? "Confirm weapon present" : "Mark human verified"}
        </Button>
        <Button size="sm" variant="danger" icon={<CircleSlash className="size-3.5" />} loading={busy === "rejected"} disabled={!!busy} onClick={() => submit("rejected")}>
          {weapon ? "False alarm" : "Reject AI match"}
        </Button>
        {current !== "unreviewed" && (
          <Button size="sm" variant="ghost" icon={<RotateCcw className="size-3.5" />} loading={busy === "unreviewed"} disabled={!!busy} onClick={() => submit("unreviewed")}>
            Reset to needs review
          </Button>
        )}
      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-t border-ink-700/70 py-4 first:border-t-0 first:pt-0">
      <h3 className="mb-3 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">{title}</h3>
      {children}
    </section>
  );
}

function metadataText(metadata: Record<string, unknown> | null, key: string): string | null {
  const value = metadata?.[key];
  return typeof value === "string" || typeof value === "number" ? String(value) : null;
}

function metadataNumber(metadata: Record<string, unknown> | null, key: string): number | null {
  const value = metadata?.[key];
  return typeof value === "number" ? value : null;
}

function weaponModelSource(source: string | null): string {
  if (source === "demo-script") return "demo-script — scripted DEMO prop, not model output";
  if (source === "coco") return "coco — reduced coverage fallback";
  return source ?? "—";
}

function EventList({ events, onSelect }: { events: DetectionEvent[]; onSelect?: (id: string) => void }) {
  if (!events.length) return <p className="text-[13px] text-ink-400">No related events.</p>;
  return (
    <ol className="space-y-1.5">
      {events.map((e) => (
        <li key={e.id}>
          <button
            type="button"
            onClick={() => onSelect?.(e.id)}
            disabled={!onSelect}
            className="flex w-full items-center justify-between gap-3 rounded-md border border-ink-700 bg-ink-850 px-3 py-2 text-left transition-colors duration-150 enabled:hover:border-ink-500"
          >
            <span className="flex min-w-0 items-center gap-2">
              <EventTypeBadge type={e.event_type} />
              <span className="truncate text-[12.5px] text-ink-300">{e.detection_class ? className(e.detection_class) : ""}</span>
            </span>
            <span className="tabular font-mono text-[12px] text-ink-300">{fmt.time(e.event_time)}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}

export function EventDrawer({ eventId, onClose, onChanged }: { eventId: string | null; onClose: () => void; onChanged?: () => void }) {
  const [current, setCurrent] = useState<string | null>(eventId);
  const [prev, setPrev] = useState<string | null>(eventId);
  if (eventId !== prev) {
    setPrev(eventId);
    setCurrent(eventId);
  }
  const state = useAsync<EventDetail | null>((signal) => (current ? api.get<EventDetail>(`/api/events/${current}`, undefined, signal) : Promise.resolve(null)), [current]);
  const event = state.data;
  const isWeapon = event?.event_type === "weapon_detected";

  const review = async (status: ReviewStatus, note: string) => {
    if (!event) return;
    try {
      await api.post(`/api/events/${event.id}/review`, { status, note: note || null });
      toast.success(isWeapon ? (status === "verified" ? "Weapon-class alert confirmed by reviewer." : status === "rejected" ? "False alarm recorded." : "Review reset.") : status === "verified" ? "Recorded as human verified." : status === "rejected" ? "AI match rejected by reviewer." : "Review reset.");
      state.reload();
      onChanged?.();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  };

  return (
    <Drawer
      open={!!eventId}
      onClose={onClose}
      title={event ? EVENT_LABELS[event.event_type] ?? event.event_type : "Event"}
      subtitle={event ? `${fmt.dateTime(event.event_time)} · ${event.camera?.camera_code ?? "camera"}` : undefined}
    >
      {state.loading && !event ? (
        <SkeletonRows rows={6} />
      ) : state.error ? (
        <ErrorState message={state.error} onRetry={state.reload} />
      ) : event ? (
        <div>
          {event.source_mode === "demo" && (
            <Notice tone="warn" title="Demo record" className="mb-4">
              Generated by the demo script (not a model). Confidence values are synthetic and must not be read as AI output.
            </Notice>
          )}
          {isWeapon && (
            <Notice tone="fault" title="Weapon-class alert" className="mb-4">
              {WEAPON_ADVISORY}
            </Notice>
          )}
          <Section title="Visual evidence">
            <EvidenceImage path={`/api/events/${event.id}/evidence`} available={event.has_evidence} alt="Evidence frame for this event" className="aspect-video w-full" />
          </Section>
          <Section title="Details">
            {isWeapon ? (
              <KeyValue
                items={[
                  ["Type", <EventTypeBadge key="t" type={event.event_type} />],
                  ["Source", <ModeBadge key="m" mode={event.source_mode} />],
                  ["Camera", event.camera ? `${event.camera.camera_code} — ${event.camera.name}` : "—"],
                  ["Location label", event.camera?.location_label ?? "—"],
                  ["Class", className(metadataText(event.metadata, "label") ?? event.detection_class)],
                  ["Family", metadataText(event.metadata, "family") ?? "—"],
                  ["Confidence / threshold", `${fmt.score(event.detection_confidence)} / ${fmt.score(metadataNumber(event.metadata, "confidence_threshold"))}`],
                  ["Hits / minimum", `${fmt.int(metadataNumber(event.metadata, "hits"))} / ${fmt.int(metadataNumber(event.metadata, "min_hits"))}`],
                  ["Seconds to confirm", fmt.score(metadataNumber(event.metadata, "seconds_to_confirm"))],
                  ["Model", <Mono key="mo">{metadataText(event.metadata, "model") ?? "—"}</Mono>],
                  ["Model source", weaponModelSource(metadataText(event.metadata, "model_source"))],
                  ["Review", <WeaponReviewBadge key="r" status={event.human_review_status} />],
                ]}
              />
            ) : (
              <KeyValue
                items={[
                  ["Type", <EventTypeBadge key="t" type={event.event_type} />],
                  ["Source", <ModeBadge key="m" mode={event.source_mode} />],
                  ["Camera", event.camera ? `${event.camera.camera_code} — ${event.camera.name}` : "—"],
                  ["Location label", event.camera?.location_label ?? "—"],
                  ["Class", className(event.detection_class)],
                  ["Detection conf.", fmt.score(event.detection_confidence)],
                  [
                    "Identity",
                    event.person ? (
                      <span key="p" className="flex flex-wrap items-center gap-2">
                        <Link className="text-signal-300 hover:underline" to={`/people/${event.person.id}`}>
                          {event.person.full_name}
                        </Link>
                        <Mono>{event.person.roll_number}</Mono>
                        <IdentityBadge name={event.person.full_name} similarity={event.face_match_confidence} />
                      </span>
                    ) : (
                      <IdentityBadge key="u" />
                    ),
                  ],
                  ["Track", <Mono key="k">{event.track_id ?? "—"}</Mono>],
                  ["Model", <Mono key="mo">{String(event.metadata?.model ?? "—")}</Mono>],
                  ["Review", <ReviewBadge key="r" status={event.human_review_status} />],
                ]}
              />
            )}
            {event.review_note && <p className="mt-3 rounded-md bg-ink-850 px-3 py-2 text-[12.5px] text-ink-300">Reviewer note: {event.review_note}</p>}
          </Section>
          {!isWeapon && event.tracking_session && (
            <Section title="Tracking session">
              <KeyValue
                items={[
                  ["First seen", fmt.dateTime(event.tracking_session.first_seen_at)],
                  ["Last seen", fmt.dateTime(event.tracking_session.last_seen_at)],
                  ["Frames seen", fmt.int(event.tracking_session.frames_seen)],
                  ["Max det. conf.", fmt.score(event.tracking_session.max_confidence)],
                  ["Identity conf.", fmt.score(event.tracking_session.identity_confidence)],
                  ["Status", event.tracking_session.status],
                ]}
              />
            </Section>
          )}
          {!isWeapon && event.face_records.length > 0 && (
            <Section title={`Face comparisons (${event.face_records.length})`}>
              <div className="overflow-x-auto">
                <table className="w-full text-[12.5px]">
                  <thead>
                    <tr className="text-left text-ink-400">
                      <th className="py-1 pr-3 font-medium">Time</th>
                      <th className="py-1 pr-3 font-medium">Result</th>
                      <th className="py-1 pr-3 font-medium">Similarity</th>
                      <th className="py-1 pr-3 font-medium">Threshold</th>
                      <th className="py-1 font-medium">Low-light</th>
                    </tr>
                  </thead>
                  <tbody className="tabular font-mono text-ink-200">
                    {event.face_records.map((r) => (
                      <tr key={r.id} className="border-t border-ink-800">
                        <td className="py-1.5 pr-3">{fmt.time(r.created_at)}</td>
                        <td className="py-1.5 pr-3">{r.result === "matched" ? "AI match" : r.result === "unknown" ? "Unknown" : r.result}</td>
                        <td className="py-1.5 pr-3">{fmt.score(r.similarity, 3)}</td>
                        <td className="py-1.5 pr-3">{fmt.score(r.threshold)}</td>
                        <td className="py-1.5">{r.enhanced ? "enhanced" : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Section>
          )}
          <Section title="Same track">
            <EventList events={event.related_events} onSelect={setCurrent} />
          </Section>
          <Section title="Human review">
            <ReviewPanel key={event.id + event.human_review_status} current={event.human_review_status} note={event.review_note} onSubmit={review} weapon={isWeapon} />
          </Section>
        </div>
      ) : null}
    </Drawer>
  );
}

export function SightingDrawer({ sightingId, onClose, onChanged }: { sightingId: string | null; onClose: () => void; onChanged?: () => void }) {
  const [eventId, setEventId] = useState<string | null>(null);
  const state = useAsync(
    async (signal) => {
      if (!sightingId) return null;
      const [sighting, events] = await Promise.all([
        api.get<Sighting>(`/api/sightings/${sightingId}`, undefined, signal),
        api.get<DetectionEvent[]>(`/api/sightings/${sightingId}/events`, undefined, signal),
      ]);
      return { sighting, events };
    },
    [sightingId],
  );
  const s = state.data?.sighting;

  const review = async (status: ReviewStatus, note: string) => {
    if (!s) return;
    try {
      await api.post(`/api/sightings/${s.id}/review`, { status, note: note || null });
      toast.success(status === "verified" ? "Sighting recorded as human verified." : status === "rejected" ? "AI match rejected by reviewer." : "Review reset.");
      state.reload();
      onChanged?.();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  };

  return (
    <>
      <Drawer
        open={!!sightingId}
        onClose={onClose}
        title={s ? s.person?.full_name ?? "Unknown person" : "Sighting"}
        subtitle={s ? `${fmt.dateTime(s.first_seen_at)} · ${s.camera?.camera_code ?? ""}` : undefined}
      >
        {state.loading && !s ? (
          <SkeletonRows rows={6} />
        ) : state.error ? (
          <ErrorState message={state.error} onRetry={state.reload} />
        ) : s ? (
          <div>
            {s.source_mode === "demo" && (
              <Notice tone="warn" title="Demo record" className="mb-4">
                Generated by the demo script (not a model). Identities and confidences are synthetic.
              </Notice>
            )}
            <Section title="Visual evidence">
              <EvidenceImage path={`/api/sightings/${s.id}/evidence`} available={s.has_evidence} alt="Best evidence frame for this sighting" className="aspect-video w-full" />
            </Section>
            <Section title="Sighting">
              <KeyValue
                items={[
                  [
                    "Identity",
                    s.person ? (
                      <span key="p" className="flex flex-wrap items-center gap-2">
                        <Link className="text-signal-300 hover:underline" to={`/people/${s.person.id}`}>
                          {s.person.full_name}
                        </Link>
                        <Mono>{s.person.roll_number}</Mono>
                      </span>
                    ) : (
                      "Unknown"
                    ),
                  ],
                  ["AI result", <IdentityBadge key="i" name={s.person?.full_name} similarity={s.face_match_confidence} />],
                  ["Source", <ModeBadge key="m" mode={s.source_mode} />],
                  ["Camera", s.camera ? `${s.camera.camera_code} — ${s.camera.name}` : "—"],
                  ["Location label", s.camera?.location_label ?? "—"],
                  ["First seen", fmt.dateTime(s.first_seen_at)],
                  ["Last seen", fmt.dateTime(s.last_seen_at)],
                  ["Duration", fmt.duration(s.duration_seconds)],
                  ["Detection conf.", fmt.score(s.detection_confidence)],
                  ["Track ID", <Mono key="t">{s.track_key}</Mono>],
                  ["Review", <ReviewBadge key="r" status={s.human_review_status} />],
                ]}
              />
              <p className="mt-3 text-[12px] text-ink-400">Track IDs are scoped to one camera session ({shortTrack(s.track_key)}); they do not link people across cameras.</p>
              {s.review_note && <p className="mt-3 rounded-md bg-ink-850 px-3 py-2 text-[12.5px] text-ink-300">Reviewer note: {s.review_note}</p>}
            </Section>
            <Section title={`Events in this sighting (${state.data?.events.length ?? 0})`}>
              <EventList events={state.data?.events ?? []} onSelect={setEventId} />
            </Section>
            <Section title="Human review">
              <ReviewPanel key={s.id + s.human_review_status} current={s.human_review_status} note={s.review_note} onSubmit={review} />
            </Section>
          </div>
        ) : null}
      </Drawer>
      <EventDrawer eventId={eventId} onClose={() => setEventId(null)} onChanged={() => { state.reload(); onChanged?.(); }} />
    </>
  );
}
