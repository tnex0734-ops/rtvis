import clsx from "clsx";
import { AlertTriangle, ChevronLeft, ChevronRight, Inbox, Loader2, X } from "lucide-react";
import {
  forwardRef,
  useEffect,
  useId,
  useRef,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";

// ------------------------------------------------------------------ buttons

type Variant = "primary" | "secondary" | "ghost" | "danger" | "outline";
type Size = "sm" | "md";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  icon?: ReactNode;
}

const variantClass: Record<Variant, string> = {
  primary: "bg-signal-400 text-ink-950 hover:bg-signal-300 disabled:bg-ink-600 disabled:text-ink-300",
  secondary: "bg-ink-700 text-ink-50 hover:bg-ink-600 disabled:text-ink-400",
  outline: "border border-ink-600 text-ink-100 hover:border-ink-400 hover:bg-ink-800 disabled:text-ink-400",
  ghost: "text-ink-200 hover:bg-ink-800 hover:text-ink-50 disabled:text-ink-500",
  danger: "bg-fault-500/15 text-fault-300 border border-fault-500/40 hover:bg-fault-500/25 disabled:opacity-50",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", loading, icon, className, children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap transition-colors duration-150 disabled:cursor-not-allowed",
        size === "sm" ? "h-8 px-3 text-[13px]" : "h-9 px-4 text-sm",
        variantClass[variant],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
});

/** A router link styled as a button (avoids nesting <button> inside <a>). */
export function LinkButton({ to, variant = "secondary", size = "md", icon, className, children }: { to: string; variant?: Variant; size?: Size; icon?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <Link
      to={to}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap transition-colors duration-150",
        size === "sm" ? "h-8 px-3 text-[13px]" : "h-9 px-4 text-sm",
        variantClass[variant],
        className,
      )}
    >
      {icon}
      {children}
    </Link>
  );
}

