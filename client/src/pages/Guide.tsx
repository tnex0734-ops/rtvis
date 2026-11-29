import { ArrowRight, BookOpen, Camera, CheckCircle2, CircleHelp, ClipboardCheck, Download, FileText, Film, Fingerprint, Image as ImageIcon, Play, Search, ShieldAlert, Users, Wrench } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { Badge, Button, Card, CardHeader, LinkButton, Notice, PageHeader, Table, Td, Th } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import type { Role } from "../lib/types";

const PAGES = [
  ["Start here", "/", "The home page. Seven big task cards: watch the demo, analyse a video, check a photo, register a face, recognise people with your camera, review alerts, search and report. Each card says which role it needs."],
  ["Dashboard", "/dashboard", "At-a-glance counts, recent activity, weapon-class alerts, camera health and processing status. LIVE means real model inference; DEMO means labelled scripted data."],
  ["Live monitoring", "/live", "Select a camera, start or stop it (Operator+), and watch the annotated picture: lime = registered person (AI match), white = not recognised, cyan = object, red = possible weapon (verify). The browser camera needs HTTPS or localhost."],
  ["Use my camera", "/camera", "Operator+. Turn on this device's webcam: the server finds people, matches registered faces and draws name tags on the picture. “In view now” lists who is in front of the camera; each recognition is saved as a sighting. Needs HTTPS (the published site) or localhost; leaving the page stops the camera."],
  ["Analyse video / photo", "/analyze", "Upload a video of any size up to 500 MB (Admin; large files are sent in pieces, keep the page open) or try a bundled sample; it is processed by the real models with a progress bar and a results summary. Results are saved; the video file itself is temporary on the hosted site. The Photo tab (Operator+) checks a single picture instantly and stores nothing."],
  ["Sightings & alerts", "/sightings", "Every event and sighting, plus a Weapon alerts tab. Open a row to see evidence. Operator+ marks a face match verified or rejected, and a weapon alert “Confirm weapon present” or “False alarm”."],
  ["Search & trace", "/trace", "Search by roll number, name or tracking text, optionally filter dates and camera, follow a chronological trail, and open a person's profile. Operator+ can export the filtered CSV; exports are audited."],
  ["Reports", "/reports", "Generate a stored report for a time range and optional camera/person filters (optionally including weapon-class alerts), then download its PDF or CSV. Demo records remain labelled DEMO."],
  ["People & faces", "/people", "The registry of people who may be recognised. Admins use “Register a face (guided)”: details and consent, face photos (upload them or take one with the webcam), then a quality check. Fictional sample faces are provided."],
  ["Individual profile", "/people", "Open a person to review authorization, stored face templates, sightings and movement history. Cross-camera movement is a sequence of independent matches, not GPS or unknown-person re-identification."],
  ["Cameras", "/cameras", "Review sources and status. Admins create, edit and delete cameras (RTSP/HTTP, webcam, browser camera, uploaded file). Uploaded videos for analysis also appear here as VID- cameras."],
  ["Settings", "/settings", "Administrators change processing, weapon-class and retention settings, load models, manage demo data and accounts. The System tab shows each model, its measured accuracy and licence."],
  ["Guide", "/guide", "Return here for the role matrix, guided demo tasks, safety notes and commands for running automated tests."],
] as const;

const ROLE_ROWS: [string, string, string, string][] = [
  ["Dashboard, search, movement history, sightings, reports", "Read", "Read", "Read"],
  ["Start / stop / test existing cameras; “Use my camera” and browser-camera relay", "Yes", "Yes", "No"],
  ["Review sightings, events and weapon-class alerts; create reports; read audit log", "Yes", "Yes", "No"],
  ["Check a single photo (nothing is stored)", "Yes", "Yes", "No"],
  ["Create/edit/delete cameras; upload and analyse a video", "Yes", "No", "No"],
  ["Register people and their faces (with consent)", "Yes", "No", "No"],
  ["Change settings; run retention; manage synthetic demo data", "Yes", "No", "No"],
  ["Create/change/delete user accounts or passwords", "Real admin only", "No", "No"],
];

