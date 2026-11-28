import { Cpu, Database, FlaskConical, KeyRound, LogOut, RefreshCw, ScanFace, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { useAuth } from "../../auth/AuthProvider";
import { ModeBadge } from "../../components/domain";
import { useSystem } from "../../components/Layout";
import { Badge, Button, Card, CardHeader, ConfirmDialog, Field, Input, KeyValue, Mono, Notice, Skeleton, Table, Td, Th } from "../../components/ui";
import { api, ApiError, errorMessage } from "../../lib/api";
import { fmt, STATE_LABELS } from "../../lib/format";
import type { VisionStatus } from "../../lib/types";
import { passwordProblem } from "./AdminsTab";

function ModelState({ state, present, error }: { state: string; present: boolean; error: string | null }) {
  if (error) return <Badge tone="fault" dot title={error}>Error</Badge>;
  if (state === "ready" || state === "loaded") return <Badge tone="signal" dot>Loaded</Badge>;
  if (!present) return <Badge tone="warn" dot>Weights missing</Badge>;
  return <Badge tone="muted" dot>{state === "not_loaded" ? "Not loaded yet" : state.replace(/_/g, " ")}</Badge>;
}

export function SystemTab() {
  const { can } = useAuth();
  const { status, refresh } = useSystem();
  const [loadingModels, setLoadingModels] = useState(false);
  const [modelErrors, setModelErrors] = useState<Record<string, string> | null>(null);
  const [demoAction, setDemoAction] = useState<"seed" | "clear" | null>(null);
  const [demoBusy, setDemoBusy] = useState(false);
  const [demoResult, setDemoResult] = useState<{ action: string; stats: Record<string, number> } | null>(null);
  const admin = can("admin");

  const loadModels = async () => {
    setLoadingModels(true);
    try {
      const result = await api.post<{ ok: boolean; errors: Record<string, string>; vision: VisionStatus }>("/api/system/models/load");
      setModelErrors(result.ok ? null : result.errors);
      if (result.ok) toast.success("YOLOv8 and InsightFace models loaded and validated.");
      else toast.error("One or more models failed to load. See the details below.");
      await refresh();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setLoadingModels(false);
    }
  };

  const runDemo = async () => {
    if (!demoAction) return;
    setDemoBusy(true);
    try {
      const stats = await api.post<Record<string, number>>(`/api/system/demo/${demoAction}`);
      setDemoResult({ action: demoAction, stats });
      toast.success(demoAction === "seed" ? "Demo data loaded. It is labelled DEMO everywhere." : "Demo data removed.");
      setDemoAction(null);
      await refresh();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setDemoBusy(false);
    }
  };

  if (!status) {
    return (
      <div className="grid gap-5 lg:grid-cols-2">
        <Skeleton className="h-56" />
        <Skeleton className="h-56" />
      </div>
    );
  }
  const v = status.vision;

  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-2">
                <Database className="size-4 text-ink-300" /> Runtime
              </span>
            }
            actions={
              <Button size="sm" variant="ghost" icon={<RefreshCw className="size-3.5" />} onClick={() => refresh()}>
                Refresh
              </Button>
            }
          />
          <div className="p-5">
            <KeyValue
              items={[
                ["Application", status.app],
                ["Environment", <Mono key="env">{status.environment}</Mono>],
                [
                  "Database",
                  <span key="db" className="inline-flex flex-wrap items-center gap-2">
                    <Mono>{status.database_version ?? status.database}</Mono>
                    {typeof status.database_latency_ms === "number" && (
                      <Badge
                        tone={status.database_latency_ms > 50 ? "warn" : "muted"}
                        title={status.database_latency_ms > 50 ? "Each database write waits this long. A database far from the server slows down saving sightings while cameras run." : "Time for one database round trip."}
                      >
                        {status.database_latency_ms < 1 ? "<1" : Math.round(status.database_latency_ms)} ms per query
                      </Badge>
                    )}
                  </span>,
                ],
                ["Processing", status.processing_enabled ? <Badge key="p" tone="signal" dot>Enabled</Badge> : <Badge key="p" tone="fault" dot>Stopped by kill switch</Badge>],
                ["Camera workers", `${status.live_workers} live · ${status.demo_workers} demo`],
                ["Realtime clients", String(status.websocket_clients)],
                ["Demo mode", status.demo_mode_available ? <Badge key="d" tone="warn">Available (DEMO_MODE=true)</Badge> : <Badge key="d" tone="muted">Disabled</Badge>],
                ["Server time", fmt.dateTime(status.time)],
              ]}
            />
          </div>
        </Card>

        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-2">
                <Cpu className="size-4 text-ink-300" /> AI models
              </span>
            }
            subtitle={v.vision_enabled ? "Real inference models used by live and uploaded-video cameras." : "Vision is disabled (ENABLE_VISION=false). Only demo cameras can run."}
            actions={
              admin && v.vision_enabled ? (
                <Button size="sm" variant="secondary" loading={loadingModels} icon={<ScanFace className="size-3.5" />} onClick={loadModels}>
                  Load &amp; validate
                </Button>
              ) : undefined
            }
          />
          <div className="space-y-4 p-5">
            <div className="rounded-md border border-ink-700 p-3.5">
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="text-[13px] font-semibold text-ink-50">Person &amp; object detection</span>
                <ModelState state={v.detector.state} present={v.detector.weights_present} error={v.detector.error} />
              </div>
              <KeyValue
                items={[
                  ["Model", <Mono key="m">{v.detector.model}</Mono>],
                  ["Tracker", <Mono key="t">{v.detector.tracker}</Mono>],
                  ["Device", <Mono key="d">{v.detector.device ?? "not loaded yet"}</Mono>],
                ]}
              />
              {v.detector.error && <p className="mt-2 text-[12.5px] text-fault-300">{v.detector.error}</p>}
            </div>
            <div className="rounded-md border border-ink-700 p-3.5">
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="text-[13px] font-semibold text-ink-50">Face detection &amp; recognition</span>
                <ModelState state={v.face.state} present={v.face.weights_present} error={v.face.error} />
              </div>
              <KeyValue
                items={[
                  ["Model", <Mono key="m">{v.face.model}</Mono>],
                  ["Runtime", <Mono key="r">{v.face.runtime}</Mono>],
                  ["Templates in memory", String(v.face.templates_loaded)],
                ]}
              />
              {v.face.error && <p className="mt-2 text-[12.5px] text-fault-300">{v.face.error}</p>}
            </div>
            <div className="rounded-md border border-ink-700 p-3.5">
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="text-[13px] font-semibold text-ink-50">Weapon-class model</span>
                {v.weapon ? <ModelState state={v.weapon.state} present={v.weapon.primary_weights_present} error={v.weapon.error} /> : <Badge tone="muted">Not reported</Badge>}
              </div>
              {v.weapon ? (
                <>
                  <KeyValue
                    items={[
                      ["Model", <Mono key="m">{v.weapon.model}</Mono>],
                      ["Dataset", v.weapon.dataset || (v.weapon.source === "oiv7" ? "Open Images V7" : "COCO")],
                      ["Primary model", <Mono key="p">{v.weapon.primary_model}</Mono>],
                      ["Device", <Mono key="d">{v.weapon.device || "not loaded yet"}</Mono>],
                      ["Input size", `${v.weapon.input_size}px`],
                      ["Frames analysed", fmt.int(v.weapon.frames_analysed)],
                      ["Last inference", v.weapon.last_inference_ms === null || v.weapon.last_inference_ms === undefined ? "—" : `${v.weapon.last_inference_ms.toFixed(1)} ms`],
                      ["Alerts raised", fmt.int(v.weapon.alerts_raised)],
                    ]}
                  />
                  <div className="mt-3 border-t border-ink-800 pt-3 text-[12.5px]">
                    <p className="font-medium text-ink-200">Coverage</p>
                    <p className="mt-1 leading-relaxed text-ink-400">{v.weapon.coverage.length ? v.weapon.coverage.join(", ") : "No classes reported."}</p>
                    {v.weapon.not_covered.length > 0 && <p className="mt-1 leading-relaxed text-ink-400">Not covered: {v.weapon.not_covered.join(", ")}</p>}
                  </div>
                  {(v.weapon.reduced_coverage || !v.weapon.primary_weights_present) && (
                    <Notice tone="warn" title={v.weapon.primary_weights_present ? "Reduced coverage" : "Primary weights missing"}>
                      {v.weapon.primary_weights_present
                        ? "The fallback model covers fewer classes than the primary Open Images V7 model."
                        : "The primary Open Images V7 weights are not present. Download models with python -m app.cli download-models. Until then, coverage is reduced."}
                      {v.weapon.primary_weights_present && <span className="mt-1 block">Download or validate models with <Mono>python -m app.cli download-models</Mono>.</span>}
                    </Notice>
                  )}
                  <div className="mt-3 border-t border-ink-800 pt-3">
                    <p className="text-[12px] font-semibold tracking-wide text-ink-300 uppercase">Measured validation figures</p>
                    <p className="mt-1 text-[12.5px] leading-relaxed text-ink-400">
                      On Open Images V7 validation photos at the default settings (confidence 0.25, 640 px), an alert was raised on 114 of 323 photos containing a weapon-class object (35%): 66% of knife photos, 77% of handgun photos, 70% of rifle photos and 17% of sword photos. Objects smaller than 1% of the picture were found 0 of 103 times. There were 0 false alerts on 600 photos with no weapon labelled. These are close-up photos; CCTV footage will usually do worse. Full report: docs/evidence/weapon_model_eval_640.txt.
                    </p>
                  </div>
                </>
              ) : (
                <Notice tone="info">This server did not return weapon model status. Download models with <Mono>python -m app.cli download-models</Mono> and refresh.</Notice>
              )}
              <p className="mt-3 text-[12px] leading-relaxed text-ink-400">Ultralytics YOLOv8 and its Open Images V7 weights are licensed under AGPL-3.0. Weapon-class output is advisory and requires human verification.</p>
            </div>
            {modelErrors && (
              <Notice tone="fault" title="Model load errors">
                {Object.entries(modelErrors).map(([k, msg]) => (
                  <span key={k} className="block">
                    <strong>{k}:</strong> {msg}
                  </span>
                ))}
              </Notice>
            )}
            <p className="text-[12px] leading-relaxed text-ink-400">
              Models load on first use when a camera starts, or explicitly with the button above. Download them with <Mono>python -m app.cli download-models</Mono>. Licences: Ultralytics YOLOv8 is AGPL-3.0; the InsightFace buffalo_l models are for non-commercial research use only.
            </p>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader title="Running camera workers" subtitle="Per-camera processing rate and end-to-end latency reported by each worker." />
        {status.running_cameras.length === 0 ? (
          <p className="p-5 text-[13px] text-ink-400">No camera is running. Start one from Camera management or Live monitoring.</p>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Camera</Th>
                <Th>Mode</Th>
                <Th>State</Th>
                <Th className="text-right">FPS</Th>
                <Th className="text-right">Latency</Th>
              </tr>
            </thead>
            <tbody>
              {status.running_cameras.map((c) => (
                <tr key={c.camera_id}>
                  <Td>
                    <Mono className="text-ink-50">{c.camera_code}</Mono>
                  </Td>
                  <Td>
                    <ModeBadge mode={c.mode} />
                  </Td>
                  <Td>{STATE_LABELS[c.state] ?? c.state}</Td>
                  <Td className="tabular text-right font-mono">{c.fps === null ? "—" : c.fps.toFixed(1)}</Td>
                  <Td className="tabular text-right font-mono">{c.latency_ms === null ? "—" : `${Math.round(c.latency_ms)} ms`}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>

      <Card className="border-warn-500/30">
        <CardHeader
          title={
            <span className="flex items-center gap-2">
              <FlaskConical className="size-4 text-warn-400" /> Demo data
            </span>
          }
          subtitle="For evaluating the interface without cameras or enrolled faces."
        />
        <div className="space-y-4 p-5">
          <Notice tone="warn" title="Simulated records, clearly separated">
            Loading demo data creates synthetic people (roll numbers starting with DEMO, no face images or templates), demo cameras and about a week of scripted events. Every demo record is stored with source mode DEMO, shown with an amber DEMO badge and can be excluded from search and reports. It is never presented as model output.
          </Notice>
          {!status.demo_mode_available && <Notice tone="info">Demo mode is disabled on this server (DEMO_MODE=false). Clearing existing demo records is still possible.</Notice>}
          {admin ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" icon={<FlaskConical className="size-3.5" />} disabled={!status.demo_mode_available} onClick={() => setDemoAction("seed")}>
                Load demo data
              </Button>
              <Button variant="danger" icon={<Trash2 className="size-3.5" />} onClick={() => setDemoAction("clear")}>
                Remove demo data
              </Button>
            </div>
          ) : (
            <p className="text-[13px] text-ink-400">Only administrators can load or remove demo data.</p>
          )}
          {demoResult && (
            <div className="rounded-md border border-ink-700 p-3.5">
              <p className="mb-2 text-[12px] font-semibold tracking-wide text-ink-300 uppercase">{demoResult.action === "seed" ? "Loaded" : "Removed"}</p>
              <KeyValue items={Object.entries(demoResult.stats).map(([k, n]) => [k.replace(/_/g, " "), <span key={k} className="tabular font-mono">{String(n)}</span>])} />
            </div>
          )}
        </div>
      </Card>

      <ConfirmDialog
        open={!!demoAction}
        onClose={() => setDemoAction(null)}
        onConfirm={runDemo}
        busy={demoBusy}
        tone={demoAction === "seed" ? "primary" : "danger"}
        title={demoAction === "seed" ? "Load synthetic demo data?" : "Remove all demo data?"}
        confirmLabel={demoAction === "seed" ? "Load demo data" : "Remove demo data"}
        message={
          demoAction === "seed"
            ? "Synthetic people, demo cameras and scripted events will be added and labelled DEMO. Running it again does not duplicate people or cameras."
            : "Running demo cameras are stopped, and every record with source mode DEMO is deleted together with the synthetic people and demo cameras. Live records are not touched."
        }
      />
    </div>
  );
}

export function AccountTab() {
  const { user, logout } = useAuth();
  const [form, setForm] = useState({ current: "", next: "", confirm: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const found: Record<string, string> = {};
    if (!form.current) found.current = "Enter your current password.";
    const problem = passwordProblem(form.next);
    if (problem) found.next = problem;
    else if (form.next === form.current) found.next = "Choose a password different from the current one.";
    if (!found.next && form.next !== form.confirm) found.confirm = "Passwords do not match.";
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      await api.post("/api/auth/password", { current_password: form.current, new_password: form.next });
      setForm({ current: "", next: "", confirm: "" });
      toast.success("Password changed. Your other sessions were signed out.");
    } catch (error) {
      if (error instanceof ApiError && error.status === 400) setErrors({ current: error.detail });
      else setFormError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  if (!user) return null;
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_1.2fr]">
      <Card>
        <CardHeader title="Profile" />
        <div className="space-y-5 p-5">
          <KeyValue
            items={[
              ["Username", <Mono key="u" className="text-ink-50">{user.username}</Mono>],
              ["Display name", user.display_name || "—"],
              ["Role", <Badge key="r" tone={user.role === "admin" ? "signal" : user.role === "operator" ? "info" : "neutral"}>{user.role}</Badge>],
              ["Last sign-in", fmt.dateTime(user.last_login_at)],
              ["Account created", fmt.dateTime(user.created_at)],
            ]}
          />
          <p className="text-[12.5px] text-ink-400">Sessions expire automatically after a period of inactivity. Display name and role are managed by an administrator.</p>
          <Button variant="secondary" icon={<LogOut className="size-3.5" />} onClick={() => logout()}>
            Sign out
          </Button>
        </div>
      </Card>
      <Card>
        <CardHeader
          title={
            <span className="flex items-center gap-2">
              <KeyRound className="size-4 text-ink-300" /> Change password
            </span>
          }
          subtitle="At least 10 characters with letters and numbers. This session stays signed in; all others are revoked."
        />
        <form onSubmit={submit} noValidate className="space-y-4 p-5">
          {formError && <Notice tone="fault">{formError}</Notice>}
          <Field label="Current password" required htmlFor="pw-current" error={errors.current}>
            <Input id="pw-current" type="password" autoComplete="current-password" value={form.current} onChange={(e) => setForm((f) => ({ ...f, current: e.target.value }))} />
          </Field>
          <Field label="New password" required htmlFor="pw-new" error={errors.next}>
            <Input id="pw-new" type="password" autoComplete="new-password" value={form.next} onChange={(e) => setForm((f) => ({ ...f, next: e.target.value }))} />
          </Field>
          <Field label="Confirm new password" required htmlFor="pw-confirm" error={errors.confirm}>
            <Input id="pw-confirm" type="password" autoComplete="new-password" value={form.confirm} onChange={(e) => setForm((f) => ({ ...f, confirm: e.target.value }))} />
          </Field>
          <div className="flex justify-end">
            <Button type="submit" variant="primary" loading={busy}>
              Update password
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
