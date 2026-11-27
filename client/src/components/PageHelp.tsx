import clsx from "clsx";
import { ChevronDown, Lightbulb } from "lucide-react";
import { useEffect, useId, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

export interface HelpStep {
  title: ReactNode;
  body?: ReactNode;
}

const storageKey = (id: string) => `rtvis.page-help.v1:${id}`;

/**
 * "How this page works" panel shown at the top of each page.
 *
 * Open by default the first time a page is visited; the open/closed choice is remembered per
 * page so experienced users are not interrupted.
 */
export function PageHelp({
  id,
  title = "How this page works",
  summary,
  steps,
  tips,
  role,
  links,
  className,
}: {
  id: string;
  title?: string;
  summary: ReactNode;
  steps?: HelpStep[];
  tips?: ReactNode[];
  role?: ReactNode;
  links?: { to: string; label: string }[];
  className?: string;
}) {
  const [open, setOpen] = useState<boolean>(() => {
    try {
      return localStorage.getItem(storageKey(id)) !== "closed";
    } catch {
      return true;
    }
  });
  const bodyId = useId();
  useEffect(() => {
    try {
      localStorage.setItem(storageKey(id), open ? "open" : "closed");
    } catch {
      /* storage unavailable (private mode) */
    }
  }, [id, open]);

  return (
    <section
      aria-label={title}
      className={clsx("mb-6 rounded-lg border border-info-400/30 bg-info-400/[0.06]", className)}
      data-testid={`page-help-${id}`}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls={bodyId}
        className="flex w-full items-center gap-3 px-4 py-3 text-left"
      >
        <Lightbulb className="size-4 shrink-0 text-info-400" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className="block text-[13.5px] font-semibold text-ink-50">{title}</span>
          {!open && <span className="mt-0.5 block truncate text-[12.5px] text-ink-300">{summary}</span>}
        </span>
        <span className="text-[12px] text-ink-300">{open ? "Hide" : "Show"}</span>
        <ChevronDown className={clsx("size-4 text-ink-300 transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <div id={bodyId} className="border-t border-info-400/20 px-4 pt-3 pb-4">
          <p className="max-w-4xl text-[13.5px] leading-relaxed text-ink-200">{summary}</p>
          {steps && steps.length > 0 && (
            <ol className="mt-3 grid gap-2.5 sm:grid-cols-2 xl:grid-cols-4">
              {steps.map((step, index) => (
                <li key={index} className="flex gap-3 rounded-md border border-ink-700 bg-ink-900/70 px-3 py-2.5">
                  <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-info-400/15 font-mono text-[12px] font-semibold text-info-400">
                    {index + 1}
                  </span>
                  <span className="min-w-0">
                    <span className="block text-[13px] font-medium text-ink-50">{step.title}</span>
                    {step.body && <span className="mt-0.5 block text-[12.5px] leading-snug text-ink-300">{step.body}</span>}
                  </span>
                </li>
              ))}
            </ol>
          )}
          {tips && tips.length > 0 && (
            <ul className="mt-3 space-y-1 text-[12.5px] text-ink-300">
              {tips.map((tip, index) => (
                <li key={index} className="flex gap-2">
                  <span aria-hidden className="text-info-400">•</span>
                  <span>{tip}</span>
                </li>
              ))}
            </ul>
          )}
          {(role || (links && links.length > 0)) && (
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-[12.5px]">
              {role && <span className="text-ink-400">{role}</span>}
              {links?.map((link) => (
                <Link key={link.to} to={link.to} className="font-medium text-info-400 underline-offset-2 hover:underline">
                  {link.label}
                </Link>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
