import { ArrowRight, BookOpen, Camera, CheckCircle2, CircleHelp, ClipboardCheck, Download, FileText, Fingerprint, Play, Search, ShieldAlert, Users, Wrench } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { Badge, Button, Card, CardHeader, LinkButton, Notice, PageHeader, Table, Td, Th } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import type { Role } from "../lib/types";

const PAGES = [
  ["Dashboard", "/", "At-a-glance counts, recent activity, camera health and processing status. LIVE means real model inference; DEMO means labelled synthetic history."],
  ["Live monitoring", "/live", "Select a camera, start or stop it (Operator+), inspect the annotated stream, active detections, tracks and event feed. The browser camera asks permission and requires HTTPS or localhost."],
  ["Sighting history", "/sightings", "Filter event and sighting records by camera, identity, class, review state and source. Open a row to inspect evidence. Operator+ can add review notes and mark an AI match verified or rejected."],
  ["Search & trace", "/trace", "Search by roll number, name or tracking text, optionally filter dates and camera, follow a chronological trail, and open a person's profile. Operator+ can export the filtered CSV; exports are audited."],
  ["Reports", "/reports", "Generate a stored report for a time range and optional camera/person filters, then download its PDF or CSV. Synthetic records remain labelled DEMO."],
  ["Registered individuals", "/people", "Search the registry and open individual profiles. Admins register people and maintain notice/authorization details; enrollment is blocked until the person is authorized."],
  ["Individual profile", "/people", "Open a person from the registry to review authorization, face-enrollment quality results, sightings and movement history. Cross-camera movement is a sequence of independent matches, not GPS or unknown-person re-identification."],
  ["Cameras", "/cameras", "Review source and status. Admins create/edit/delete cameras and upload video. Operators start, stop, test or reconnect existing cameras from Live monitoring."],
  ["System settings", "/settings", "Administrators change processing and retention settings, load models, manage demo data and accounts. Operators can read the audit log; viewers can inspect permitted read-only settings."],
  ["Usage guide", "/guide", "Return here for the role matrix, guided demo tasks, safety notes and commands for running automated tests."],
] as const;

const ROLE_ROWS: [string, string, string, string][] = [
  ["Dashboard, search, movement history, sightings, reports", "Read", "Read", "Read"],
  ["Start / stop / test existing cameras; browser-camera relay", "Yes", "Yes", "No"],
  ["Review sightings and events; create reports; read audit log", "Yes", "Yes", "No"],
  ["Create/edit/delete cameras; upload video", "Yes", "No", "No"],
  ["Register/enroll/authorize people", "Yes", "No", "No"],
  ["Change settings; run retention; manage synthetic demo data", "Yes", "No", "No"],
  ["Create/change/delete user accounts or passwords", "Real admin only", "No", "No"],
];

type Task = { title: string; detail: string; to: string; role: Role; icon: typeof Play };
const TASKS: Task[] = [
  { title: "Try a labelled synthetic camera", detail: "If synthetic demo history is available, open Live monitoring, select DEMO-CAM-01, then Start. The generator is scripted—not YOLO or InsightFace output—and the UI badges it DEMO.", to: "/live", role: "operator", icon: Play },
  { title: "Search for SYN-A001", detail: "Use the roll-number search. This fictional sample person and real-model walkthrough video exist only when the optional sample environment has been loaded.", to: "/trace?mode=roll_number&term=SYN-A001&go=1", role: "viewer", icon: Search },
  { title: "Open a profile and movement history", detail: "From search results or Registered individuals, open SYN-A001. Review sightings and the camera sequence; this is not GPS or cross-camera re-identification.", to: "/people", role: "viewer", icon: Fingerprint },
  { title: "Review an AI sighting", detail: "Open an event/sighting to inspect its evidence. Add a note, then mark verified or reject the match. Verification is a human action, not a model output.", to: "/sightings", role: "operator", icon: CheckCircle2 },
  { title: "Generate a PDF or CSV report", detail: "Set a time window and filters, generate the report, then use its PDF and CSV download actions. Export operations are audit logged.", to: "/reports", role: "operator", icon: Download },
  { title: "Switch to Viewer", detail: "In the top navbar select Viewer. Confirm camera controls and other write actions become unavailable; this is enforced by the API too.", to: "/", role: "viewer", icon: ShieldAlert },
  { title: "Share a browser camera", detail: "An Admin first creates a Browser camera (for example BROWSER-01). An Operator selects it in Live monitoring and shares the device camera after granting browser permission. HTTPS or localhost is required.", to: "/live", role: "operator", icon: Camera },
  { title: "Enroll a person (Admin only)", detail: "Register a fictional test person with notice and authorization details, open the profile, then upload a suitable face image. Never enroll someone without lawful authority and informed consent.", to: "/people", role: "admin", icon: Users },
];