export function IconButton({ label, className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={clsx(
        "inline-flex size-8 items-center justify-center rounded-md text-ink-300 transition-colors duration-150 hover:bg-ink-700 hover:text-ink-50 disabled:opacity-40",
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

// ------------------------------------------------------------------ layout

export function Card({ className, children, ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={clsx("rounded-lg border border-ink-700 bg-ink-900", className)} {...rest}>
      {children}
    </div>
  );
}

export function CardHeader({ title, subtitle, actions, className }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <div className={clsx("flex flex-wrap items-start justify-between gap-3 border-b border-ink-700/70 px-5 py-4", className)}>
      <div className="min-w-0">
        <h2 className="text-[15px] font-semibold text-ink-50">{title}</h2>
        {subtitle && <p className="mt-0.5 text-[13px] text-ink-300">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function PageHeader({ eyebrow, title, description, actions }: { eyebrow?: ReactNode; title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 font-mono text-[11px] tracking-[0.18em] text-signal-400 uppercase">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold text-ink-50">{title}</h1>
        {description && <div className="mt-1 max-w-3xl text-[13.5px] text-ink-300">{description}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Stat({ label, value, hint, tone = "default", icon }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "default" | "signal" | "warn" | "fault"; icon?: ReactNode }) {
  return (
    <Card className="relative overflow-hidden px-5 py-4">
      <div className="flex items-center justify-between">
        <p className="text-[12px] font-medium tracking-wide text-ink-300 uppercase">{label}</p>
        {icon && <span className="text-ink-400">{icon}</span>}
      </div>
      <p
        className={clsx(
          "tabular mt-2 font-display text-[28px] leading-none font-semibold",
          tone === "signal" && "text-signal-400",
          tone === "warn" && "text-warn-400",
          tone === "fault" && "text-fault-400",
          tone === "default" && "text-ink-50",
        )}
      >
        {value}
      </p>
      {hint && <p className="mt-2 text-[12.5px] text-ink-400">{hint}</p>}
    </Card>
  );
}

// ------------------------------------------------------------------ badges

type Tone = "neutral" | "signal" | "warn" | "fault" | "info" | "muted";
const toneClass: Record<Tone, string> = {
  neutral: "bg-ink-700 text-ink-100 border-ink-600",
  signal: "bg-signal-400/12 text-signal-300 border-signal-400/35",
  warn: "bg-warn-400/12 text-warn-300 border-warn-400/40",
  fault: "bg-fault-500/12 text-fault-300 border-fault-500/40",
  info: "bg-info-400/12 text-info-400 border-info-400/35",
  muted: "bg-transparent text-ink-300 border-ink-600",
};

export function Badge({ tone = "neutral", children, className, dot, title }: { tone?: Tone; children: ReactNode; className?: string; dot?: boolean; title?: string }) {
  return (
    <span
      title={title}
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11.5px] font-medium whitespace-nowrap",
        toneClass[tone],
        className,
      )}
    >
      {dot && <span className={clsx("size-1.5 rounded-full bg-current", tone === "signal" && "animate-pulse-dot")} aria-hidden />}
      {children}
    </span>
  );
}

// ------------------------------------------------------------------ form fields

export function Field({ label, hint, error, children, required, htmlFor, className }: { label: string; hint?: ReactNode; error?: string | null; children: ReactNode; required?: boolean; htmlFor?: string; className?: string }) {
  return (
    <div className={clsx("flex flex-col gap-1.5", className)}>
      <label htmlFor={htmlFor} className="text-[12.5px] font-medium text-ink-200">
        {label}
        {required && <span className="ml-0.5 text-signal-400" aria-hidden>*</span>}
      </label>
      {children}
      {error ? <p className="text-[12px] text-fault-300" role="alert">{error}</p> : hint ? <p className="text-[12px] text-ink-400">{hint}</p> : null}
    </div>
  );
}

const controlClass =
  "rounded-md border border-ink-600 bg-ink-850 px-3 text-sm text-ink-50 placeholder:text-ink-400 transition-colors duration-150 hover:border-ink-500 focus:border-signal-500 focus:outline-none disabled:opacity-60";

// Controls fill their container unless the caller supplies its own width class
// (clsx does not resolve conflicting Tailwind utilities such as w-full + w-44).
const WIDTH_CLASS = /(^|\s)([a-z0-9]+:)*w-\S+/;
function controlClasses(extra: string, className?: string) {
  return clsx(controlClass, !className || !WIDTH_CLASS.test(className) ? "w-full" : null, extra, className);
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...rest }, ref) {
  return <input ref={ref} className={controlClasses("h-9", className)} {...rest} />;
});

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(function Select({ className, children, ...rest }, ref) {
  return (
    <select ref={ref} className={controlClasses("h-9 pr-8", className)} {...rest}>
      {children}
    </select>
  );
});

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea({ className, ...rest }, ref) {
  return <textarea ref={ref} className={controlClasses("min-h-[84px] py-2", className)} {...rest} />;
});

export function Switch({ checked, onChange, label, disabled, description }: { checked: boolean; onChange: (value: boolean) => void; label: string; disabled?: boolean; description?: ReactNode }) {
  const id = useId();
  return (
    <div className="flex items-start gap-3">
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={clsx(
          "relative mt-0.5 inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors duration-150 disabled:opacity-50",
          checked ? "border-signal-500 bg-signal-400" : "border-ink-500 bg-ink-700",
        )}
      >
        <span className={clsx("inline-block size-3.5 rounded-full transition-transform duration-150", checked ? "translate-x-[18px] bg-ink-950" : "translate-x-[3px] bg-ink-200")} />
      </button>
      <label htmlFor={id} className="cursor-pointer text-sm">
        <span className="text-ink-100">{label}</span>
        {description && <span className="mt-0.5 block text-[12px] text-ink-400">{description}</span>}
      </label>
    </div>
  );
}

export function Checkbox({ checked, onChange, label, disabled }: { checked: boolean; onChange: (value: boolean) => void; label: ReactNode; disabled?: boolean }) {
  return (
    <label className={clsx("flex cursor-pointer items-start gap-2.5 text-sm text-ink-100", disabled && "opacity-60")}>
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 size-4 shrink-0 cursor-pointer accent-[#c5f277]"
      />
      <span>{label}</span>
    </label>
  );
}

// ------------------------------------------------------------------ feedback

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-ink-300" role="status">
      <Loader2 className="size-4 animate-spin" aria-hidden /> {label}
    </span>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("animate-pulse rounded-md bg-ink-800", className)} aria-hidden />;
}

export function SkeletonRows({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-2 p-5" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-9" />
      ))}
    </div>
  );
}

