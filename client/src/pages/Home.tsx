import clsx from "clsx";
import {
  ArrowRight,
  BookOpen,
  Camera as CameraIcon,
  CircleHelp,
  Cpu,
  FileText,
  Film,
  Image as ImageIcon,
  MonitorPlay,
  ScanFace,
  Search,
  ShieldAlert,
  UserPlus,
  Users,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { useSystem } from "../components/Layout";
import { Badge, Button, Card, LinkButton, Notice } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAsync } from "../lib/hooks";
import type { Camera, Page, Person, Role, WeaponSummary } from "../lib/types";

const ROLE_TEXT: Record<Role, string> = {
  viewer: "Viewer: you can look at everything, but cannot start cameras, review alerts or change data.",
  operator: "Operator: you can start and stop cameras, check photos, review alerts and make reports.",
  admin: "Admin: you can do everything, including uploading videos, registering faces and changing settings.",
};

const PIPELINE: { title: string; body: string; icon: typeof Film }[] = [
  { title: "Video comes in", body: "A camera, an uploaded video file, or the scripted DEMO camera.", icon: Film },
  { title: "People and objects are found", body: "YOLOv8 draws a box around each person and object and follows it from frame to frame.", icon: Users },
  { title: "Registered faces are recognised", body: "InsightFace compares faces only with people an admin has registered with consent. Everyone else is “Unknown”.", icon: ScanFace },
  { title: "Possible weapons are flagged", body: "A separate model looks for knives, guns and similar objects. Red box, alert, and it must be checked by a person.", icon: ShieldAlert },
  { title: "You review and report", body: "Open the evidence, confirm or reject each result, then search history or download a PDF report.", icon: FileText },
];

function RoleNeeded({ role, have }: { role: Role; have: boolean }) {
  return have ? (
    <Badge tone="signal">You can do this</Badge>
  ) : (
    <Badge tone="warn" title="Switch role in the top bar (demo session) or ask an administrator">
      Needs {role === "admin" ? "Admin" : "Operator"} role
    </Badge>
  );
}

function TaskCard({
  icon: Icon,
  title,
  body,
  role,
  have,
  showRole = true,
  action,
  footer,
  testId,
}: {
  icon: typeof Film;
  title: string;
  body: ReactNode;
  role: Role;
  have: boolean;
  showRole?: boolean;
  action: ReactNode;
  footer?: ReactNode;
  testId: string;
}) {
  return (
    <Card className="flex flex-col p-5" data-testid={testId}>
      <div className="flex items-start justify-between gap-3">
        <span className="flex size-10 items-center justify-center rounded-lg bg-signal-400/10 text-signal-300">
          <Icon className="size-5" aria-hidden />
        </span>
        {showRole && <RoleNeeded role={role} have={have} />}
      </div>
      <h2 className="mt-4 text-[16px] font-semibold text-ink-50">{title}</h2>
      <div className="mt-1.5 flex-1 text-[13.5px] leading-relaxed text-ink-300">{body}</div>
      {footer && <div className="mt-3 text-[12.5px] text-ink-400">{footer}</div>}
      <div className="mt-4 flex flex-wrap gap-2">{action}</div>
    </Card>
  );
}

function ModelChip({ label, state, ok }: { label: string; state: string; ok: boolean }) {
  return (
    <span className="flex items-center gap-2 text-[12.5px]">
      <span className={clsx("size-2 rounded-full", ok ? "bg-signal-400" : "bg-warn-400")} aria-hidden />
      <span className="text-ink-200">{label}</span>
      <span className="text-ink-400">{state}</span>
    </span>
  );
}

