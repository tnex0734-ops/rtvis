import { ArrowDownUp, Download, Route, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { EvidenceImage, IdentityBadge, ModeBadge, ReviewBadge } from "../components/domain";
import { SightingDrawer } from "../components/RecordDrawers";
import { Button, Card, EmptyState, ErrorState, Field, Input, LinkButton, Mono, Notice, PageHeader, Pagination, Select, SkeletonRows, Table, Td, Th } from "../components/ui";
import { api, downloadFile, errorMessage } from "../lib/api";
import { fmt, localInputToIso } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { Camera, Page, Sighting } from "../lib/types";

const PAGE_SIZE = 20;
type Mode = "roll_number" | "name" | "q";

export default function Trace() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const [mode, setMode] = useState<Mode>((params.get("mode") as Mode) || "roll_number");
  const [term, setTerm] = useState(params.get("term") ?? "");
  const [cameraIds, setCameraIds] = useState<string[]>(params.getAll("camera"));
  const [start, setStart] = useState(params.get("start") ?? "");
  const [end, setEnd] = useState(params.get("end") ?? "");
  const [identity, setIdentity] = useState(params.get("identity") ?? "");
  const [source, setSource] = useState(params.get("source") ?? "");
  const [order, setOrder] = useState<"asc" | "desc">((params.get("order") as "asc" | "desc") || "asc");
  const [page, setPage] = useState(1);
  const [sightingId, setSightingId] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const submitted = params.get("go") === "1";

  const cameras = useAsync((signal) => api.get<Camera[]>("/api/cameras", undefined, signal), []);

  const query = useMemo(() => {
    const t = params.get("term")?.trim();
    const m = (params.get("mode") as Mode) || "roll_number";
    return {
      [m]: t || undefined,
      camera_id: params.getAll("camera"),
      start: localInputToIso(params.get("start") ?? ""),
      end: localInputToIso(params.get("end") ?? ""),
      identity: params.get("identity") || undefined,
      source_mode: params.get("source") || undefined,
      order: params.get("order") || "asc",
    };
  }, [params]);

  const results = useAsync(
    (signal) => (submitted ? api.get<Page<Sighting>>("/api/trace/search", { ...query, page, page_size: PAGE_SIZE }, signal) : Promise.resolve(null)),
    [query, page, submitted],
  );

  const search = (nextOrder = order) => {
    const next = new URLSearchParams();
    next.set("go", "1");
    next.set("mode", mode);
    if (term.trim()) next.set("term", term.trim());
    cameraIds.forEach((c) => next.append("camera", c));
    if (start) next.set("start", start);
    if (end) next.set("end", end);
    if (identity) next.set("identity", identity);
    if (source) next.set("source", source);
    next.set("order", nextOrder);
    setParams(next);
    setPage(1);
  };

  const exportCsv = async () => {
    setExporting(true);
    try {
      await downloadFile("/api/trace/export.csv", query, "rtvis-trace.csv");
      toast.success("Trace exported. The export was recorded in the audit log.");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setExporting(false);
    }
  };

  const items = results.data?.items ?? [];
  const persons = useMemo(() => {
    const map = new Map<string, { id: string; name: string; roll: string }>();
    items.forEach((s) => s.person && map.set(s.person.id, { id: s.person.id, name: s.person.full_name, roll: s.person.roll_number }));
    return [...map.values()];
  }, [items]);

  return (
    <div>
      <PageHeader
        eyebrow="Records"
        title="Search & trace"
        description="Find sightings by roll number, name, date and camera. Results are chronological so you can follow when and where an enrolled person was matched."
        actions={
          can("operator") &&
          submitted && (
            <Button variant="outline" icon={<Download className="size-4" />} loading={exporting} onClick={exportCsv} disabled={!results.data?.total}>
              Export CSV
            </Button>
          )
        }
      />
      <Card className="mb-6">
        <form
          className="grid gap-4 p-5 md:grid-cols-[180px_1fr] lg:grid-cols-[180px_1fr_auto]"
          onSubmit={(e) => {
            e.preventDefault();
            search();
          }}
        >
          <Field label="Search by" htmlFor="tr-mode">
            <Select id="tr-mode" value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
              <option value="roll_number">Roll number</option>
              <option value="name">Name</option>
              <option value="q">Any (name, roll, track)</option>
            </Select>
          </Field>
          <Field label={mode === "roll_number" ? "Roll number" : mode === "name" ? "Name" : "Search text"} htmlFor="tr-term">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-400" />
              <Input
                id="tr-term"
                value={term}
                onChange={(e) => setTerm(mode === "roll_number" ? e.target.value.toUpperCase() : e.target.value)}
                placeholder={mode === "roll_number" ? "e.g. RTV2024001" : mode === "name" ? "e.g. Asha Verma" : "Name, roll number or track ID"}
                className={mode === "roll_number" ? "pl-9 font-mono" : "pl-9"}
              />
            </div>
          </Field>
          <div className="flex items-end">
            <Button type="submit" variant="primary" className="w-full" icon={<Search className="size-4" />}>
              Search
            </Button>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 md:col-span-2 lg:col-span-3 lg:grid-cols-5">
            <Field label="From" htmlFor="tr-from">
              <Input id="tr-from" type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} />
            </Field>
            <Field label="To" htmlFor="tr-to">
              <Input id="tr-to" type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} />
            </Field>
            <Field label="Camera" htmlFor="tr-cam" hint={cameraIds.length > 1 ? `${cameraIds.length} selected` : "Ctrl/Cmd-click for several"}>
              <select
                id="tr-cam"
                multiple
                value={cameraIds}
                onChange={(e) => setCameraIds(Array.from(e.target.selectedOptions).map((o) => o.value))}
                className="h-[72px] w-full rounded-md border border-ink-600 bg-ink-850 px-2 py-1 text-[13px] text-ink-50"
              >
                {(cameras.data ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.camera_code}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Identity" htmlFor="tr-id">
              <Select id="tr-id" value={identity} onChange={(e) => setIdentity(e.target.value)}>
                <option value="">Known and unknown</option>
                <option value="known">AI-matched only</option>
                <option value="unknown">Unknown only</option>
              </Select>
            </Field>
            <Field label="Data source" htmlFor="tr-src">
              <Select id="tr-src" value={source} onChange={(e) => setSource(e.target.value)}>
                <option value="">Live and demo</option>
                <option value="live">Live pipeline only</option>
                <option value="demo">Demo data only</option>
              </Select>
            </Field>
          </div>
        </form>
      </Card>

      {!submitted ? (
        <Card>
          <EmptyState icon={<Route className="size-5" />} title="Search to build a trace" description="Enter a roll number or name, optionally narrow by date and camera, then search. Leave the box empty to list all sightings in the range." />
        </Card>
      ) : results.error && !results.data ? (
        <Card>
          <ErrorState message={results.error} onRetry={results.reload} />
        </Card>
      ) : !results.data ? (
        <Card>
          <SkeletonRows rows={6} />
        </Card>
      ) : (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-ink-700 px-5 py-3">
            <p className="text-[13px] text-ink-300">
              <span className="tabular font-mono text-ink-50">{results.data.total.toLocaleString()}</span> sighting(s), {order === "asc" ? "oldest first" : "newest first"}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              {persons.slice(0, 3).map((p) => (
                <LinkButton key={p.id} to={`/people/${p.id}`} size="sm" variant="outline" icon={<Route className="size-3.5" />}>
                  Movement history · {p.roll}
                </LinkButton>
              ))}
              <Button
                size="sm"
                variant="ghost"
                icon={<ArrowDownUp className="size-3.5" />}
                onClick={() => {
                  const next = order === "asc" ? "desc" : "asc";
                  setOrder(next);
                  search(next);
                }}
              >
                {order === "asc" ? "Newest first" : "Oldest first"}
              </Button>
            </div>
          </div>
          {results.data.items.length === 0 ? (
            <EmptyState title="No sightings found" description="Check the roll number spelling, widen the date range or include more cameras." />
          ) : (
            <>
              <div className="px-5 pt-4">
                <Notice tone="info">Every row is an AI result unless marked human verified. Track IDs belong to one camera session; consecutive rows on different cameras are separate matches, not continuous tracking.</Notice>
              </div>
              <Table className="mt-3">
                <thead>
                  <tr>
                    <Th className="w-[92px]">Evidence</Th>
                    <Th>Time</Th>
                    <Th>Person</Th>
                    <Th>Camera</Th>
                    <Th>Duration</Th>
                    <Th>AI result</Th>
                    <Th>Source</Th>
                    <Th>Review</Th>
                  </tr>
                </thead>
                <tbody>
                  {results.data.items.map((s) => (
                    <tr key={s.id} className="cursor-pointer transition-colors duration-150 hover:bg-ink-850" onClick={() => setSightingId(s.id)} tabIndex={0} onKeyDown={(k) => k.key === "Enter" && setSightingId(s.id)}>
                      <Td>
                        <EvidenceImage path={`/api/sightings/${s.id}/evidence`} available={s.has_evidence} alt={`Evidence for sighting at ${fmt.dateTime(s.first_seen_at)}`} className="h-12 w-[76px]" />
                      </Td>
                      <Td className="tabular font-mono text-[12.5px] whitespace-nowrap">
                        {fmt.dateTime(s.first_seen_at)}
                        <span className="block text-[11px] text-ink-400">→ {fmt.time(s.last_seen_at)}</span>
                      </Td>
                      <Td>
                        {s.person ? (
                          <>
                            <span className="block text-ink-50">{s.person.full_name}</span>
                            <Mono className="text-ink-400">{s.person.roll_number}</Mono>
                          </>
                        ) : (
                          <span className="text-ink-300">Unknown person</span>
                        )}
                      </Td>
                      <Td>
                        <Mono className="block text-ink-100">{s.camera?.camera_code}</Mono>
                        <span className="text-[11.5px] text-ink-400">{s.camera?.location_label ?? s.camera?.name}</span>
                      </Td>
                      <Td className="tabular text-ink-300">{fmt.duration(s.duration_seconds)}</Td>
                      <Td>
                        <IdentityBadge name={s.person?.full_name} similarity={s.face_match_confidence} />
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
              <Pagination page={page} pageSize={PAGE_SIZE} total={results.data.total} onPage={setPage} />
            </>
          )}
        </Card>
      )}
      <SightingDrawer sightingId={sightingId} onClose={() => setSightingId(null)} onChanged={results.reload} />
    </div>
  );
}
