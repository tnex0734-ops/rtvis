import { ArrowLeft, ArrowRight, BookOpen, Check, CircleHelp } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { Role } from "../lib/types";
import { Button, Modal } from "./ui";

const TOUR = [
  {
    title: "Welcome to RTVIS",
    body: "RTVIS watches camera feeds, or videos you upload, and points out people, objects and possible weapons. It can suggest who someone is, but only for people whose face was registered with their consent. Everything it shows is a suggestion that a person must check.",
    link: "/",
    linkLabel: "Open Start here",
  },
  {
    title: "The quickest way to see it work",
    body: "On Start here, press “Watch the demo”. A scripted DEMO camera shows people walking past, and about 6 seconds into each loop a DEMO knife/handgun prop appears so you can see a weapon-class alert. Demo data is always badged DEMO and is not model output.",
    link: "/",
    linkLabel: "Go to Start here",
  },
  {
    title: "Use your own video or photo",
    body: "Analyse video / photo lets an Admin upload a video (or try a bundled sample). The real models process it with a progress bar and a results summary. Operators can check a single photo instantly; photos are not stored.",
    link: "/analyze",
    linkLabel: "Analyse a video or photo",
  },
  {
    title: "Register a face",
    body: "People & faces › “Register a face (guided)” takes three steps: name and consent, face photos (upload or take one with your webcam), then a quality check. Then open “Use my camera”: registered people get a name tag when the camera sees them. Fictional sample faces are provided for practice.",
    link: "/people?register=1",
    linkLabel: "Register a face",
  },
  {
    title: "Review every suggestion",
    body: "AI suggestions are not facts. Sightings & alerts lists every face match and weapon-class alert with an evidence picture. Mark each one verified or rejected (“Confirm weapon present” / “False alarm”). A red bar at the top appears when weapon-class alerts are waiting.",
    link: "/sightings?tab=weapons",
    linkLabel: "Open the review list",
  },
  {
    title: "Search, report and your role",
    body: "Search & trace follows a registered person across cameras; Reports export PDF or CSV. Viewer is read-only, Operator runs cameras and reviews, and Admin uploads video, registers faces and changes settings. In a demo session, change “Viewing as” in the top bar to try each role. Each page also has a “How this page works” panel.",
    link: "/guide",
    linkLabel: "Open the full guide",
  },
] as const;

function tourKey(username: string, role: Role) {
  return `rtvis.welcome-tour.v2:${username}:${role}`;
}

export function WelcomeTour({
  username,
  role,
  autoOpen = true,
  forceOpen,
  onForceClose,
}: {
  username: string;
  role: Role;
  autoOpen?: boolean;
  forceOpen: boolean;
  onForceClose: () => void;
}) {
  const key = tourKey(username, role);
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (forceOpen) {
      setStep(0);
      setOpen(true);
      return;
    }
    if (autoOpen && !localStorage.getItem(key)) {
      setStep(0);
      setOpen(true);
    }
  }, [autoOpen, forceOpen, key]);

  const close = () => {
    localStorage.setItem(key, "seen");
    setOpen(false);
    onForceClose();
  };
  const item = TOUR[step];

  return (
    <Modal
      open={open}
      onClose={close}
      title={item.title}
      description={`RTVIS quick tour · ${step + 1} of ${TOUR.length}`}
      footer={
        <div className="flex w-full items-center justify-between gap-3">
          <div className="flex gap-1" aria-label={`Step ${step + 1} of ${TOUR.length}`}>
            {TOUR.map((_, i) => <span key={i} className={`mt-1 size-1.5 rounded-full ${i === step ? "bg-signal-400" : "bg-ink-600"}`} />)}
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="ghost" onClick={close}>Skip tour</Button>
            {step > 0 && <Button size="sm" variant="outline" icon={<ArrowLeft className="size-3.5" />} onClick={() => setStep((s) => s - 1)}>Back</Button>}
            {step < TOUR.length - 1 ? (
              <Button size="sm" variant="primary" icon={<ArrowRight className="size-3.5" />} onClick={() => setStep((s) => s + 1)}>Next</Button>
            ) : (
              <Button size="sm" variant="primary" icon={<Check className="size-3.5" />} onClick={close}>Finish</Button>
            )}
          </div>
        </div>
      }
    >
      <div className="space-y-4">
        <p className="text-[13.5px] leading-relaxed text-ink-200">{item.body}</p>
        <div className="flex flex-wrap gap-2">
          <Link to={item.link} onClick={close} className="inline-flex h-8 items-center gap-2 rounded-md border border-signal-700 bg-signal-950 px-3 text-[12.5px] font-medium text-signal-200 hover:bg-signal-900">
            <BookOpen className="size-3.5" />{item.linkLabel}
          </Link>
          {step === TOUR.length - 1 && <Link to="/guide" onClick={close} className="inline-flex h-8 items-center gap-2 rounded-md px-3 text-[12.5px] text-ink-300 hover:bg-ink-700"><CircleHelp className="size-3.5" />Read guide</Link>}
        </div>
      </div>
    </Modal>
  );
}
