import clsx from "clsx";
import { ChevronDown, ChevronRight, Filter, RefreshCw, RotateCcw } from "lucide-react";
import { Fragment, useMemo, useState } from "react";
import { Badge, Button, Card, CardHeader, Checkbox, EmptyState, ErrorState, Field, Input, Mono, Notice, Pagination, Select, SkeletonRows, Table, Td, Th } from "../../components/ui";
import { api } from "../../lib/api";
import { fmt, localInputToIso } from "../../lib/format";
import { useAsync, useDebounced } from "../../lib/hooks";
import type { AuditEntry, LogEntry, Page } from "../../lib/types";

// ------------------------------------------------------------------ audit log

const AUDIT_PAGE = 50;

interface AuditFilters {
  action: string;
  actor: string;
  q: string;
  start: string;
  end: string;
}

const EMPTY_AUDIT: AuditFilters = { action: "", actor: "", q: "", start: "", end: "" };

function actionTone(action: string): "neutral" | "signal" | "warn" | "fault" | "info" | "muted" {
  if (action.endsWith("login_failed") || action.endsWith("blocked") || action.endsWith("kill_switch")) return "fault";
  if (action.endsWith("deleted") || action.endsWith("revoked") || action.startsWith("retention.") || action.endsWith("cleared")) return "warn";
  if (action.startsWith("export.") || action.startsWith("report.")) return "info";
  if (action.startsWith("auth.")) return "muted";
  return "neutral";
}

function metadataSummary(entry: AuditEntry): string {
  const m = entry.metadata;
  if (!m) return "";
  const parts: string[] = [];
  for (const key of ["username", "roll_number", "camera_code", "filename", "status", "reason", "rows", "accepted", "rejected"]) {
    if (m[key] !== undefined && m[key] !== null && typeof m[key] !== "object") parts.push(`${key.replace(/_/g, " ")}: ${String(m[key])}`);
  }
  if (m.changes && typeof m.changes === "object") parts.push(`changed: ${Object.keys(m.changes as object).join(", ")}`);
  return parts.slice(0, 3).join(" · ");
}