export default function Guide() {
  const { user, can } = useAuth();
  const [seeding, setSeeding] = useState(false);
  const [seedMessage, setSeedMessage] = useState<string | null>(null);
  const [seedError, setSeedError] = useState<string | null>(null);

  const loadSyntheticHistory = async () => {
    setSeeding(true);
    setSeedMessage(null);
    setSeedError(null);
    try {
      const result = await api.post<Record<string, number>>("/api/system/demo/seed");
      setSeedMessage(`Synthetic demo data is loaded. Added or refreshed ${Object.values(result).reduce((a, b) => a + b, 0)} labelled records. Open Live monitoring and select DEMO-CAM-01.`);
    } catch (error) {
      setSeedError(errorMessage(error));
    } finally {
      setSeeding(false);
    }
  };

  return (
    <div>
      <PageHeader eyebrow="Help & practice" title="RTVIS usage guide" description="A practical map of the application, permissions and safe demo exercises. Synthetic demo records are labelled; AI matches are advisory and always need human verification." actions={<Badge tone={user?.is_demo ? "warn" : "signal"}>{user?.is_demo ? "DEMO SESSION" : `Signed in · ${user?.role}`}</Badge>} />

      <div className="grid gap-4 xl:grid-cols-[1.3fr_0.7fr]">
        <Card className="p-5">
          <div className="flex items-start gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-signal-950 text-signal-300"><BookOpen className="size-5" /></span>
            <div>
              <h2 className="text-[16px] font-semibold text-ink-50">How to use RTVIS</h2>
              <p className="mt-2 text-[13px] leading-relaxed text-ink-300">Start with the dashboard to check which cameras are running. Open Live monitoring to inspect current frames and tracks. Use Sighting history to review individual events, then Search & trace to follow a known person's chronological sightings. Reports capture selected filters into a downloadable snapshot.</p>
              <p className="mt-2 text-[13px] leading-relaxed text-ink-300">For a real identity comparison, an administrator must register and authorize a person, record the notice/consent reference, and enroll a suitable face image. YOLO detections, face matches and similarity scores are AI outputs—not proof of identity. A trained human reviewer must verify before any consequential action.</p>
            </div>
          </div>
        </Card>
        <Notice tone="warn" title="Important: AI is advisory">
          Do not make attendance, access, disciplinary or other consequential decisions from an unreviewed AI match. Synthetic DEMO records are not inference results. Use only authorized sources and people who have been properly notified.
        </Notice>
      </div>

      <section className="mt-8" aria-labelledby="page-map-title">
        <h2 id="page-map-title" className="mb-3 text-[17px] font-semibold text-ink-50">Page-by-page guide</h2>
        <div className="grid gap-3 md:grid-cols-2">
          {PAGES.map(([title, to, detail]) => (
            <Card key={title} className="p-4">
              <div className="flex items-start justify-between gap-3">
                <div><h3 className="text-[13.5px] font-medium text-ink-100">{title}</h3><p className="mt-1.5 text-[12.5px] leading-relaxed text-ink-400">{detail}</p></div>
                <Link to={to} aria-label={`Open ${title}`} className="rounded p-1.5 text-ink-400 hover:bg-ink-700 hover:text-signal-300"><ArrowRight className="size-4" /></Link>
              </div>
            </Card>
          ))}
        </div>
      </section>

      <section className="mt-8" aria-labelledby="role-matrix-title">
        <Card>
          <CardHeader title="Role permissions" subtitle="Demo accounts use the same server-side permissions as real accounts. Account and password management is unavailable to every demo session." />
          <div className="overflow-x-auto">
            <Table>
              <thead><tr><Th>Capability</Th><Th>Admin</Th><Th>Operator</Th><Th>Viewer</Th></tr></thead>
              <tbody>{ROLE_ROWS.map(([capability, admin, operator, viewer]) => <tr key={capability}><Td>{capability}</Td><Td>{admin}</Td><Td>{operator}</Td><Td>{viewer}</Td></tr>)}</tbody>
            </Table>
          </div>
        </Card>
      </section>

      <section className="mt-8" aria-labelledby="demo-checklist-title">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
          <div><h2 id="demo-checklist-title" className="text-[17px] font-semibold text-ink-50">Try it: guided demo checklist</h2><p className="mt-1 text-[12.5px] text-ink-400">Start with the role you have, and use the navbar to switch demo roles without signing in again.</p></div>
          {user?.is_demo && <Badge tone="warn">Your current role: {user.role}</Badge>}
        </div>
        {can("admin") && (
          <Card className="mb-3 flex flex-wrap items-center justify-between gap-3 p-4">
            <div><p className="text-[13px] font-medium text-ink-100">Load labelled synthetic history</p><p className="mt-1 text-[12px] text-ink-400">Creates DEMO-CAM-01..03 and synthetic charts/sightings. Does not load AI models or run inference.</p></div>
            <Button size="sm" variant="outline" loading={seeding} onClick={() => void loadSyntheticHistory()}>Load demo data</Button>
            {seedMessage && <p role="status" className="w-full text-[12px] text-signal-300">{seedMessage}</p>}
            {seedError && <p role="alert" className="w-full text-[12px] text-fault-300">{seedError}</p>}
          </Card>
        )}
        {user?.is_demo && user.role === "viewer" && <Notice className="mb-3" tone="info">Switch to Admin to load synthetic history, or Operator to start cameras and review sightings. Viewer remains read-only.</Notice>}
        <div className="grid gap-3 md:grid-cols-2">
          {TASKS.map((task, i) => {
            const Icon = task.icon;
            const allowed = can(task.role);
            return (
              <Card key={task.title} className="flex gap-3 p-4">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-ink-800 font-mono text-[12px] text-signal-300">{String(i + 1).padStart(2, "0")}</span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2"><h3 className="text-[13px] font-medium text-ink-100">{task.title}</h3><Badge tone={allowed ? "signal" : "muted"}>{task.role}+ role</Badge></div>
                  <p className="mt-1.5 text-[12px] leading-relaxed text-ink-400">{task.detail}</p>
                  <Link to={task.to} className="mt-2 inline-flex items-center gap-1.5 text-[12px] font-medium text-signal-300 hover:text-signal-200"><Icon className="size-3.5" />{allowed ? "Open exercise" : "Open page (read-only)"}<ArrowRight className="size-3" /></Link>
                </div>
              </Card>
            );
          })}
        </div>
      </section>

      <section className="mt-8 grid gap-4 xl:grid-cols-2" aria-labelledby="testing-title">
        <Card>
          <CardHeader title="How to run the automated tests" subtitle="From the project directory in a terminal. The full suite includes CPU model-inference tests and takes a few minutes." />
          <div className="space-y-3 px-5 pb-5">
            <div><p className="mb-1 text-[12px] font-medium text-ink-200">Full backend suite (Linux / macOS)</p><pre tabIndex={0} className="overflow-x-auto rounded-md border border-ink-700 bg-ink-950 p-3 font-mono text-[11.5px] leading-relaxed text-signal-200">{`cd backend
RTVIS_ENV=testing .venv/bin/python -m pytest -v -p no:cacheprovider`}</pre></div>
            <div><p className="mb-1 text-[12px] font-medium text-ink-200">Windows PowerShell, if using a Windows checkout</p><pre tabIndex={0} className="overflow-x-auto rounded-md border border-ink-700 bg-ink-950 p-3 font-mono text-[11.5px] leading-relaxed text-signal-200">{`cd backend
$env:RTVIS_ENV = "testing"
.venv\\Scripts\\python.exe -m pytest -v -p no:cacheprovider`}</pre></div>
            <div><p className="mb-1 text-[12px] font-medium text-ink-200">Frontend checks</p><pre tabIndex={0} className="overflow-x-auto rounded-md border border-ink-700 bg-ink-950 p-3 font-mono text-[11.5px] leading-relaxed text-signal-200">{`cd client
pnpm typecheck
pnpm build`}</pre></div>
            <p className="text-[11.5px] leading-relaxed text-ink-400">Tests use an isolated temporary SQLite database. They do not write to your development database. Test output is the evidence; do not treat an unrun test as passing.</p>
          </div>
        </Card>
        <Card>
          <CardHeader title="Try the running application" subtitle="After starting RTVIS, these scripts exercise the application through its HTTP API and browser." />
          <div className="space-y-3 px-5 pb-5">
            <pre tabIndex={0} className="overflow-x-auto rounded-md border border-ink-700 bg-ink-950 p-3 font-mono text-[11.5px] leading-relaxed text-signal-200">{`# No-password demo flow: entry, first-open tour, role switch and exit
python scripts/demo_access_smoke.py --base http://127.0.0.1:3000
# Load fictional SYN-A001 / SAMPLE-WALK data (requires a real admin login)
RTVIS_ADMIN_PASSWORD='<password>' python scripts/setup_sample_env.py --base http://127.0.0.1:3000
# Headless UI / API smoke tests (against a running instance)
RTVIS_ADMIN_PASSWORD='<password>' python scripts/capture_screenshots.py --base http://127.0.0.1:3000
RTVIS_ADMIN_PASSWORD='<password>' python scripts/a11y_audit.py --base http://127.0.0.1:3000`}</pre>
            <p className="text-[11.5px] leading-relaxed text-ink-400">Cameras and CPU model tests can take time. Review the test results and limitations in the project README and docs/TEST_RESULTS.md.</p>
            <LinkButton to="/settings?tab=system" variant="outline" size="sm" icon={<Wrench className="size-3.5" />}>System settings</LinkButton>
          </div>
        </Card>
      </section>

      <Notice className="mt-6" tone="info" title="Sample video versus synthetic demo">
        <span>DEMO-CAM-01 uses the clearly labelled scripted generator. To see real YOLOv8/ByteTrack/InsightFace inference, a real administrator must load the fictional sample environment with <code>scripts/setup_sample_env.py</code>; models and sample videos must be installed. It then appears as SAMPLE-WALK and is processed by the actual pipeline.</span>
      </Notice>

      <div className="mt-8 flex flex-wrap gap-2">
        <LinkButton to="/" variant="primary" icon={<ClipboardCheck className="size-4" />}>Go to dashboard</LinkButton>
        <LinkButton to="/live" variant="outline" icon={<Play className="size-4" />}>Live monitoring</LinkButton>
        <LinkButton to="/reports" variant="outline" icon={<FileText className="size-4" />}>Reports</LinkButton>
        <LinkButton to="/settings" variant="outline" icon={<CircleHelp className="size-4" />}>Settings</LinkButton>
      </div>
    </div>
  );
}
