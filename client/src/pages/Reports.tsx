import { FileDown, FileText, Sheet, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { BarList, CHART } from "../components/charts";
import { Badge, Button, Card, CardHeader, Checkbox, ConfirmDialog, EmptyState, ErrorState, Field, Input, KeyValue, Modal, Mono, Notice, PageHeader, Pagination, Select, SkeletonRows, Table, Td, Th } from "../components/ui";
import { PageHelp } from "../components/PageHelp";
import { api, ApiError, downloadFile, errorMessage } from "../lib/api";
import { className, fmt, localInputToIso, toLocalInput, WEAPON_REVIEW_LABELS } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { Camera, Page, Person, Report } from "../lib/types";

const PAGE_SIZE = 10;

function ReportSummaryView({ report }: { report: Report }) {
  const s = report.summary;
  if (!s) return <p className="text-[13px] text-ink-400">No summary stored for this report.</p>;
  return (
    <div className="space-y-5">
      {s.contains_demo_data && (
        <Notice tone="warn" title="Contains demo data">
          Some records in this report were produced by the demo generator, not the AI pipeline. The PDF marks them as DEMO DATA.
        </Notice>
      )}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ["Sightings", s.sightings],
          ["AI-matched", s.recognized_sightings],
          ["Unknown", s.unknown_sightings],
          ["Events", s.events],
        ].map(([label, value]) => (
          <div key={label as string} className="rounded-md border border-ink-700 bg-ink-850 px-3 py-2.5">
            <p className="text-[11.5px] text-ink-400">{label}</p>
            <p className="tabular font-display text-xl font-semibold text-ink-50">{fmt.int(value as number)}</p>
          </div>
        ))}
      </div>
      {s.weapon_alerts && s.weapon_alerts.total > 0 && (
        <div className="rounded-md border border-warn-500/30 bg-warn-500/[0.04] p-4">
          <h3 className="mb-3 font-mono text-[11px] tracking-[0.14em] text-warn-300 uppercase">Weapon-class alerts</h3>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              ["Total", s.weapon_alerts.total],
              [WEAPON_REVIEW_LABELS.verified, s.weapon_alerts.confirmed],
              [WEAPON_REVIEW_LABELS.rejected, s.weapon_alerts.false_alarm],
              [WEAPON_REVIEW_LABELS.unreviewed, s.weapon_alerts.unreviewed],
            ].map(([label, value]) => (
              <div key={label as string}>
                <p className="text-[11.5px] text-ink-400">{label}</p>
                <p className="tabular font-display text-xl font-semibold text-ink-50">{fmt.int(value as number)}</p>
              </div>
            ))}
          </div>
          <div className="mt-4 border-t border-ink-800 pt-3">
            <p className="mb-2 text-[11.5px] text-ink-400">By class</p>
            <div className="flex flex-wrap gap-2">
              {Object.entries(s.weapon_alerts.by_class).map(([key, value]) => (
                <Badge key={key} tone="muted">{className(key)} · {fmt.int(value)}</Badge>
              ))}
            </div>
          </div>
        </div>
      )}
      <KeyValue
        items={[
          ["Period", `${fmt.dateTime(report.filters.start)} → ${fmt.dateTime(report.filters.end)}`],
          ["Person", report.filters.person_label ?? "All individuals"],
          ["Cameras", report.filters.camera_ids.length ? `${report.filters.camera_ids.length} selected` : "All cameras"],
          ["Data source", report.filters.source_mode === "all" ? "Live and demo" : report.filters.source_mode],
          ["Similarity range", s.similarity.mean !== null ? `${fmt.score(s.similarity.min)} – ${fmt.score(s.similarity.max)} (mean ${fmt.score(s.similarity.mean)})` : "—"],
          ["Human reviewed", `${s.verified} verified · ${s.rejected} rejected`],
          ["Records span", s.first_record ? `${fmt.dateTime(s.first_record)} → ${fmt.dateTime(s.last_record)}` : "—"],
        ]}
      />
      <div className="grid gap-6 sm:grid-cols-2">
        <div>
          <h3 className="mb-2 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">Per camera</h3>
          <BarList rows={Object.entries(s.per_camera).map(([k, v]) => ({ key: k, label: <Mono>{k}</Mono>, value: v }))} />
        </div>
        <div>
          <h3 className="mb-2 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">Objects</h3>
          <BarList color={CHART.info} rows={Object.entries(s.object_detections).map(([k, v]) => ({ key: k, label: className(k), value: v }))} empty="No objects included." />
        </div>
      </div>
      {s.per_person.length > 0 && (
        <div>
          <h3 className="mb-2 font-mono text-[11px] tracking-[0.14em] text-ink-400 uppercase">Per person</h3>
          <ul className="divide-y divide-ink-800 rounded-md border border-ink-700">
            {s.per_person.slice(0, 12).map((p) => (
              <li key={p.roll_number} className="flex items-center justify-between px-3 py-2 text-[13px]">
                <span>
                  {p.name} <Mono className="ml-1 text-ink-400">{p.roll_number}</Mono>
                </span>
                <span className="tabular font-mono text-ink-200">{p.sightings}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-[12px] text-ink-400">AI matches are advisory. The PDF includes the filter criteria, generation time and a human-verification disclaimer.</p>
    </div>
  );
}

function ReportForm({ cameras, people, onCreated }: { cameras: Camera[]; people: Person[]; onCreated: (report: Report) => void }) {
  const now = new Date();
  const weekAgo = new Date(now.getTime() - 7 * 86400000);
  const [title, setTitle] = useState("");
  const [start, setStart] = useState(toLocalInput(weekAgo));
  const [end, setEnd] = useState(toLocalInput(now));
  const [personId, setPersonId] = useState("");
  const [cameraIds, setCameraIds] = useState<string[]>([]);
  const [includeObjects, setIncludeObjects] = useState(true);
  const [includeWeapons, setIncludeWeapons] = useState(true);
  const [includeUnknown, setIncludeUnknown] = useState(true);
  const [source, setSource] = useState<"all" | "live" | "demo">("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const s = localInputToIso(start);
    const en = localInputToIso(end);
    if (!s || !en) return setError("Choose a start and end date.");
    if (new Date(s) >= new Date(en)) return setError("The end must be after the start.");
    setBusy(true);
    try {
      const report = await api.post<Report>("/api/reports", {
        title: title.trim() || null,
        start: s,
        end: en,
        person_id: personId || null,
        camera_ids: cameraIds,
        include_objects: includeObjects,
        include_weapons: includeWeapons,
        include_unknown: includeUnknown,
        source_mode: source,
      });
      toast.success(`Report generated with ${report.record_count} record(s).`);
      onCreated(report);
      setTitle("");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4 p-5" noValidate>
      {error && <Notice tone="fault">{error}</Notice>}
      <Field label="Title" htmlFor="rp-title" hint="Optional. A title is generated from the filters if left empty.">
        <Input id="rp-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="From" htmlFor="rp-start" required>
          <Input id="rp-start" type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} />
        </Field>
        <Field label="To" htmlFor="rp-end" required>
          <Input id="rp-end" type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} />
        </Field>
      </div>
      <Field label="Person" htmlFor="rp-person">
        <Select id="rp-person" value={personId} onChange={(e) => setPersonId(e.target.value)}>
          <option value="">All individuals</option>
          {people.map((p) => (
            <option key={p.id} value={p.id}>
              {p.full_name} ({p.roll_number})
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Cameras" htmlFor="rp-cams" hint={cameraIds.length ? `${cameraIds.length} selected · Ctrl/Cmd-click to change` : "None selected = all cameras"}>
        <select
          id="rp-cams"
          multiple
          value={cameraIds}
          onChange={(e) => setCameraIds(Array.from(e.target.selectedOptions).map((o) => o.value))}
          className="h-24 w-full rounded-md border border-ink-600 bg-ink-850 px-2 py-1 text-[13px] text-ink-50"
        >
          {cameras.map((c) => (
            <option key={c.id} value={c.id}>
              {c.camera_code} — {c.name}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Data source" htmlFor="rp-src">
        <Select id="rp-src" value={source} onChange={(e) => setSource(e.target.value as "all" | "live" | "demo")}>
          <option value="all">Live and demo (demo rows are labelled)</option>
          <option value="live">Live pipeline only</option>
          <option value="demo">Demo data only</option>
        </Select>
      </Field>
      <div className="space-y-2">
        <Checkbox checked={includeUnknown} onChange={setIncludeUnknown} label="Include sightings of unknown people" />
        <Checkbox checked={includeObjects} onChange={setIncludeObjects} label="Include object detections" />
        <Checkbox
          checked={includeWeapons}
          onChange={setIncludeWeapons}
          disabled={Boolean(personId)}
          label={
            <>
              Include weapon-class alerts
              {personId && <span className="ml-1 text-[12px] text-ink-400">(not available for person-specific reports; alerts are never linked to people)</span>}
            </>
          }
        />
      </div>
      <Button type="submit" variant="primary" className="w-full" loading={busy} icon={<FileText className="size-4" />}>
        {busy ? "Generating report…" : "Generate report"}
      </Button>
    </form>
  );
}

export default function Reports() {
  const { can } = useAuth();
  const [page, setPage] = useState(1);
  const [viewing, setViewing] = useState<Report | null>(null);
  const [latest, setLatest] = useState<Report | null>(null);
  const [deleting, setDeleting] = useState<Report | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const reports = useAsync((signal) => api.get<Page<Report>>("/api/reports", { page, page_size: PAGE_SIZE }, signal), [page]);
  const cameras = useAsync((signal) => api.get<Camera[]>("/api/cameras", undefined, signal), []);
  const people = useAsync((signal) => api.get<Page<Person>>("/api/people", { page_size: 200 }, signal), []);

  const download = async (report: Report, format: "pdf" | "csv") => {
    setBusy(`${report.id}-${format}`);
    try {
      await downloadFile(`/api/reports/${report.id}/download`, { format }, `rtvis-report.${format}`);
      toast.success(`${format.toUpperCase()} downloaded.`);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(null);
    }
  };

  const remove = async () => {
    if (!deleting) return;
    setBusy("delete");
    try {
      await api.del(`/api/reports/${deleting.id}`);
      toast.success("Report deleted.");
      if (latest?.id === deleting.id) setLatest(null);
      setDeleting(null);
      reports.reload();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div>
      <PageHeader eyebrow="Records" title="Reports" description="Summaries of sightings and detections for a period, person and set of cameras, exported as PDF or CSV." />
      <PageHelp
        id="reports"
        summary="Build a report for a time period, cameras and optional filters, then review the summary or download a PDF/CSV. AI output is advisory and every alert needs human verification."
        steps={[
          { title: "Set the filters", body: "Choose dates, cameras, data source and whether to include object or weapon-class records." },
          { title: "Generate", body: "The report is saved and the generation is recorded in the audit log." },
          { title: "Review the summary", body: "Check counts, review status and class breakdown before downloading." },
        ]}
        tips={["Person-specific reports do not include weapon-class alerts because those object records are never linked to people.", "DEMO records remain labelled in the summary and exports."]}
      />
      <div className="grid gap-6 xl:grid-cols-[400px_1fr]">
        <Card className="h-fit">
          <CardHeader title="New report" subtitle="Generation is recorded in the audit log" />
          {can("operator") ? (
            <ReportForm
              cameras={cameras.data ?? []}
              people={people.data?.items ?? []}
              onCreated={(r) => {
                setLatest(r);
                setPage(1);
                reports.reload();
              }}
            />
          ) : (
            <p className="p-5 text-[13px] text-ink-400">Operators and administrators can generate and download reports.</p>
          )}
        </Card>

        <div className="min-w-0 space-y-6">
          {latest && (
            <Card>
              <CardHeader
                title={latest.title}
                subtitle={`Just generated · ${latest.record_count} record(s)`}
                actions={
                  <>
                    <Button size="sm" variant="primary" icon={<FileDown className="size-3.5" />} loading={busy === `${latest.id}-pdf`} onClick={() => download(latest, "pdf")}>
                      PDF
                    </Button>
                    <Button size="sm" variant="outline" icon={<Sheet className="size-3.5" />} loading={busy === `${latest.id}-csv`} onClick={() => download(latest, "csv")}>
                      CSV
                    </Button>
                  </>
                }
              />
              <div className="p-5">
                {latest.record_count === 0 && <Notice tone="warn" className="mb-4">No records matched these filters. The report was still created so the empty result is documented.</Notice>}
                <ReportSummaryView report={latest} />
              </div>
            </Card>
          )}
          <Card>
            <CardHeader title="Generated reports" subtitle="Newest first" />
            {reports.error && !reports.data ? (
              <ErrorState message={reports.error} onRetry={reports.reload} />
            ) : !reports.data ? (
              <SkeletonRows rows={4} />
            ) : reports.data.items.length === 0 ? (
              <EmptyState icon={<FileText className="size-5" />} title="No reports yet" description="Generate a report from the form to see it here." />
            ) : (
              <>
                <Table>
                  <thead>
                    <tr>
                      <Th>Title</Th>
                      <Th>Created</Th>
                      <Th className="text-right">Records</Th>
                      <Th>Data</Th>
                      <Th className="text-right">Actions</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {reports.data.items.map((r) => (
                      <tr key={r.id} className="hover:bg-ink-850">
                        <Td>
                          <button type="button" className="text-left text-ink-50 hover:text-signal-300" onClick={() => setViewing(r)}>
                            {r.title}
                          </button>
                          <span className="block text-[11.5px] text-ink-400">{r.filters.person_label ?? "All individuals"}</span>
                        </Td>
                        <Td className="text-ink-300">
                          {fmt.dateTime(r.created_at)}
                          <span className="block text-[11.5px] text-ink-400">by {r.created_by_username ?? "—"}</span>
                        </Td>
                        <Td className="tabular text-right font-mono">{fmt.int(r.record_count)}</Td>
                        <Td>
                          <span className="flex gap-1">
                            {r.summary?.contains_live_data && <Badge tone="signal">LIVE</Badge>}
                            {r.summary?.contains_demo_data && <Badge tone="warn">DEMO</Badge>}
                            {!r.summary?.contains_live_data && !r.summary?.contains_demo_data && <Badge tone="muted">empty</Badge>}
                          </span>
                        </Td>
                        <Td className="text-right">
                          <span className="inline-flex gap-1">
                            {can("operator") && (
                              <>
                                <Button size="sm" variant="ghost" loading={busy === `${r.id}-pdf`} onClick={() => download(r, "pdf")}>
                                  PDF
                                </Button>
                                <Button size="sm" variant="ghost" loading={busy === `${r.id}-csv`} onClick={() => download(r, "csv")}>
                                  CSV
                                </Button>
                              </>
                            )}
                            {can("admin") && (
                              <Button size="sm" variant="ghost" aria-label={`Delete ${r.title}`} onClick={() => setDeleting(r)}>
                                <Trash2 className="size-3.5" />
                              </Button>
                            )}
                          </span>
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
                <Pagination page={page} pageSize={PAGE_SIZE} total={reports.data.total} onPage={setPage} />
              </>
            )}
          </Card>
        </div>
      </div>

      <Modal open={!!viewing} onClose={() => setViewing(null)} title={viewing?.title ?? "Report"} description={viewing ? `Generated ${fmt.dateTime(viewing.created_at)} · ${viewing.record_count} record(s)` : undefined} wide
        footer={
          viewing && can("operator") ? (
            <>
              <Button variant="outline" icon={<Sheet className="size-3.5" />} loading={busy === `${viewing.id}-csv`} onClick={() => download(viewing, "csv")}>
                CSV
              </Button>
              <Button variant="primary" icon={<FileDown className="size-3.5" />} loading={busy === `${viewing.id}-pdf`} onClick={() => download(viewing, "pdf")}>
                Download PDF
              </Button>
            </>
          ) : undefined
        }
      >
        {viewing && <ReportSummaryView report={viewing} />}
      </Modal>
      <ConfirmDialog open={!!deleting} onClose={() => setDeleting(null)} busy={busy === "delete"} onConfirm={remove} title="Delete report?" confirmLabel="Delete report" message={`"${deleting?.title}" will be removed. Underlying sightings are not affected.`} />
    </div>
  );
}