export function EmptyState({ title, description, action, icon }: { title: string; description?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
      <div className="mb-3 flex size-11 items-center justify-center rounded-full border border-ink-600 text-ink-300">{icon ?? <Inbox className="size-5" />}</div>
      <p className="font-display text-[15px] font-semibold text-ink-100">{title}</p>
      {description && <p className="mt-1 max-w-md text-[13px] text-ink-400">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-10 text-center" role="alert">
      <div className="mb-3 flex size-11 items-center justify-center rounded-full border border-fault-500/40 text-fault-400">
        <AlertTriangle className="size-5" />
      </div>
      <p className="font-display text-[15px] font-semibold text-ink-100">Could not load this data</p>
      <p className="mt-1 max-w-md text-[13px] text-ink-300">{message}</p>
      {onRetry && (
        <Button className="mt-4" size="sm" variant="outline" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Notice({ tone = "info", title, children, className }: { tone?: "info" | "warn" | "fault" | "signal"; title?: string; children: ReactNode; className?: string }) {
  const map = {
    info: "border-info-400/30 bg-info-400/6 text-ink-200",
    warn: "border-warn-400/35 bg-warn-400/8 text-ink-100",
    fault: "border-fault-500/40 bg-fault-500/8 text-ink-100",
    signal: "border-signal-400/35 bg-signal-400/6 text-ink-100",
  } as const;
  return (
    <div className={clsx("rounded-md border px-4 py-3 text-[13px]", map[tone], className)} role={tone === "fault" ? "alert" : "note"}>
      {title && <p className="mb-0.5 font-semibold text-ink-50">{title}</p>}
      <div>{children}</div>
    </div>
  );
}

// ------------------------------------------------------------------ overlays

export function Modal({ open, onClose, title, description, children, footer, wide }: { open: boolean; onClose: () => void; title: string; description?: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    const t = window.setTimeout(() => {
      const first = panel.current?.querySelector<HTMLElement>("input,select,textarea,button:not([data-close])");
      first?.focus();
    }, 20);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.clearTimeout(t);
      previous?.focus?.();
    };
  }, [open, onClose]);
  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/60 p-4 pt-[8vh] backdrop-blur-[2px]" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={panel} role="dialog" aria-modal="true" aria-label={title} className={clsx("w-full rounded-lg border border-ink-600 bg-ink-900 shadow-2xl shadow-black/50", wide ? "max-w-3xl" : "max-w-lg")}>
        <div className="flex items-start justify-between gap-4 border-b border-ink-700 px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-ink-50">{title}</h2>
            {description && <p className="mt-0.5 text-[13px] text-ink-300">{description}</p>}
          </div>
          <IconButton label="Close dialog" data-close onClick={onClose}>
            <X className="size-4" />
          </IconButton>
        </div>
        <div className="px-5 py-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-ink-700 px-5 py-3">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}

export function ConfirmDialog({ open, title, message, confirmLabel = "Confirm", tone = "danger", busy, onConfirm, onClose, children }: { open: boolean; title: string; message: ReactNode; confirmLabel?: string; tone?: "danger" | "primary"; busy?: boolean; onConfirm: () => void; onClose: () => void; children?: ReactNode }) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant={tone === "danger" ? "danger" : "primary"} onClick={onConfirm} loading={busy}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="text-[13.5px] text-ink-200">{message}</div>
      {children && <div className="mt-4">{children}</div>}
    </Modal>
  );
}

export function Drawer({ open, onClose, title, children, subtitle }: { open: boolean; onClose: () => void; title: string; subtitle?: ReactNode; children: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside role="dialog" aria-modal="true" aria-label={title} className="flex h-full w-full max-w-xl flex-col border-l border-ink-600 bg-ink-900 shadow-2xl">
        <div className="flex items-start justify-between gap-4 border-b border-ink-700 px-5 py-4">
          <div className="min-w-0">
            <h2 className="truncate text-base font-semibold text-ink-50">{title}</h2>
            {subtitle && <div className="mt-0.5 text-[13px] text-ink-300">{subtitle}</div>}
          </div>
          <IconButton label="Close panel" onClick={onClose}>
            <X className="size-4" />
          </IconButton>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
      </aside>
    </div>,
    document.body,
  );
}

// ------------------------------------------------------------------ navigation

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { value: T; label: string; count?: number }[]; value: T; onChange: (value: T) => void }) {
  return (
    <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-ink-700">
      {tabs.map((tab) => (
        <button
          key={tab.value}
          role="tab"
          type="button"
          aria-selected={tab.value === value}
          onClick={() => onChange(tab.value)}
          className={clsx(
            "-mb-px border-b-2 px-3.5 py-2.5 text-[13.5px] font-medium whitespace-nowrap transition-colors duration-150",
            tab.value === value ? "border-signal-400 text-ink-50" : "border-transparent text-ink-300 hover:text-ink-100",
          )}
        >
          {tab.label}
          {tab.count !== undefined && <span className="ml-1.5 font-mono text-[11px] text-ink-400">{tab.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-ink-700 px-5 py-3 text-[13px] text-ink-300">
      <span className="tabular">
        {from}–{to} of {total.toLocaleString()}
      </span>
      <div className="flex items-center gap-1">
        <IconButton label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          <ChevronLeft className="size-4" />
        </IconButton>
        <span className="tabular px-2">
          Page {page} / {pages}
        </span>
        <IconButton label="Next page" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          <ChevronRight className="size-4" />
        </IconButton>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ table helpers

export function Table({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={clsx("overflow-x-auto", className)}>
      <table className="w-full min-w-[640px] border-collapse text-left text-[13.5px]">{children}</table>
    </div>
  );
}

export function Th({ children, className }: { children?: ReactNode; className?: string }) {
  return <th className={clsx("border-b border-ink-700 bg-ink-850 px-4 py-2.5 text-[11.5px] font-semibold tracking-wide text-ink-300 uppercase", className)}>{children}</th>;
}

export function Td({ children, className, colSpan }: { children?: ReactNode; className?: string; colSpan?: number }) {
  return (
    <td colSpan={colSpan} className={clsx("border-b border-ink-800 px-4 py-2.5 align-middle text-ink-100", className)}>
      {children}
    </td>
  );
}

export function Mono({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={clsx("font-mono text-[12.5px] text-ink-200", className)}>{children}</span>;
}

export function KeyValue({ items, className }: { items: [string, ReactNode][]; className?: string }) {
  return (
    <dl className={clsx("grid grid-cols-[minmax(110px,auto)_1fr] gap-x-4 gap-y-2 text-[13px]", className)}>
      {items.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-ink-400">{k}</dt>
          <dd className="min-w-0 break-words text-ink-100">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