type Task = { title: string; detail: string; to: string; role: Role; icon: typeof Play };
const TASKS: Task[] = [
  { title: "Watch the demo camera", detail: "On Start here press “Watch the demo”. DEMO-CAM-01 shows scripted people walking. It is not model output and is badged DEMO everywhere.", to: "/", role: "operator", icon: Play },
  { title: "See a DEMO weapon alert", detail: "Keep watching the demo camera: about 6 seconds into each 48-second loop a red DEMO knife/handgun prop appears, an alert is raised, and the red bar at the top offers “Review now”.", to: "/live", role: "operator", icon: ShieldAlert },
  { title: "Analyse the sample weapon video", detail: "Open Analyse video / photo and press “Analyse this sample” on the 15-second clip. The real weapon model should flag the knife and the handgun and ignore the car.", to: "/analyze", role: "admin", icon: Film },
  { title: "Check a photo", detail: "On the Photo tab choose a sample (knife, handgun, car) or drop your own picture. Boxes are drawn on the image; nothing is stored.", to: "/analyze?tab=photo", role: "operator", icon: ImageIcon },
  { title: "Register a face (guided)", detail: "Open People & faces › “Register a face (guided)” and choose “Use sample Person A”. Then check “Different photo of Person A” on the Photo tab: it should be suggested as Person A. Never register a real person without their informed consent.", to: "/people?register=1", role: "admin", icon: Users },
  { title: "Review an alert", detail: "Open Sightings & alerts › Weapon alerts, open one, look at the evidence picture, then press “Confirm weapon present” or “False alarm”. Face matches are reviewed the same way on the other tabs.", to: "/sightings?tab=weapons", role: "operator", icon: CheckCircle2 },
  { title: "Search for SYN-A001", detail: "After registering Sample Person A and analysing the walkthrough video, search the roll number to see a chronological trail and open the profile.", to: "/trace?mode=roll_number&term=SYN-A001&go=1", role: "viewer", icon: Search },
  { title: "Generate a PDF or CSV report", detail: "Set a time window and filters, optionally include weapon-class alerts, generate the report, then download the PDF and CSV. Export operations are audit logged.", to: "/reports", role: "operator", icon: Download },
  { title: "Switch to Viewer", detail: "In the top bar set “Viewing as” to Viewer. Camera controls and other write actions disappear; the API enforces this too.", to: "/", role: "viewer", icon: Fingerprint },
  { title: "Recognise people with your camera", detail: "After registering a face, open Use my camera, press “Start my camera” and allow access. A registered person gets a lime name tag (AI match) and appears under “In view now”; others show as Unknown. No camera set-up is needed. HTTPS or localhost is required.", to: "/camera", role: "operator", icon: Camera },
];


