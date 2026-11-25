import { ArrowLeft, ArrowRight, BookOpen, Check, CircleHelp } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { Role } from "../lib/types";
import { Button, Modal } from "./ui";

const TOUR = [
  {
    title: "What RTVIS does",
    body: "RTVIS processes authorized live streams or recorded video. YOLOv8 detects people and objects, ByteTrack follows tracks across frames, and InsightFace compares faces only with people who have been enrolled with the required notice and authorization.",
    link: "/",
    linkLabel: "Open the dashboard",
  },
  {
    title: "AI output is advisory",
    body: "An AI match is not a verified identity or a decision. Open each sighting's evidence, inspect it, then mark it human verified or reject it. Low-confidence or unenrolled faces appear as Unknown. Demo-generator history is labelled DEMO and is never model output.",
    link: "/sightings",
    linkLabel: "Review sighting history",
  },
  {
    title: "Monitor cameras",
    body: "Live monitoring shows active streams, detections, tracks, match confidence and recent events. Operators can start or stop an existing camera; administrators add camera sources or upload sample video. A DEMO source is scripted synthetic output, distinct from real model processing.",
    link: "/live",
    linkLabel: "Open live monitoring",
  },
  {
    title: "Search, trace and report",
    body: "Search & trace finds sightings by roll number, name, camera and date. Open a result to view its individual profile and movement history. Reports save a filtered snapshot and can be downloaded as PDF or CSV. Exports are audited.",
    link: "/trace?mode=roll_number&term=SYN-A001&go=1",
    linkLabel: "Try searching SYN-A001",
  },
  {
    title: "People and cameras",
    body: "The people registry contains authorized, enrolled individuals; consent and notice are recorded before face enrollment. Camera management stores source details and uploaded videos. Only administrators can register people, enroll faces, or create and configure cameras.",
    link: "/people",
    linkLabel: "Browse the people registry",
  },
  {
    title: "Your role and the full guide",
    body: "Viewer is read-only; Operator can run cameras and review sightings or create reports; Admin can manage cameras, people, system settings and demo data. Demo sessions cannot create, change, delete or reset user accounts. Open the guide for a page-by-page walkthrough, safe demo exercises and test commands.",
    link: "/guide",
    linkLabel: "Open the complete usage guide",
  },
] as const;

function tourKey(username: string, role: Role) {
  return `rtvis.welcome-tour.v1:${username}:${role}`;
}

export function WelcomeTour({ username, role, forceOpen, onForceClose }: { username: string; role: Role; forceOpen: boolean; onForceClose: () => void }) {
  const key = tourKey(username, role);
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (forceOpen) {
      setStep(0);
      setOpen(true);
      return;
    }
    if (!localStorage.getItem(key)) {
      setStep(0);
      setOpen(true);
    }
  }, [forceOpen, key]);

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