export function AuditTab() {
  const [draft, setDraft] = useState<AuditFilters>(EMPTY_AUDIT);
  const [filters, setFilters] = useState<AuditFilters>(EMPTY_AUDIT);
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const actions = useAsync((signal) => api.get<string[]>("/api/audit/actions", undefined, signal), []);
  const query = useMemo(
    () => ({ action: filters.action || undefined, actor: filters.actor.trim() || undefined, q: filters.q.trim() || undefined, start: localInputToIso(filters.start), end: localInputToIso(filters.end) }),
    [filters],
  );
  const log = useAsync((signal) => api.get<Page<AuditEntry>>("/api/audit", { ...query, page, page_size: AUDIT_PAGE }, signal), [query, page]);
  const set = <K extends keyof AuditFilters>(k: K, v: AuditFilters[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const active = JSON.stringify(filters) !== JSON.stringify(EMPTY_AUDIT);

  // Group actions by their prefix ("person.", "camera.", …) so a whole area can be selected.
  const groups = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const a of actions.data ?? []) {
      const prefix = a.split(".")[0];
      map.set(prefix, [...(map.get(prefix) ?? []), a]);
    }
    return [...map.entries()];
  }, [actions.data]);

  return (
    <Card>
      <CardHeader title="Audit trail" subtitle="Who did what and when: sign-ins, enrollment, registry and camera changes, settings, reviews and exports. Entries cannot be edited from the UI." />
      <form
        className="grid gap-3 border-y border-ink-700 p-4 sm:grid-cols-2 lg:grid-cols-5"
        onSubmit={(e) => {
          e.preventDefault();
          setPage(1);
          setFilters(draft);
        }}
      >
        <Field label="Action" htmlFor="au-action">
          <Select id="au-action" value={draft.action} onChange={(e) => set("action", e.target.value)}>
            <option value="">All actions</option>
            {groups.map(([prefix, list]) => (
              <optgroup key={prefix} label={prefix}>
                <option value={`${prefix}.`}>All {prefix} actions</option>
                {list.map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </optgroup>
            ))}
          </Select>
        </Field>
        <Field label="Actor (username)" htmlFor="au-actor">
          <Input id="au-actor" value={draft.actor} onChange={(e) => set("actor", e.target.value.toLowerCase())} className="font-mono" placeholder="exact username" />
        </Field>
        <Field label="Contains" htmlFor="au-q">
          <Input id="au-q" value={draft.q} onChange={(e) => set("q", e.target.value)} placeholder="roll number, camera ID…" />
        </Field>
        <Field label="From" htmlFor="au-from">
          <Input id="au-from" type="datetime-local" value={draft.start} onChange={(e) => set("start", e.target.value)} />
        </Field>
        <Field label="To" htmlFor="au-to">
          <Input id="au-to" type="datetime-local" value={draft.end} onChange={(e) => set("end", e.target.value)} />
        </Field>
        <div className="flex justify-end gap-2 sm:col-span-2 lg:col-span-5">
          {active && (
            <Button
              variant="ghost"
              icon={<RotateCcw className="size-3.5" />}
              onClick={() => {
                setDraft(EMPTY_AUDIT);
                setFilters(EMPTY_AUDIT);
                setPage(1);
              }}
            >
              Reset
            </Button>
          )}
          <Button variant="secondary" icon={<RefreshCw className="size-3.5" />} onClick={log.reload}>
            Refresh
          </Button>
          <Button type="submit" variant="primary" icon={<Filter className="size-3.5" />}>
            Apply filters
          </Button>
        </div>
      </form>
      {log.error && !log.data ? (
        <ErrorState message={log.error} onRetry={log.reload} />
      ) : !log.data ? (
        <SkeletonRows rows={8} />
      ) : log.data.items.length === 0 ? (
        <EmptyState title="No audit entries" description={active ? "No entries match these filters." : "Actions will be listed here as they happen."} />
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th className="w-8">
                  <span className="sr-only">Expand</span>
                </Th>
                <Th>Time</Th>
                <Th>Actor</Th>
                <Th>Action</Th>
                <Th>Target</Th>
                <Th>Details</Th>
                <Th>IP address</Th>
              </tr>
            </thead>
            <tbody>
              {log.data.items.map((entry) => {
                const expanded = open === entry.id;
                return (
                  <Fragment key={entry.id}>
                    <tr className={clsx("transition-colors duration-150 hover:bg-ink-850", entry.metadata && "cursor-pointer")} onClick={() => entry.metadata && setOpen(expanded ? null : entry.id)}>
                      <Td>
                        {entry.metadata ? (
                          // A real button carries the expanded state for keyboard and screen-reader users;
                          // clicking anywhere on the row remains a mouse shortcut.
                          <button
                            type="button"
                            className="grid size-6 place-items-center rounded"
                            aria-expanded={expanded}
                            aria-label={`${expanded ? "Hide" : "Show"} details for ${entry.action}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              setOpen(expanded ? null : entry.id);
                            }}
                          >
                            {expanded ? <ChevronDown className="size-3.5 text-ink-300" /> : <ChevronRight className="size-3.5 text-ink-400" />}
                          </button>
                        ) : null}
                      </Td>
                      <Td className="tabular font-mono text-[12.5px] whitespace-nowrap">{fmt.dateTime(entry.created_at)}</Td>
                      <Td>{entry.actor_username ? <Mono className="text-ink-50">{entry.actor_username}</Mono> : <span className="text-ink-400">system</span>}</Td>
                      <Td>
                        <Badge tone={actionTone(entry.action)} className="font-mono">
                          {entry.action}
                        </Badge>
                      </Td>
                      <Td className="text-[12.5px] text-ink-300">
                        {entry.target_type ? (
                          <>
                            {entry.target_type.replace(/_/g, " ")} {entry.target_id && <Mono className="text-ink-400">{entry.target_id.slice(0, 8)}</Mono>}
                          </>
                        ) : (
                          "—"
                        )}
                      </Td>
                      <Td className="max-w-[320px] truncate text-[12.5px] text-ink-300">{metadataSummary(entry) || "—"}</Td>
                      <Td>
                        <Mono className="text-ink-400">{entry.ip_address ?? "—"}</Mono>
                      </Td>
                    </tr>
                    {expanded && entry.metadata && (
                      <tr>
                        <Td colSpan={7} className="bg-ink-950">
                          <pre className="max-h-72 overflow-auto rounded-md border border-ink-700 bg-ink-900 p-3 font-mono text-[12px] leading-relaxed text-ink-200">{JSON.stringify(entry.metadata, null, 2)}</pre>
                        </Td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </Table>
          <Pagination page={page} pageSize={AUDIT_PAGE} total={log.data.total} onPage={setPage} />
        </>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ server logs

const LEVEL_TONE: Record<string, "fault" | "warn" | "info" | "muted" | "neutral"> = {
  CRITICAL: "fault",
  ERROR: "fault",
  WARNING: "warn",
  INFO: "info",
  DEBUG: "muted",
};

export function LogsTab() {
  const [level, setLevel] = useState("");
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(300);
  const [follow, setFollow] = useState(true);
  const term = useDebounced(q.trim(), 350);
  const logs = useAsync(
    (signal) => api.get<LogEntry[]>("/api/system/logs", { level: level || undefined, q: term || undefined, limit }, signal),
    [level, term, limit],
    follow ? 5000 : undefined,
  );
  // The API already returns the newest record first.
  const rows = logs.data ?? [];

  return (
    <Card>
      <CardHeader
        title="Server logs"
        subtitle="Most recent INFO-and-above records from the backend's in-memory buffer (newest first, up to 1,500). The buffer resets when the server restarts; the process output keeps the full history."
        actions={
          <Button variant="secondary" icon={<RefreshCw className={clsx("size-3.5", logs.loading && "animate-spin")} />} onClick={logs.reload}>
            Refresh
          </Button>
        }
      />
      <div className="grid gap-3 border-y border-ink-700 p-4 sm:grid-cols-[180px_1fr_140px_auto] sm:items-end">
        <Field label="Minimum level" htmlFor="lg-level">
          <Select id="lg-level" value={level} onChange={(e) => setLevel(e.target.value)}>
            <option value="">Info and above</option>
            <option value="WARNING">Warning</option>
            <option value="ERROR">Error</option>
            <option value="CRITICAL">Critical</option>
          </Select>
        </Field>
        <Field label="Contains" htmlFor="lg-q">
          <Input id="lg-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="camera code, logger, message…" />
        </Field>
        <Field label="Records" htmlFor="lg-limit">
          <Select id="lg-limit" value={String(limit)} onChange={(e) => setLimit(Number(e.target.value))}>
            {[100, 300, 800, 1500].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </Select>
        </Field>
        <div className="pb-2">
          <Checkbox checked={follow} onChange={setFollow} label="Auto-refresh (5 s)" />
        </div>
      </div>
      {logs.error && !logs.data ? (
        <ErrorState message={logs.error} onRetry={logs.reload} />
      ) : !logs.data ? (
        <SkeletonRows rows={8} />
      ) : rows.length === 0 ? (
        <EmptyState title="No log records" description={level || term ? "Nothing matches the current filter." : "The log buffer is empty."} />
      ) : (
        <div className="max-h-[560px] overflow-auto">
          <table className="w-full min-w-[720px] border-collapse font-mono text-[12px]">
            <tbody>
              {rows.map((row, i) => (
                <tr key={`${row.time}-${i}`} className="border-b border-ink-800 align-top hover:bg-ink-850">
                  <td className="tabular px-4 py-1.5 whitespace-nowrap text-ink-400">{fmt.dateTime(row.time)}</td>
                  <td className="px-2 py-1.5">
                    <Badge tone={LEVEL_TONE[row.level] ?? "neutral"}>{row.level}</Badge>
                  </td>
                  <td className="px-2 py-1.5 whitespace-nowrap text-ink-300">{row.logger}</td>
                  <td className="px-4 py-1.5 break-all whitespace-pre-wrap text-ink-100">{row.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="border-t border-ink-700 px-5 py-3">
        <Notice tone="info">Credentials embedded in stream URLs (for example rtsp://user:password@…) are masked by a redaction filter before records are stored or shown. Passwords, session tokens and face embeddings are never logged by the application.</Notice>
      </div>
    </Card>
  );
}
