import clsx from "clsx";
import { Camera as CameraIcon, Check, ImagePlus, ScanFace, UserPlus, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { ApiError, api, errorMessage, fetchFile } from "../lib/api";
import { fmt } from "../lib/format";
import type { EnrollmentResponse, Page, Person } from "../lib/types";
import { Badge, Button, Checkbox, Field, Input, LinkButton, Modal, Mono, Notice } from "./ui";
import { WebcamCapture } from "./WebcamCapture";

/**
 * Guided, three-step face registration:
 *   1. who the person is + notice/consent (creates an Authorized registry record),
 *   2. face photos (own files or the fictional sample faces),
 *   3. per-photo quality results and what to try next.
 * It uses the same endpoints as the People and Profile pages, so all server-side
 * rules (consent required, quality gate, admin only, audit log) still apply.
 */

type Step = 1 | 2 | 3;

interface Details {
  full_name: string;
  roll_number: string;
  department: string;
  notice_provided: boolean;
  consent_reference: string;
}

const EMPTY: Details = { full_name: "", roll_number: "", department: "", notice_provided: false, consent_reference: "" };

const SAMPLES: Record<"a" | "b", { details: Details; photo: string; label: string }> = {
  a: {
    label: "Sample Person A",
    photo: "person-a",
    details: { full_name: "Synthetic Person A", roll_number: "SYN-A001", department: "Demo samples", notice_provided: true, consent_reference: "SAMPLE-FICTIONAL-PERSON" },
  },
  b: {
    label: "Sample Person B",
    photo: "person-b",
    details: { full_name: "Synthetic Person B", roll_number: "SYN-B001", department: "Demo samples", notice_provided: true, consent_reference: "SAMPLE-FICTIONAL-PERSON" },
  },
};

const IMAGE_TYPES = /^image\/(jpeg|png|webp|bmp)$/;

function StepIndicator({ step }: { step: Step }) {
  const steps = ["Who is it?", "Face photos", "Result"];
  return (
    <ol className="mb-5 flex items-center gap-2" aria-label="Registration steps">
      {steps.map((label, i) => {
        const n = (i + 1) as Step;
        const done = n < step;
        const current = n === step;
        return (
          <li key={label} className="flex flex-1 items-center gap-2" aria-current={current ? "step" : undefined}>
            <span
              className={clsx(
                "flex size-6 shrink-0 items-center justify-center rounded-full text-[12px] font-semibold",
                done ? "bg-signal-500 text-ink-950" : current ? "bg-signal-400/20 text-signal-300 ring-1 ring-signal-400" : "bg-ink-700 text-ink-300",
              )}
            >
              {done ? <Check className="size-3.5" /> : n}
            </span>
            <span className={clsx("text-[12.5px]", current ? "font-semibold text-ink-50" : "text-ink-400")}>{label}</span>
            {i < steps.length - 1 && <span className="h-px flex-1 bg-ink-700" aria-hidden />}
          </li>
        );
      })}
    </ol>
  );
}

function canEnroll(p: Person) {
  return p.authorization_status === "authorized" && p.is_active && !p.is_synthetic;
}

export function RegisterFaceWizard({ open, onClose, onRegistered }: { open: boolean; onClose: () => void; onRegistered?: (person: Person) => void }) {
  const [step, setStep] = useState<Step>(1);
  const [details, setDetails] = useState<Details>(EMPTY);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [existing, setExisting] = useState<Person | null>(null);
  const [person, setPerson] = useState<Person | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [sampleKey, setSampleKey] = useState<"a" | "b" | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<EnrollmentResponse | null>(null);
  const [webcam, setWebcam] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setStep(1);
    setDetails(EMPTY);
    setErrors({});
    setFormError(null);
    setExisting(null);
    setPerson(null);
    setFiles([]);
    setSampleKey(null);
    setResult(null);
    setWebcam(false);
  }, [open]);

  const previews = useMemo(() => files.map((f) => ({ name: f.name, url: URL.createObjectURL(f) })), [files]);
  useEffect(() => () => previews.forEach((p) => URL.revokeObjectURL(p.url)), [previews]);

  const set = <K extends keyof Details>(key: K, value: Details[K]) => setDetails((d) => ({ ...d, [key]: value }));

  const fillSample = (key: "a" | "b") => {
    setDetails(SAMPLES[key].details);
    setSampleKey(key);
    setErrors({});
    setFormError(null);
    setExisting(null);
  };

  const validate = (d: Details) => {
    const found: Record<string, string> = {};
    if (d.full_name.trim().length < 2) found.full_name = "Enter the person's full name.";
    if (!/^[A-Za-z0-9][A-Za-z0-9/_.-]{0,63}$/.test(d.roll_number.trim())) found.roll_number = "Use letters, digits, '/', '_', '.' or '-' (max 64).";
    if (!d.notice_provided) found.notice_provided = "Tick this to confirm the person was told about face recognition.";
    if (!d.consent_reference.trim()) found.consent_reference = "Record where the consent is kept (form number, ticket, policy).";
    return found;
  };

  const loadSamplePhoto = async (key: "a" | "b") => {
    try {
      const file = await fetchFile(`/api/analyze/samples/${SAMPLES[key].photo}/file`, `${SAMPLES[key].photo}.jpg`);
      setFiles([file]);
    } catch (error) {
      toast.error(`Sample photo could not be loaded: ${errorMessage(error)}`);
    }
  };

  const goToPhotos = async (p: Person) => {
    setPerson(p);
    setStep(2);
    if (sampleKey && !files.length) await loadSamplePhoto(sampleKey);
  };

  const submitDetails = async (event: FormEvent) => {
    event.preventDefault();
    const found = validate(details);
    setErrors(found);
    setFormError(null);
    setExisting(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    const roll = details.roll_number.trim().toUpperCase();
    try {
      const created = await api.post<Person>("/api/people", {
        full_name: details.full_name.trim(),
        roll_number: roll,
        department: details.department.trim() || null,
        email: null,
        notes: null,
        authorization_status: "authorized",
        notice_provided: true,
        consent_reference: details.consent_reference.trim(),
      });
      toast.success(`${created.full_name} added to the registry.`);
      onRegistered?.(created);
      await goToPhotos(created);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        // Already registered: offer to continue with that record instead of failing.
        try {
          const page = await api.get<Page<Person>>("/api/people", { q: roll, page: 1, page_size: 5 });
          const match = page.items.find((p) => p.roll_number.toUpperCase() === roll) ?? null;
          setExisting(match);
        } catch {
          /* ignore: the message below still explains the problem */
        }
        setErrors({ roll_number: "This roll number is already registered." });
      } else if (error instanceof ApiError) {
        setFormError(error.detail);
      } else setFormError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const pick = (list: FileList | null) => {
    if (!list) return;
    const next = Array.from(list).filter((f) => IMAGE_TYPES.test(f.type));
    if (next.length !== list.length) toast.warning("Only JPEG, PNG, WebP or BMP images are accepted.");
    setFiles(next.slice(0, 10));
  };

  const enroll = async () => {
    if (!person || !files.length) return;
    setBusy(true);
    setWebcam(false);
    try {
      const form = new FormData();
      files.forEach((f) => form.append("files", f));
      const response = await api.upload<EnrollmentResponse>(`/api/people/${person.id}/enroll`, form);
      // Re-read the record: it tells us how many active face templates exist in total
      // (photos enrolled earlier still count when every new photo was a duplicate).
      let updated = person;
      try {
        updated = await api.get<Person>(`/api/people/${person.id}`);
      } catch {
        /* keep the previous record; the result list below is still accurate */
      }
      setPerson(updated);
      setResult(response);
      setStep(3);
      onRegistered?.(updated);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const accepted = result?.accepted ?? 0;
  const templates = person?.enrollment_count ?? 0;
  const duplicatesOnly = !!result && accepted === 0 && result.results.length > 0 && result.results.every((r) => /already enrolled/i.test(r.reason ?? ""));
  // The person can be recognised if they now have at least one active face template.
  const recognisable = accepted > 0 || templates > 0;

  return (
    <Modal
      open={open}
      onClose={onClose}
      wide
      title="Register a face"
      description="Three short steps. Only people who were told about face recognition, and agreed, may be registered."
    >
      <div data-testid="register-face-wizard">
        <StepIndicator step={step} />

        {step === 1 && (
          <form onSubmit={submitDetails} noValidate className="space-y-4">
            <Notice tone="info" title="Just trying it out?">
              <span className="block">Fill the form with a fictional, AI-generated sample person. Their photo is added for you in step 2.</span>
              <span className="mt-2 flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => fillSample("a")} icon={<UserPlus className="size-3.5" />}>
                  Use sample Person A
                </Button>
                <Button size="sm" variant="outline" onClick={() => fillSample("b")} icon={<UserPlus className="size-3.5" />}>
                  Use sample Person B
                </Button>
              </span>
            </Notice>
            {formError && <Notice tone="fault">{formError}</Notice>}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Full name" required htmlFor="rw-name" error={errors.full_name}>
                <Input id="rw-name" value={details.full_name} maxLength={160} onChange={(e) => set("full_name", e.target.value)} />
              </Field>
              <Field label="Roll number / ID" required htmlFor="rw-roll" error={errors.roll_number} hint="Must be unique, e.g. a student or staff number.">
                <Input id="rw-roll" className="font-mono" value={details.roll_number} maxLength={64} onChange={(e) => set("roll_number", e.target.value.toUpperCase())} />
              </Field>
              <Field label="Department (optional)" htmlFor="rw-dept">
                <Input id="rw-dept" value={details.department} maxLength={120} onChange={(e) => set("department", e.target.value)} />
              </Field>
              <Field label="Consent reference" required htmlFor="rw-consent" error={errors.consent_reference} hint="Where the signed consent is kept, e.g. form ID or ticket number.">
                <Input id="rw-consent" value={details.consent_reference} maxLength={255} onChange={(e) => set("consent_reference", e.target.value)} />
              </Field>
            </div>
            <div>
              <Checkbox checked={details.notice_provided} onChange={(v) => set("notice_provided", v)} label="This person was told how face recognition works, how long data is kept and their rights, and agreed to be registered." />
              {errors.notice_provided && <p className="mt-1 text-[12px] text-fault-300">{errors.notice_provided}</p>}
            </div>
            {existing && (
              <Notice tone="warn" title={`${existing.full_name} (${existing.roll_number}) is already registered`}>
                {canEnroll(existing) ? (
                  <>
                    You can add face photos to the existing record instead.
                    <span className="mt-2 flex flex-wrap gap-2">
                      <Button size="sm" variant="primary" onClick={() => void goToPhotos(existing)}>
                        Add photos to this person
                      </Button>
                      <LinkButton size="sm" variant="ghost" to={`/people/${existing.id}`}>
                        Open profile
                      </LinkButton>
                    </span>
                  </>
                ) : (
                  <>
                    That record cannot receive face photos right now (it is {existing.is_synthetic ? "a DEMO record" : existing.is_active ? existing.authorization_status : "inactive"}). Use a different roll number or <Link className="underline" to={`/people/${existing.id}`}>open the profile</Link>.
                  </>
                )}
              </Notice>
            )}
            <p className="text-[12px] text-ink-400">The record is saved as Authorized with your consent reference. You can revoke it later; revoking stops matching immediately.</p>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={onClose} disabled={busy}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" loading={busy}>
                Save and continue
              </Button>
            </div>
          </form>
        )}

        {step === 2 && person && (
          <div className="space-y-4">
            <p className="text-[13.5px] text-ink-200">
              Add 1–10 clear photos of <span className="font-semibold text-ink-50">{person.full_name}</span> <Mono className="text-ink-400">{person.roll_number}</Mono>. Each photo is checked for quality; only a numeric face template is kept, never the photo itself.
            </p>
            <ul className="grid gap-2 text-[12.5px] text-ink-300 sm:grid-cols-3">
              <li className="rounded-md border border-ink-700 bg-ink-850 px-3 py-2">One face per photo, looking roughly at the camera.</li>
              <li className="rounded-md border border-ink-700 bg-ink-850 px-3 py-2">Face at least about 80 pixels wide, sharp and evenly lit.</li>
              <li className="rounded-md border border-ink-700 bg-ink-850 px-3 py-2">2–3 photos in different lighting improve matching.</li>
            </ul>
            <input ref={input} type="file" accept="image/jpeg,image/png,image/webp,image/bmp" multiple hidden onChange={(e) => pick(e.target.files)} />
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" icon={<ImagePlus className="size-4" />} onClick={() => input.current?.click()}>
                Choose photos
              </Button>
              {!webcam && (
                <Button variant="outline" icon={<CameraIcon className="size-4" />} onClick={() => setWebcam(true)}>
                  Take a photo with my camera
                </Button>
              )}
              <Button size="sm" variant="ghost" onClick={() => void loadSamplePhoto("a")}>
                Use sample photo of Person A
              </Button>
              <Button size="sm" variant="ghost" onClick={() => void loadSamplePhoto("b")}>
                Use sample photo of Person B
              </Button>
            </div>
            {webcam && (
              <WebcamCapture
                disabled={files.length >= 10}
                captureLabel={files.length >= 10 ? "10 photos is the maximum" : "Take photo"}
                onCapture={(file) => setFiles((list) => [...list, file].slice(0, 10))}
                onClose={() => setWebcam(false)}
              />
            )}
            {previews.length > 0 ? (
              <ul className="flex flex-wrap gap-3" aria-label="Selected photos">
                {previews.map((p, i) => (
                  <li key={p.url} className="relative">
                    <img src={p.url} alt={`Selected photo ${p.name}`} className="h-24 w-24 rounded-md border border-ink-600 object-cover" />
                    <button
                      type="button"
                      aria-label={`Remove ${p.name}`}
                      onClick={() => setFiles((list) => list.filter((_, j) => j !== i))}
                      className="absolute -top-2 -right-2 flex size-6 items-center justify-center rounded-full border border-ink-600 bg-ink-850 text-ink-200 hover:bg-ink-700"
                    >
                      <X className="size-3.5" />
                    </button>
                    <p className="mt-1 w-24 truncate font-mono text-[10.5px] text-ink-400" title={p.name}>
                      {p.name}
                    </p>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="rounded-md border border-dashed border-ink-600 px-4 py-6 text-center text-[13px] text-ink-400">No photos selected yet.</p>
            )}
            <div className="flex justify-between gap-2">
              <Button variant="ghost" onClick={onClose} disabled={busy}>
                Finish later
              </Button>
              <Button variant="primary" loading={busy} disabled={!files.length} onClick={() => void enroll()} icon={<ScanFace className="size-4" />}>
                Register {files.length ? `${files.length} photo${files.length > 1 ? "s" : ""}` : "face"}
              </Button>
            </div>
            <p className="text-[12px] text-ink-400">“Finish later” keeps the record; add photos any time from the person’s profile.</p>
          </div>
        )}

        {step === 3 && person && result && (
          <div className="space-y-4">
            {accepted > 0 ? (
              <Notice tone="signal" title={`${person.full_name} is registered`}>
                {accepted} photo{accepted > 1 ? "s were" : " was"} accepted{result.rejected ? ` and ${result.rejected} rejected` : ""}. Cameras and uploaded videos can now suggest this person when their face is seen. Every match is a suggestion that a person should check.
              </Notice>
            ) : recognisable ? (
              <Notice tone="signal" title={`${person.full_name} is already registered`}>
                {duplicatesOnly ? "This photo was registered before, so nothing new was added." : "No new photo was accepted."} {person.full_name} already has {templates} stored face template{templates === 1 ? "" : "s"}, so cameras and uploaded videos can already suggest this person.
              </Notice>
            ) : (
              <Notice tone="fault" title="No photo was accepted">
                The record was saved, but without an accepted photo this person will always appear as Unknown. Try clearer, front-facing photos.
              </Notice>
            )}
            <ul className="space-y-1.5" aria-label="Photo check results">
              {result.results.map((r, i) => (
                <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-ink-700 bg-ink-850 px-3 py-2 text-[12.5px]">
                  <Badge tone={r.accepted ? "signal" : "fault"}>{r.accepted ? "Accepted" : "Rejected"}</Badge>
                  <Mono className="text-ink-100">{r.filename}</Mono>
                  {r.reason && <span className="text-fault-300">{r.reason}</span>}
                  {r.accepted && (
                    <span className="tabular ml-auto font-mono text-[11.5px] text-ink-300">
                      quality {fmt.score(r.quality_score)} · face {r.face_width ? `${Math.round(r.face_width)}px` : "—"}
                    </span>
                  )}
                </li>
              ))}
            </ul>
            <div>
              <p className="mb-2 text-[12px] font-medium tracking-wide text-ink-400 uppercase">What next</p>
              <div className="flex flex-wrap gap-2">
                {recognisable && (
                  <LinkButton size="sm" variant="primary" to="/analyze?tab=photo">
                    Test with a different photo
                  </LinkButton>
                )}
                {recognisable && (
                  <LinkButton size="sm" variant="outline" to="/analyze">
                    Analyse the walkthrough video
                  </LinkButton>
                )}
                {accepted === 0 && (
                  <Button size="sm" variant={recognisable ? "ghost" : "primary"} onClick={() => { setFiles([]); setStep(2); }}>
                    {recognisable ? "Add different photos" : "Try other photos"}
                  </Button>
                )}
                <LinkButton size="sm" variant="ghost" to={`/people/${person.id}`}>
                  Open profile
                </LinkButton>
                <Button size="sm" variant="ghost" onClick={() => { setStep(1); setDetails(EMPTY); setPerson(null); setFiles([]); setSampleKey(null); setResult(null); }}>
                  Register someone else
                </Button>
              </div>
              {recognisable && sampleKey === "a" && <p className="mt-2 text-[12px] text-ink-400">Tip: on the Photo tab choose “Different photo of Person A”. It should be recognised; “Unregistered person C” should stay Unknown.</p>}
            </div>
            <div className="flex justify-end">
              <Button variant="secondary" onClick={onClose}>
                Close
              </Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