export default function Home() {
  const { user, authRequired, can } = useAuth();
  const { status, refresh } = useSystem();
  const navigate = useNavigate();
  const [starting, setStarting] = useState(false);
  const cameras = useAsync((signal) => api.get<Camera[]>("/api/cameras", undefined, signal), [], 15000);
  const weapons = useAsync((signal) => api.get<WeaponSummary>("/api/events/weapon-summary", undefined, signal), [], 15000);
  const people = useAsync((signal) => api.get<Page<Person>>("/api/people", { page: 1, page_size: 1 }, signal), []);

  const demoCamera = (cameras.data ?? []).find((c) => c.is_demo);
  const running = (cameras.data ?? []).filter((c) => c.runtime.running);
  const role = user?.role ?? "viewer";
  const unreviewed = weapons.data?.unreviewed ?? 0;
  const vision = status?.vision;

  const startDemo = async () => {
    setStarting(true);
    try {
      let camera = demoCamera;
      if (!camera) {
        if (!can("admin")) {
          toast.error("No demo data is loaded yet. An admin needs to load it first (switch role to Admin in a demo session).");
          return;
        }
        await api.post("/api/system/demo/seed");
        const list = await api.get<Camera[]>("/api/cameras");
        camera = list.find((c) => c.is_demo);
        if (!camera) throw new Error("Demo data loaded but no demo camera was found.");
        toast.success("Demo data loaded: fictional people, demo cameras and example history.");
      }
      if (!camera.runtime.running) {
        await api.post(`/api/cameras/${camera.id}/start`);
        toast.success(`${camera.name} started. Boxes appear within a few seconds; the DEMO knife/handgun prop appears about 6 seconds in.`);
      }
      await refresh();
      navigate(`/live?camera=${camera.id}`);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setStarting(false);
    }
  };

  return (
    <div>
      <header className="mb-6">
        <div className="mb-1 font-mono text-[11px] tracking-[0.18em] text-signal-400 uppercase">Start here</div>
        <h1 className="text-2xl font-semibold text-ink-50">
          {authRequired && user?.display_name ? `Hello, ${user.display_name}. ` : ""}What would you like to do?
        </h1>
        <p className="mt-1 max-w-3xl text-[13.5px] text-ink-300">
          RTVIS watches video, finds people and objects, recognises faces that were registered with consent, and flags possible weapons for a person to check. Pick a task below; every page also has a “How this page works” panel.
        </p>
        {authRequired && (
          <div className="mt-3 flex flex-wrap items-center gap-2 text-[12.5px] text-ink-300">
            <Badge tone="info">Your role: {role}</Badge>
            <span>{ROLE_TEXT[role]}</span>
            {user?.is_demo && <span className="text-warn-300">Demo session: change role with “Viewing as” in the top bar.</span>}
          </div>
        )}
      </header>

      <section aria-labelledby="how-it-works" className="mb-8">
        <h2 id="how-it-works" className="mb-3 text-[13px] font-semibold tracking-wide text-ink-200 uppercase">
          How it works in 5 steps
        </h2>
        <ol className="grid gap-3 md:grid-cols-5">
          {PIPELINE.map((step, index) => (
            <li key={step.title} className="relative rounded-lg border border-ink-700 bg-ink-900 p-4">
              <div className="flex items-center gap-2">
                <span className="flex size-6 items-center justify-center rounded-full bg-ink-700 font-mono text-[12px] font-semibold text-signal-300">{index + 1}</span>
                <step.icon className="size-4 text-ink-300" aria-hidden />
              </div>
              <p className="mt-2 text-[13.5px] font-semibold text-ink-50">{step.title}</p>
              <p className="mt-1 text-[12.5px] leading-snug text-ink-300">{step.body}</p>
              {index < PIPELINE.length - 1 && (
                <ArrowRight className="absolute top-1/2 -right-3 z-10 hidden size-4 -translate-y-1/2 text-ink-500 md:block" aria-hidden />
              )}
            </li>
          ))}
        </ol>
        <p className="mt-3 text-[12.5px] text-ink-400">
          Everything the AI produces is a suggestion. A person must check the evidence before acting on it. Anything marked DEMO is scripted example data, not model output.
        </p>
      </section>

      {unreviewed > 0 && (
        <Notice tone="fault" title={`${unreviewed} weapon-class alert${unreviewed === 1 ? "" : "s"} waiting for review`} className="mb-6">
          A model reported possible weapon-class objects. Open each one, look at the evidence photo and mark it “Confirm weapon present” or “False alarm”.{" "}
          <Link to="/sightings?tab=weapons" className="font-medium text-fault-300 underline">
            Review alerts
          </Link>
        </Notice>
      )}

      <section aria-labelledby="tasks" className="mb-8">
        <h2 id="tasks" className="mb-3 text-[13px] font-semibold tracking-wide text-ink-200 uppercase">
          Things you can do
        </h2>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <TaskCard
            testId="task-demo"
            icon={MonitorPlay}
            title="1. Watch the demo"
            role="operator"
            have={can("operator")}
            showRole={authRequired}
            body="One click starts a DEMO camera with fictional people walking past. You will see boxes, names of registered demo people, and a DEMO knife or handgun prop that raises a red weapon-class alert."
            footer={
              demoCamera
                ? demoCamera.runtime.running
                  ? `${demoCamera.name} is running now.`
                  : `Demo camera ready: ${demoCamera.name}.`
                : can("admin")
                  ? "No demo data yet: the button loads it first."
                  : "No demo data yet: an admin must load it."
            }
            action={
              <>
                <Button variant="primary" loading={starting} disabled={!can("operator") && !demoCamera?.runtime.running} onClick={() => (can("operator") ? void startDemo() : demoCamera && navigate(`/live?camera=${demoCamera.id}`))} icon={<MonitorPlay className="size-4" />}>
                  {demoCamera?.runtime.running ? "Open the demo" : "Start the demo"}
                </Button>
                <LinkButton to="/guide" variant="ghost">
                  What will I see?
                </LinkButton>
              </>
            }
          />
          <TaskCard
            testId="task-video"
            icon={Film}
            title="2. Analyse a video"
            role="admin"
            have={can("admin")}
            showRole={authRequired}
            body="Upload your own video file (MP4, AVI, MOV, MKV, WEBM) or use a bundled sample. The real models process it like a camera and you get a results page: people, recognised faces, objects and possible weapons."
            footer="A 15-second sample clip with a knife, a handgun and a car is included."
            action={
              <LinkButton to="/analyze" variant="primary" icon={<Film className="size-4" />}>
                Analyse a video
              </LinkButton>
            }
          />
          <TaskCard
            testId="task-photo"
            icon={ImageIcon}
            title="3. Check a photo"
            role="operator"
            have={can("operator")}
            showRole={authRequired}
            body="Drop in one photo to see what the models find in it: possible weapons, people, objects and whether a face matches someone registered. The photo is not stored."
            action={
              <LinkButton to="/analyze?tab=photo" variant="primary" icon={<ImageIcon className="size-4" />}>
                Check a photo
              </LinkButton>
            }
          />
          <TaskCard
            testId="task-register"
            icon={UserPlus}
            title="4. Register a face"
            role="admin"
            have={can("admin")}
            showRole={authRequired}
            body="Add a person, record that they were told and agreed, then upload 1 to 5 clear face photos. After that the cameras can recognise them. Fictional sample faces are provided for practice."
            footer={people.data ? `${people.data.total} people registered so far.` : undefined}
            action={
              <>
                <LinkButton to="/people?register=1" variant="primary" icon={<UserPlus className="size-4" />}>
                  Register a face
                </LinkButton>
                <LinkButton to="/people" variant="ghost">
                  See registered people
                </LinkButton>
              </>
            }
          />
          <TaskCard
            testId="task-camera"
            icon={ScanFace}
            title="5. Recognise people with your camera"
            role="operator"
            have={can("operator")}
            showRole={authRequired}
            body="Turn on this device's webcam (or a phone camera). People whose faces are registered get a name tag on the picture; everyone else is shown as Unknown. Each recognition is saved as a sighting."
            footer="Register a face first (step 4), then face the camera in good light."
            action={
              <LinkButton to="/camera" variant="primary" icon={<ScanFace className="size-4" />}>
                Use my camera
              </LinkButton>
            }
          />
          <TaskCard
            testId="task-review"
            icon={ShieldAlert}
            title="6. Review alerts and sightings"
            role="operator"
            have={can("operator")}
            showRole={authRequired}
            body="Every AI result waits for a person to check it. Weapon-class alerts: “Confirm weapon present” or “False alarm”. Face matches: “Verified” or “Rejected”."
            footer={weapons.data ? `${unreviewed} weapon-class alert${unreviewed === 1 ? "" : "s"} not reviewed yet.` : undefined}
            action={
              <>
                <LinkButton to="/sightings?tab=weapons" variant={unreviewed > 0 ? "danger" : "primary"} icon={<ShieldAlert className="size-4" />}>
                  Review weapon alerts
                </LinkButton>
                <LinkButton to="/sightings" variant="ghost">
                  All sightings
                </LinkButton>
              </>
            }
          />
          <TaskCard
            testId="task-search"
            icon={Search}
            title="7. Search and make a report"
            role="viewer"
            have
            showRole={authRequired}
            body="Find where a registered person was seen (by name or roll number, for example SYN-A001), follow their path across cameras, and save a PDF or CSV report. Making reports needs the Operator role."
            action={
              <>
                <LinkButton to="/trace" variant="primary" icon={<Search className="size-4" />}>
                  Search
                </LinkButton>
                <LinkButton to="/reports" variant="ghost" icon={<FileText className="size-4" />}>
                  Reports
                </LinkButton>
              </>
            }
          />
        </div>
      </section>

      <section aria-labelledby="system-now" className="grid gap-4 lg:grid-cols-3">
        <Card className="p-5">
          <h2 id="system-now" className="flex items-center gap-2 text-[14px] font-semibold text-ink-50">
            <CameraIcon className="size-4 text-ink-300" aria-hidden /> Right now
          </h2>
          <ul className="mt-3 space-y-1.5 text-[13px] text-ink-300">
            <li>
              {running.length === 0 ? "No camera or video is being processed." : `${running.length} running: ${running.map((c) => c.name).join(", ")}`}
            </li>
            <li>{status?.processing_enabled === false ? "Processing is halted (kill switch). An operator can press Resume in the top bar." : "Processing is allowed."}</li>
            <li>{(cameras.data ?? []).length} cameras and videos configured.</li>
          </ul>
          <div className="mt-3 flex gap-2">
            <LinkButton to="/live" size="sm" variant="outline">
              Live monitoring
            </LinkButton>
            <LinkButton to="/dashboard" size="sm" variant="ghost">
              Dashboard
            </LinkButton>
          </div>
        </Card>
        <Card className="p-5">
          <h2 className="flex items-center gap-2 text-[14px] font-semibold text-ink-50">
            <Cpu className="size-4 text-ink-300" aria-hidden /> AI models
          </h2>
          {vision ? (
            <div className="mt-3 space-y-1.5">
              <ModelChip label="People & objects (YOLOv8n)" state={vision.detector.weights_present ? vision.detector.state.replace("_", " ") : "weights missing"} ok={vision.detector.weights_present} />
              <ModelChip label="Faces (InsightFace)" state={vision.face.weights_present ? `${vision.face.templates_loaded} face templates` : "weights missing"} ok={vision.face.weights_present} />
              {vision.weapon && (
                <ModelChip
                  label={`Weapons (${vision.weapon.model})`}
                  state={vision.weapon.reduced_coverage ? "reduced coverage" : vision.weapon.state.replace("_", " ")}
                  ok={!vision.weapon.reduced_coverage}
                />
              )}
              <p className="pt-1 text-[12px] text-ink-400">Models load on first use, so the first start can take a few seconds.</p>
            </div>
          ) : (
            <p className="mt-3 text-[13px] text-ink-400">Loading status…</p>
          )}
        </Card>
        <Card className="p-5">
          <h2 className="flex items-center gap-2 text-[14px] font-semibold text-ink-50">
            <CircleHelp className="size-4 text-ink-300" aria-hidden /> Need more help?
          </h2>
          <ul className="mt-3 space-y-1.5 text-[13px] text-ink-300">
            <li>The full guide explains every page and has a step-by-step demo script.</li>
            <li>The “Tour” button in the top bar replays the short introduction.</li>
            <li>Weapon detection finds about 6 in 10 knives and 3 in 4 handguns in test photos and misses small objects, so never rely on it alone.</li>
          </ul>
          <div className="mt-3">
            <LinkButton to="/guide" size="sm" variant="outline" icon={<BookOpen className="size-4" />}>
              Open the guide
            </LinkButton>
          </div>
        </Card>
      </section>
    </div>
  );
}