export default function Guide() {
  const { user, authRequired, can } = useAuth();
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
      <PageHeader
        eyebrow="Help & practice"
        title="RTVIS usage guide"
        description="A practical map of the application and safe demo exercises. Synthetic demo records are labelled; AI matches are advisory and always need human verification."
        actions={authRequired ? <Badge tone={user?.is_demo ? "warn" : "signal"}>{user?.is_demo ? "DEMO SESSION" : `Signed in · ${user?.role}`}</Badge> : undefined}
      />

      <div className="grid gap-4 xl:grid-cols-[1.3fr_0.7fr]">
        <Card className="p-5">
          <div className="flex items-start gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-signal-950 text-signal-300"><BookOpen className="size-5" /></span>
            <div>
              <h2 className="text-[16px] font-semibold text-ink-50">How to use RTVIS</h2>
              <p className="mt-2 text-[13px] leading-relaxed text-ink-300">RTVIS looks at camera feeds or videos you upload and points out people, objects and possible weapons. It can suggest who a person is, but only for people whose face was registered with their consent. Everything it shows is a suggestion that a person must check.</p>
              <ol className="mt-3 list-decimal space-y-1 pl-5 text-[13px] leading-relaxed text-ink-300">
                <li><span className="text-ink-100">See it work:</span> Start here › “Watch the demo” (scripted DEMO camera, including a DEMO weapon prop).</li>
                <li><span className="text-ink-100">Use your own media:</span> Analyse video / photo. Upload a video or photo, or use the bundled samples.</li>
                <li><span className="text-ink-100">Teach it a face:</span> People & faces › “Register a face (guided)”, then test with a different photo.</li>
                <li><span className="text-ink-100">Review:</span> Sightings & alerts. Confirm or reject each AI suggestion; weapon-class alerts have their own tab.</li>
                <li><span className="text-ink-100">Follow up:</span> Search & trace a person, or create a PDF/CSV report.</li>
              </ol>
            </div>
          </div>
        </Card>
        <Notice tone="warn" title="Important: AI is advisory">
          Do not make attendance, access, disciplinary or other consequential decisions from an unreviewed AI match. Synthetic DEMO records are not inference results. Use only authorized sources and people who have been properly notified.
        </Notice>
      </div>

      <section className="mt-8" aria-labelledby="weapon-title">
        <Card>
          <CardHeader title="Weapon-class detection: what it can and cannot do" subtitle="Detects knives, handguns, rifles/shotguns, swords and some other object classes. Settings › Processing chooses which classes raise alerts." />
          <div className="grid gap-4 px-5 pb-5 md:grid-cols-2">
            <ul className="list-disc space-y-1.5 pl-5 text-[12.5px] leading-relaxed text-ink-300">
              <li>An alert means the model saw an object of that class in at least two analysed frames. It says nothing about any person and is never linked to one.</li>
              <li>Measured on Open Images V7 validation photos at the default settings (confidence 0.25, 640 px), it raised an alert on 66% of knife photos, 77% of handgun photos and 70% of rifle photos, but only 17% of sword photos. These are close-ups; CCTV footage will usually do worse.</li>
              <li>Objects smaller than about 1% of the picture were not found (0 of 103). Partly hidden, dark or blurred objects are often missed.</li>
              <li>No false alerts occurred on 600 photos with no weapon labelled, but kitchen tools, phones or toys can still be mistaken for weapons.</li>
            </ul>
            <ul className="list-disc space-y-1.5 pl-5 text-[12.5px] leading-relaxed text-ink-300">
              <li>Always look at the evidence picture and mark each alert “Confirm weapon present” or “False alarm”.</li>
              <li>The DEMO camera’s knife/handgun prop is scripted. It shows the alert workflow and is not a test of the model.</li>
              <li>If the Open Images weights are missing, RTVIS falls back to the standard model, which covers only knife, scissors and baseball bat. Settings › System shows which model is in use.</li>
              <li>Licence: the YOLOv8 Open Images V7 weights are AGPL-3.0 (Ultralytics). Check the licence before any commercial use.</li>
            </ul>
          </div>
        </Card>
      </section>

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

      {authRequired && (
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
      )}

      <section className="mt-8" aria-labelledby="demo-checklist-title">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
          <div><h2 id="demo-checklist-title" className="text-[17px] font-semibold text-ink-50">Try it: guided demo checklist</h2><p className="mt-1 text-[12.5px] text-ink-400">Start with the role you have, and use the navbar to switch demo roles without signing in again.</p></div>
          {user?.is_demo && <Badge tone="warn">Your current role: {user.role}</Badge>}
        </div>
        {can("admin") && (
          <Card className="mb-3 flex flex-wrap items-center justify-between gap-3 p-4">
            <div><p className="text-[13px] font-medium text-ink-100">Load labelled synthetic history</p><p className="mt-1 text-[12px] text-ink-400">Creates DEMO-CAM-01..03, labelled DEMO sightings and a few DEMO weapon-class alerts for practising review. Does not load AI models or run inference.</p></div>
            <Button size="sm" variant="outline" loading={seeding} onClick={() => void loadSyntheticHistory()}>Load demo data</Button>
            {seedMessage && <p role="status" className="w-full text-[12px] text-signal-300">{seedMessage}</p>}
            {seedError && <p role="alert" className="w-full text-[12px] text-fault-300">{seedError}</p>}
          </Card>
        )}
        {user?.is_demo && user.role === "viewer" && <Notice className="mb-3" tone="info">Switch to Admin to load synthetic history, or Operator to start cameras and review sightings. Viewer remains read-only.</Notice>}
        <div className="grid gap-3 md:grid-cols-2">
          {TASKS.filter((task) => authRequired || task.title !== "Switch to Viewer").map((task, i) => {
            const Icon = task.icon;
            const allowed = can(task.role);
            return (
              <Card key={task.title} className="flex gap-3 p-4">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-ink-800 font-mono text-[12px] text-signal-300">{String(i + 1).padStart(2, "0")}</span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2"><h3 className="text-[13px] font-medium text-ink-100">{task.title}</h3>{authRequired && <Badge tone={allowed ? "signal" : "muted"}>{task.role}+ role</Badge>}</div>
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
        <span>DEMO-CAM-01 uses the clearly labelled scripted generator. To see real YOLOv8/ByteTrack/InsightFace and weapon-model inference, analyse a sample or your own video on Analyse video / photo. Each upload becomes a VID- camera processed by the actual pipeline. Administrators can also load the fictional sample environment with <code>scripts/setup_sample_env.py</code> (SAMPLE-WALK).</span>
      </Notice>

      <div className="mt-8 flex flex-wrap gap-2">
        <LinkButton to="/" variant="primary" icon={<ClipboardCheck className="size-4" />}>Back to Start here</LinkButton>
        <LinkButton to="/dashboard" variant="outline" icon={<ClipboardCheck className="size-4" />}>Dashboard</LinkButton>
        <LinkButton to="/live" variant="outline" icon={<Play className="size-4" />}>Live monitoring</LinkButton>
        <LinkButton to="/reports" variant="outline" icon={<FileText className="size-4" />}>Reports</LinkButton>
        <LinkButton to="/settings" variant="outline" icon={<CircleHelp className="size-4" />}>Settings</LinkButton>
      </div>
    </div>
  );
}
