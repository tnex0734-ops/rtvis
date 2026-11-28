import { ArrowRight, Camera as CameraIcon, ImagePlus, Pencil, ShieldOff, Trash2, Upload } from "lucide-react";
import { useCallback, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAuth } from "../auth/AuthProvider";
import { axisProps, CHART, ChartTooltip } from "../components/charts";
import { AuthorizationBadge, EnrollmentBadge, IdentityBadge, ModeBadge, ReviewBadge } from "../components/domain";
import { formToPayload, PersonForm, personToForm } from "../components/PersonForm";
import { SightingDrawer } from "../components/RecordDrawers";
import { Badge, Button, Card, CardHeader, ConfirmDialog, EmptyState, ErrorState, KeyValue, Modal, Mono, Notice, PageHeader, Skeleton, Table, Td, Th } from "../components/ui";
import { WebcamCapture } from "../components/WebcamCapture";
import { api, errorMessage } from "../lib/api";
import { fmt, localInputToIso } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { Enrollment, EnrollmentResponse, Person, Timeline } from "../lib/types";

function EnrollmentPanel({ person, onChanged }: { person: Person; onChanged: () => void }) {
  const { can } = useAuth();
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<EnrollmentResponse | null>(null);
  const [confirm, setConfirm] = useState<"revoke" | "delete" | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [webcam, setWebcam] = useState(false);
  const enrollments = useAsync((signal) => api.get<Enrollment[]>(`/api/people/${person.id}/enrollments`, undefined, signal), [person.id, person.enrollment_count]);
  const admin = can("admin");
  const canEnroll = person.authorization_status === "authorized" && person.is_active;

  const pick = (list: FileList | null) => {
    if (!list) return;
    const next = Array.from(list).filter((f) => /^image\/(jpeg|png|webp|bmp)$/.test(f.type));
    if (next.length !== list.length) toast.warning("Only JPEG, PNG, WebP or BMP images are accepted.");
    setFiles(next.slice(0, 10));
    setResult(null);
  };

  const enroll = async () => {
    if (!files.length) return;
    setBusy(true);
    setWebcam(false);
    try {
      const form = new FormData();
      files.forEach((f) => form.append("files", f));
      const response = await api.upload<EnrollmentResponse>(`/api/people/${person.id}/enroll`, form);
      setResult(response);
      setFiles([]);
      if (input.current) input.current.value = "";
      if (response.accepted) toast.success(`${response.accepted} image(s) enrolled${response.rejected ? `, ${response.rejected} rejected` : ""}.`);
      else toast.error("No images were accepted. See the reasons below.");
      onChanged();
      enrollments.reload();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const runConfirmed = async () => {
    setConfirmBusy(true);
    try {
      if (confirm === "revoke") {
        const r = await api.post<{ revoked: number }>(`/api/people/${person.id}/enrollments/revoke`);
        toast.success(`${r.revoked} template(s) revoked. This person will no longer be matched.`);
      } else {
        const r = await api.del<{ deleted: number }>(`/api/people/${person.id}/enrollments`);
        toast.success(`${r.deleted} template(s) permanently deleted.`);
      }
      setConfirm(null);
      onChanged();
      enrollments.reload();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setConfirmBusy(false);
    }
  };

  const active = (enrollments.data ?? []).filter((e) => !e.revoked_at);
  return (
    <Card>
      <CardHeader
        title="Face enrollment"
        subtitle="Only the numeric face template is stored (encrypted at rest). Source photos are not kept."
        actions={
          admin && enrollments.data && enrollments.data.length > 0 ? (
            <>
              {active.length > 0 && (
                <Button size="sm" variant="outline" icon={<ShieldOff className="size-3.5" />} onClick={() => setConfirm("revoke")}>
                  Revoke templates
                </Button>
              )}
              <Button size="sm" variant="danger" icon={<Trash2 className="size-3.5" />} onClick={() => setConfirm("delete")}>
                Delete templates
              </Button>
            </>
          ) : undefined
        }
      />
      <div className="space-y-5 p-5">
        {person.is_synthetic && (
          <Notice tone="warn" title="DEMO record">
            This record belongs to the demo dataset. It has no face templates and is never matched by the real AI pipeline.
          </Notice>
        )}
        {!canEnroll && !person.is_synthetic && (
          <Notice tone="warn" title="Enrollment is blocked">
            Face images can only be enrolled for an active person whose status is Authorized, with notice provided and a consent reference recorded. Edit the profile to change this.
          </Notice>
        )}
        {admin && canEnroll && (
          <div>
            <input ref={input} type="file" accept="image/jpeg,image/png,image/webp,image/bmp" multiple hidden onChange={(e) => pick(e.target.files)} />
            <div className="flex flex-wrap items-center gap-3">
              <Button variant="outline" icon={<ImagePlus className="size-4" />} onClick={() => input.current?.click()}>
                Choose face images
              </Button>
              {!webcam && (
                <Button variant="outline" icon={<CameraIcon className="size-4" />} onClick={() => setWebcam(true)}>
                  Take a photo with my camera
                </Button>
              )}
              <Button variant="primary" icon={<Upload className="size-4" />} loading={busy} disabled={!files.length} onClick={enroll}>
                Enroll {files.length ? `${files.length} image${files.length > 1 ? "s" : ""}` : ""}
              </Button>
              <span className="text-[12.5px] text-ink-400">1–10 clear, front-facing photos; varied lighting improves low-light matching.</span>
            </div>
            {webcam && (
              <div className="mt-3 max-w-xl">
                <WebcamCapture
                  disabled={files.length >= 10}
                  captureLabel={files.length >= 10 ? "10 photos is the maximum" : "Take photo"}
                  onCapture={(file) => {
                    setFiles((list) => [...list, file].slice(0, 10));
                    setResult(null);
                  }}
                  onClose={() => setWebcam(false)}
                />
              </div>
            )}
            {files.length > 0 && (
              <ul className="mt-3 flex flex-wrap gap-2">
                {files.map((f) => (
                  <li key={f.name + f.size} className="rounded-md border border-ink-600 bg-ink-850 px-2.5 py-1 font-mono text-[11.5px] text-ink-200">
                    {f.name}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {!admin && <p className="text-[12.5px] text-ink-400">Only administrators can enroll or remove face templates.</p>}

        {result && (
          <div>
            <h3 className="mb-2 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">Quality check results</h3>
            <ul className="space-y-1.5">
              {result.results.map((r, i) => (
                <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-ink-700 bg-ink-850 px-3 py-2 text-[12.5px]">
                  <Badge tone={r.accepted ? "signal" : "fault"}>{r.accepted ? "Accepted" : "Rejected"}</Badge>
                  <Mono className="text-ink-100">{r.filename}</Mono>
                  {r.reason && <span className="text-fault-300">{r.reason}</span>}
                  {r.accepted && (
                    <span className="tabular ml-auto font-mono text-[11.5px] text-ink-300">
                      quality {fmt.score(r.quality_score)} · det {fmt.score(r.det_score)} · face {r.face_width ? `${Math.round(r.face_width)}px` : "—"} · brightness {r.brightness !== null ? Math.round(r.brightness) : "—"}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        <div>
          <h3 className="mb-2 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">Stored templates</h3>
          {enrollments.loading && !enrollments.data ? (
            <Skeleton className="h-16" />
          ) : enrollments.data && enrollments.data.length > 0 ? (
            <Table>
              <thead>
                <tr>
                  <Th>Enrolled</Th>
                  <Th>Model</Th>
                  <Th className="text-right">Quality</Th>
                  <Th className="text-right">Face px</Th>
                  <Th>Status</Th>
                </tr>
              </thead>
              <tbody>
                {enrollments.data.map((e) => (
                  <tr key={e.id}>
                    <Td className="text-ink-300">{fmt.dateTime(e.enrolled_at)}</Td>
                    <Td>
                      <Mono>{e.model_name}</Mono>
                    </Td>
                    <Td className="tabular text-right font-mono">{fmt.score(e.quality_score)}</Td>
                    <Td className="tabular text-right font-mono">{e.face_width ? Math.round(e.face_width) : "—"}</Td>
                    <Td>{e.revoked_at ? <Badge tone="fault">Revoked</Badge> : <Badge tone="signal">Active</Badge>}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          ) : (
            <p className="text-[13px] text-ink-400">No templates stored. This person will always appear as Unknown until enrolled.</p>
          )}
        </div>
      </div>
      <ConfirmDialog
        open={!!confirm}
        onClose={() => setConfirm(null)}
        busy={confirmBusy}
        onConfirm={runConfirmed}
        title={confirm === "revoke" ? "Revoke face templates?" : "Permanently delete face templates?"}
        confirmLabel={confirm === "revoke" ? "Revoke" : "Delete permanently"}
        message={
          confirm === "revoke"
            ? "Matching stops immediately. Templates stay in the database (marked revoked) for the audit trail."
            : "The biometric templates are erased and cannot be recovered. Sighting history is kept."
        }
      />
    </Card>
  );
}

function MovementHistory({ person }: { person: Person }) {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [sightingId, setSightingId] = useState<string | null>(null);
  const timeline = useAsync(
    (signal) => api.get<Timeline>(`/api/people/${person.id}/timeline`, { start: localInputToIso(start), end: localInputToIso(end) }, signal),
    [person.id, start, end],
  );
  const t = timeline.data;
  return (
    <Card>
      <CardHeader
        title="Movement history"
        subtitle="Chronological sightings with camera, time and visual evidence"
        actions={
          <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-ink-300">
            <label className="flex items-center gap-1.5">
              From
              <input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} className="h-8 rounded-md border border-ink-600 bg-ink-850 px-2 text-[12.5px] text-ink-100" />
            </label>
            <label className="flex items-center gap-1.5">
              To
              <input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} className="h-8 rounded-md border border-ink-600 bg-ink-850 px-2 text-[12.5px] text-ink-100" />
            </label>
            {(start || end) && (
              <Button size="sm" variant="ghost" onClick={() => { setStart(""); setEnd(""); }}>
                Clear
              </Button>
            )}
          </div>
        }
      />
      {timeline.error && !t ? (
        <ErrorState message={timeline.error} onRetry={timeline.reload} />
      ) : !t ? (
        <div className="p-5"><Skeleton className="h-48" /></div>
      ) : t.total === 0 ? (
        <EmptyState title="No sightings in this range" description="Sightings are created when a camera produces an AI match for this person." />
      ) : (
        <div className="space-y-6 p-5">
          <Notice tone="info">{t.notice}</Notice>

          <div>
            <h3 className="mb-3 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">Camera sequence (order of AI matches, not a map)</h3>
            <ol className="flex flex-wrap items-stretch gap-2">
              {t.camera_sequence.map((step, i) => (
                <li key={`${step.camera_id}-${i}`} className="flex items-center gap-2">
                  <div className="rounded-md border border-ink-600 bg-ink-850 px-3 py-2">
                    <p className="font-mono text-[12.5px] text-ink-50">{step.camera_code}</p>
                    <p className="text-[11.5px] text-ink-300">{step.camera_name}</p>
                    <p className="tabular mt-1 font-mono text-[11px] text-ink-400">
                      {fmt.dateTime(step.first_seen_at)}
                      {step.sightings > 1 ? ` · ${step.sightings}×` : ""}
                    </p>
                  </div>
                  {i < t.camera_sequence.length - 1 && <ArrowRight className="size-4 text-ink-500" />}
                </li>
              ))}
            </ol>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="h-[200px]">
              <h3 className="mb-2 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">Sightings per day</h3>
              <ResponsiveContainer width="100%" height="88%">
                <BarChart data={t.per_day} margin={{ left: 0, right: 8 }}>
                  <CartesianGrid stroke={CHART.grid} vertical={false} />
                  <XAxis dataKey="date" {...axisProps} tickFormatter={(v: string) => v.slice(5)} />
                  <YAxis {...axisProps} allowDecimals={false} width={28} />
                  <Tooltip cursor={{ fill: "rgba(255,255,255,0.03)" }} content={<ChartTooltip />} />
                  <Bar dataKey="count" name="Sightings" fill={CHART.signal} radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="h-[200px]">
              <h3 className="mb-2 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">Sightings per camera</h3>
              <ResponsiveContainer width="100%" height="88%">
                <BarChart data={t.per_camera} layout="vertical" margin={{ left: 8, right: 8 }}>
                  <CartesianGrid stroke={CHART.grid} horizontal={false} />
                  <XAxis type="number" {...axisProps} allowDecimals={false} />
                  <YAxis type="category" dataKey="camera_code" {...axisProps} width={96} tick={{ fill: CHART.muted, fontSize: 11, fontFamily: "IBM Plex Mono" }} />
                  <Tooltip cursor={{ fill: "rgba(255,255,255,0.03)" }} content={<ChartTooltip />} />
                  <Bar dataKey="count" name="Sightings" fill={CHART.info} radius={[0, 3, 3, 0]} barSize={14} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div>
            <h3 className="mb-3 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">Sightings ({t.total})</h3>
            <Table>
              <thead>
                <tr>
                  <Th>First seen</Th>
                  <Th>Camera</Th>
                  <Th>Duration</Th>
                  <Th>AI result</Th>
                  <Th>Source</Th>
                  <Th>Review</Th>
                </tr>
              </thead>
              <tbody>
                {t.sightings.map((s) => (
                  <tr key={s.id} className="cursor-pointer hover:bg-ink-850" onClick={() => setSightingId(s.id)}>
                    <Td className="tabular font-mono text-[12.5px]">{fmt.dateTime(s.first_seen_at)}</Td>
                    <Td>
                      <Mono className="text-ink-100">{s.camera?.camera_code}</Mono>
                      <span className="ml-2 text-[12px] text-ink-400">{s.camera?.location_label}</span>
                    </Td>
                    <Td className="tabular text-ink-300">{fmt.duration(s.duration_seconds)}</Td>
                    <Td>
                      <IdentityBadge name={person.full_name} similarity={s.face_match_confidence} />
                    </Td>
                    <Td>
                      <ModeBadge mode={s.source_mode} />
                    </Td>
                    <Td>
                      <ReviewBadge status={s.human_review_status} />
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        </div>
      )}
      <SightingDrawer sightingId={sightingId} onClose={() => setSightingId(null)} onChanged={timeline.reload} />
    </Card>
  );
}

export default function PersonProfile() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { can } = useAuth();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteHistory, setDeleteHistory] = useState(true);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const person = useAsync((signal) => api.get<Person>(`/api/people/${id}`, undefined, signal), [id]);
  const departments = useAsync((signal) => api.get<string[]>("/api/people/departments", undefined, signal), []);
  const reload = useCallback(() => person.reload(), [person]);
  const p = person.data;

  const save = async (values: ReturnType<typeof personToForm>) => {
    const updated = await api.patch<Person>(`/api/people/${id}`, formToPayload(values, true));
    person.setData(updated);
    toast.success("Profile updated.");
    setEditing(false);
  };

  const remove = async () => {
    setDeleteBusy(true);
    try {
      await api.del(`/api/people/${id}`, { delete_history: deleteHistory });
      toast.success("Individual deleted.");
      navigate("/people", { replace: true });
    } catch (error) {
      toast.error(errorMessage(error));
      setDeleteBusy(false);
    }
  };

  if (person.error && !p)
    return (
      <Card>
        <ErrorState message={person.error} onRetry={person.reload} />
        <div className="pb-6 text-center">
          <Link to="/people" className="text-[13px] text-signal-300 hover:underline">
            Back to registered individuals
          </Link>
        </div>
      </Card>
    );
  if (!p) return <Skeleton className="h-64" />;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={
          <Link to="/people" className="hover:underline">
            ← People & faces
          </Link>
        }
        title={p.full_name}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <Mono className="text-ink-100">{p.roll_number}</Mono>
            {p.department && <span>· {p.department}</span>}
            <AuthorizationBadge status={p.authorization_status} />
            <EnrollmentBadge status={p.enrollment_status} count={p.enrollment_count} />
            {p.is_synthetic && <ModeBadge mode="demo" />}
            {!p.is_active && <Badge tone="muted">Inactive</Badge>}
          </span>
        }
        actions={
          can("admin") && (
            <>
              <Button variant="outline" icon={<Pencil className="size-4" />} onClick={() => setEditing(true)}>
                Edit profile
              </Button>
              <Button variant="danger" icon={<Trash2 className="size-4" />} onClick={() => setDeleting(true)}>
                Delete
              </Button>
            </>
          )
        }
      />

      <div className="grid gap-6 xl:grid-cols-[360px_1fr]">
        <div className="space-y-6">
          <Card>
            <CardHeader title="Profile" />
            <div className="p-5">
              <KeyValue
                items={[
                  ["Email", p.email ?? "—"],
                  ["Department", p.department ?? "—"],
                  ["Notice provided", p.notice_provided ? "Yes" : "No"],
                  ["Consent reference", p.consent_reference ? <Mono key="c">{p.consent_reference}</Mono> : "—"],
                  ["Consent recorded", fmt.dateTime(p.consent_recorded_at)],
                  ["Sightings", fmt.int(p.sighting_count)],
                  ["Last seen", p.last_seen_at ? `${fmt.dateTime(p.last_seen_at)}${p.last_seen_camera ? ` · ${p.last_seen_camera}` : ""}` : "Never"],
                  ["Registered", fmt.dateTime(p.created_at)],
                ]}
              />
              {p.notes && <p className="mt-4 rounded-md bg-ink-850 px-3 py-2 text-[13px] text-ink-200">{p.notes}</p>}
            </div>
          </Card>
        </div>
        <div className="min-w-0 space-y-6">
          <EnrollmentPanel person={p} onChanged={reload} />
          <MovementHistory person={p} />
        </div>
      </div>

      <Modal open={editing} onClose={() => setEditing(false)} title="Edit profile" description="Changes are written to the audit log." wide>
        <PersonForm editing initial={personToForm(p)} departments={departments.data ?? []} submitLabel="Save changes" onSubmit={save} onCancel={() => setEditing(false)} />
      </Modal>
      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        busy={deleteBusy}
        onConfirm={remove}
        title={`Delete ${p.full_name}?`}
        confirmLabel="Delete individual"
        message="The profile and face templates are permanently deleted. This is recorded in the audit log."
      >
        <label className="flex cursor-pointer items-start gap-2.5 text-[13px] text-ink-200">
          <input type="checkbox" checked={deleteHistory} onChange={(e) => setDeleteHistory(e.target.checked)} className="mt-0.5 size-4 accent-[#c5f277]" />
          Also delete this person's sightings, events and evidence images
        </label>
      </ConfirmDialog>
    </div>
  );
}
