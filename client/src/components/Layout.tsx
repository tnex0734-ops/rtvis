import clsx from "clsx";
import {
  Activity,
  BookOpen,
  Camera,
  ChevronDown,
  CircleHelp,
  Compass,
  FileText,
  Film,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  MonitorPlay,
  Octagon,
  Play,
  ScanFace,
  Search,
  Settings,
  ShieldAlert,
  Users,
  X,
} from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { api, errorMessage } from "../lib/api";
import { className as classLabel } from "../lib/format";
import type { Role, SystemStatus, WeaponSummary } from "../lib/types";
import { useBusMessages, useEventStream } from "../realtime/EventStream";
import { Logo } from "./domain";
import { Badge, Button, ConfirmDialog, IconButton } from "./ui";
import { WelcomeTour } from "./WelcomeTour";

// ------------------------------------------------------------------ system status context

interface SystemValue {
  status: SystemStatus | null;
  refresh: () => Promise<void>;
}
const SystemContext = createContext<SystemValue>({ status: null, refresh: async () => {} });
export const useSystem = () => useContext(SystemContext);

function useSystemStatus(): SystemValue {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const refresh = useCallback(async () => {
    try {
      setStatus(await api.get<SystemStatus>("/api/system/status"));
    } catch {
      /* keep last known status; the banner shows connection problems */
    }
  }, []);
  useEffect(() => {
    refresh();
    const id = window.setInterval(() => document.visibilityState === "visible" && refresh(), 10000);
    return () => window.clearInterval(id);
  }, [refresh]);
  const pending = useRef<number | undefined>(undefined);
  useBusMessages((message) => {
    if (message.type === "camera_status" || message.type === "settings") {
      window.clearTimeout(pending.current);
      pending.current = window.setTimeout(refresh, 400);
    }
  });
  return useMemo(() => ({ status, refresh }), [status, refresh]);
}

// ------------------------------------------------------------------ navigation

const NAV: { section: string; items: { to: string; label: string; icon: typeof Activity; end?: boolean }[] }[] = [
  {
    section: "Start",
    items: [
      { to: "/", label: "Start here", icon: Compass, end: true },
      { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    ],
  },
  {
    section: "Watch & analyse",
    items: [
      { to: "/live", label: "Live monitoring", icon: MonitorPlay },
      { to: "/camera", label: "Use my camera", icon: ScanFace },
      { to: "/analyze", label: "Analyse video / photo", icon: Film },
    ],
  },
  {
    section: "Review & records",
    items: [
      { to: "/sightings", label: "Sightings & alerts", icon: History },
      { to: "/trace", label: "Search & trace", icon: Search },
      { to: "/reports", label: "Reports", icon: FileText },
    ],
  },
  {
    section: "Set up",
    items: [
      { to: "/people", label: "People & faces", icon: Users },
      { to: "/cameras", label: "Cameras", icon: Camera },
      { to: "/settings", label: "Settings", icon: Settings },
    ],
  },
  { section: "Help", items: [{ to: "/guide", label: "Guide & demo steps", icon: BookOpen }] },
];

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex flex-col gap-5 px-3 py-4">
      {NAV.map((group) => (
        <div key={group.section}>
          <p className="mb-1.5 px-3 font-mono text-[10.5px] tracking-[0.16em] text-ink-400 uppercase md:max-lg:hidden">{group.section}</p>
          <ul className="space-y-0.5">
            {group.items.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  onClick={onNavigate}
                  title={item.label}
                  className={({ isActive }) =>
                    clsx(
                      "group relative flex items-center gap-3 rounded-md px-3 py-2 text-[13.5px] font-medium transition-colors duration-150 md:max-lg:justify-center md:max-lg:px-0",
                      isActive ? "bg-ink-800 text-ink-50" : "text-ink-300 hover:bg-ink-850 hover:text-ink-100",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      {isActive && <span className="absolute top-1.5 bottom-1.5 left-0 w-[3px] rounded-r bg-signal-400" aria-hidden />}
                      <item.icon className={clsx("size-[18px] shrink-0", isActive ? "text-signal-400" : "text-ink-400 group-hover:text-ink-200")} />
                      <span className="md:max-lg:sr-only">{item.label}</span>
                    </>
                  )}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}

// ------------------------------------------------------------------ top bar

function ModeIndicator({ status }: { status: SystemStatus | null }) {
  if (!status) return <Badge tone="muted">Status…</Badge>;
  const live = status.live_workers;
  const demo = status.demo_workers;
  if (live === 0 && demo === 0)
    return (
      <Badge tone="muted" title="No camera workers are running">
        Idle · no streams
      </Badge>
    );
  return (
    <span className="flex items-center gap-1.5">
      {live > 0 && (
        <Badge tone="signal" dot title="Frames processed by the real AI pipeline">
          LIVE · {live}
        </Badge>
      )}
      {demo > 0 && (
        <Badge tone="warn" dot title="Scripted demo generator — not model output">
          DEMO · {demo}
        </Badge>
      )}
    </span>
  );
}

function KillSwitch({ status, refresh }: SystemValue) {
  const { can } = useAuth();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  if (!can("operator") || !status) return null;

  const stopAll = async () => {
    setBusy(true);
    try {
      const result = await api.post<{ stopped: number; processing_enabled: boolean }>("/api/cameras/stop-all", undefined, { disable_processing: true });
      toast.success(`Processing halted. ${result.stopped} camera worker(s) stopped.`);
      setConfirm(false);
      await refresh();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };
  const resume = async () => {
    setBusy(true);
    try {
      await api.post("/api/cameras/resume-processing");
      toast.success("Processing re-enabled. Start cameras individually from Live monitoring.");
      await refresh();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  return status.processing_enabled ? (
    <>
      <Button size="sm" variant="danger" icon={<Octagon className="size-3.5" />} onClick={() => setConfirm(true)}>
        <span className="max-sm:sr-only">Stop all processing</span>
      </Button>
      <ConfirmDialog
        open={confirm}
        onClose={() => setConfirm(false)}
        title="Stop all processing?"
        confirmLabel="Stop everything"
        busy={busy}
        onConfirm={stopAll}
        message={
          <>
            This kill switch stops every camera worker immediately and blocks new streams until processing is re-enabled. Recorded data is kept.
          </>
        }
      />
    </>
  ) : (
    <span className="flex items-center gap-2">
      <Badge tone="fault" dot>
        Processing halted
      </Badge>
      <Button size="sm" variant="outline" icon={<Play className="size-3.5" />} loading={busy} onClick={resume}>
        Resume
      </Button>
    </span>
  );
}

function DemoSessionControls() {
  const { user, enterDemo, logout } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  if (!user?.is_demo) return null;
  const switchRole = async (role: Role) => {
    if (role === user.role || busy) return;
    setBusy(true);
    try {
      await enterDemo(role); // API revokes the previous demo session as part of the switch.
      toast.success(`Demo role changed to ${role}.`);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };
  const exit = async () => {
    await logout();
    navigate("/login", { replace: true });
    toast.success("Demo session ended.");
  };
  return (
    <div className="flex items-center gap-2">
      <Badge tone="warn" dot title="This is a sandbox demo session; never use it for real decisions"><span className="sm:hidden">DEMO</span><span className="hidden sm:inline">DEMO SESSION</span></Badge>
      <label className="flex items-center gap-1.5 text-[11.5px] text-ink-400">
        <span className="sr-only">Viewing as role</span>
        <span aria-hidden className="hidden sm:inline">Viewing as</span>
        <select aria-label="Viewing as role" value={user.role} disabled={busy} onChange={(e) => void switchRole(e.target.value as Role)} className="h-8 max-w-[82px] rounded-md border border-ink-700 bg-ink-900 px-1.5 text-[12px] font-medium text-ink-100 focus:border-signal-500 focus:outline-none sm:max-w-none sm:px-2">
          <option value="admin">Admin</option><option value="operator">Operator</option><option value="viewer">Viewer</option>
        </select>
      </label>
      <Button size="sm" variant="ghost" onClick={() => void exit()} className="hidden sm:inline-flex">Exit demo</Button>
      <Button size="sm" variant="ghost" onClick={() => void exit()} className="sm:hidden">Exit</Button>
    </div>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);
  if (!user) return null;
  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="menu"
        className="flex items-center gap-2 rounded-md px-2 py-1.5 text-left transition-colors duration-150 hover:bg-ink-800"
      >
        <span className="flex size-7 items-center justify-center rounded-full bg-ink-700 font-display text-[12px] font-bold text-signal-300 uppercase">
          {(user.display_name || user.username).slice(0, 2)}
        </span>
        <span className="hidden min-w-0 sm:block">
          <span className="block max-w-[140px] truncate text-[13px] font-medium text-ink-100">{user.display_name || user.username}</span>
          <span className="block font-mono text-[10.5px] tracking-wider text-ink-400 uppercase">{user.role}</span>
        </span>
        <ChevronDown className="size-3.5 text-ink-400" />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-30 mt-1 w-56 rounded-md border border-ink-600 bg-ink-850 p-1 shadow-xl">
          <div className="px-3 py-2 text-[12px] text-ink-400">
            Signed in as <span className="font-mono text-ink-200">{user.username}</span>
          </div>
          <NavLink to="/settings?tab=account" role="menuitem" onClick={() => setOpen(false)} className="block rounded px-3 py-2 text-[13px] text-ink-100 hover:bg-ink-700">
            Account & password
          </NavLink>
          <button
            type="button"
            role="menuitem"
            onClick={() => logout().then(() => toast.success("Signed out."))}
            className="flex w-full items-center gap-2 rounded px-3 py-2 text-left text-[13px] text-ink-100 hover:bg-ink-700"
          >
            <LogOut className="size-3.5" /> Sign out
          </button>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ weapon-class alerts

/**
 * "Recognised <name>" toasts for live face matches on any camera, so an operator on another page
 * still notices. Throttled per person (60 s) and globally (5 s); DEMO events and the
 * "Use my camera" page (which lists matches itself) are skipped.
 */
function RecognitionToasts() {
  const navigate = useNavigate();
  const location = useLocation();
  const perPerson = useRef(new Map<string, number>());
  const last = useRef(0);
  useBusMessages((message) => {
    if (message.type !== "event" || message.data.event_type !== "face_recognized") return;
    const e = message.data;
    if (e.source_mode === "demo" || !e.person || location.pathname.startsWith("/camera")) return;
    const now = Date.now();
    if (now - last.current < 5000 || now - (perPerson.current.get(e.person.id) ?? 0) < 60000) return;
    last.current = now;
    perPerson.current.set(e.person.id, now);
    const person = e.person;
    toast.success(`Recognised ${person.full_name} on ${e.camera?.name ?? e.camera?.camera_code ?? "a camera"}`, {
      description: "AI match. Check the picture before acting on it.",
      action: { label: "View", onClick: () => navigate(`/people/${person.id}`) },
    });
  });
  return null;
}

const DISMISS_KEY = "rtvis.weapon-bar.dismissed";

function WeaponAlertBar() {
  const navigate = useNavigate();
  const location = useLocation();
  const [summary, setSummary] = useState<WeaponSummary | null>(null);
  const [dismissedAt, setDismissedAt] = useState<number>(() => Number(sessionStorage.getItem(DISMISS_KEY) ?? "0") || 0);
  const lastToast = useRef(0);
  const refresh = useCallback(async () => {
    try {
      setSummary(await api.get<WeaponSummary>("/api/events/weapon-summary"));
    } catch {
      /* the bar is best-effort; pages show their own errors */
    }
  }, []);
  useEffect(() => {
    refresh();
    const id = window.setInterval(() => document.visibilityState === "visible" && refresh(), 30000);
    return () => window.clearInterval(id);
  }, [refresh]);
  const pending = useRef<number | undefined>(undefined);
  useBusMessages((message) => {
    if (message.type === "weapon_alert") {
      const e = message.data;
      const now = Date.now();
      // At most one toast every 15 s so a busy camera cannot flood the screen.
      if (now - lastToast.current > 15000) {
        lastToast.current = now;
        const where = e.camera?.camera_code ?? "a camera";
        toast.error(`${e.source_mode === "demo" ? "DEMO · " : ""}Possible ${classLabel(e.detection_class).toLowerCase()} on ${where}`, {
          description: "AI suggestion. Check the picture before acting.",
          action: { label: "Review", onClick: () => navigate("/sightings?tab=weapons") },
        });
      }
    }
    if (message.type === "weapon_alert" || (message.type === "event" && message.data.event_type === "weapon_detected")) {
      window.clearTimeout(pending.current);
      pending.current = window.setTimeout(refresh, 800);
    }
  });
  // Re-check after reviewing on the Sightings page.
  useEffect(() => {
    if (location.pathname.startsWith("/sightings")) return;
    refresh();
  }, [location.pathname, refresh]);

  const count = summary?.unreviewed ?? 0;
  // If alerts were reviewed since the bar was hidden, lower the mark so the next new alert shows it again.
  useEffect(() => {
    if (summary && count < dismissedAt) {
      sessionStorage.setItem(DISMISS_KEY, String(count));
      setDismissedAt(count);
    }
  }, [summary, count, dismissedAt]);
  // Start here shows its own, more detailed notice, so the bar would only repeat it.
  if (location.pathname === "/" || !summary?.enabled || count === 0 || count <= dismissedAt) return null;
  const latest = summary.latest[0];
  const demoOnly = summary.latest.length > 0 && summary.latest.every((e) => e.source_mode === "demo");
  return (
    <div role="status" data-testid="weapon-alert-bar" className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-fault-400/40 bg-fault-500/10 px-4 py-2 text-[13px] text-ink-100 md:px-6">
      <ShieldAlert className="size-4 shrink-0 text-fault-300" aria-hidden />
      <span className="min-w-0 flex-1">
        <span className="font-semibold text-fault-200">
          {count} weapon-class alert{count > 1 ? "s" : ""} waiting for review
        </span>
        {latest && (
          <span className="text-ink-300">
            {" "}· latest: possible {classLabel(latest.detection_class).toLowerCase()} on {latest.camera?.camera_code ?? "camera"}
            {demoOnly ? " (DEMO data)" : ""}
          </span>
        )}
        <span className="hidden text-ink-400 lg:inline"> · AI suggestions only, a person must check each one.</span>
      </span>
      <Button size="sm" variant="danger" onClick={() => navigate("/sightings?tab=weapons")}>
        Review now
      </Button>
      <IconButton
        label="Hide until a new alert arrives"
        onClick={() => {
          sessionStorage.setItem(DISMISS_KEY, String(count));
          setDismissedAt(count);
        }}
      >
        <X className="size-4" />
      </IconButton>
    </div>
  );
}

// ------------------------------------------------------------------ shell

export function AppLayout() {
  const system = useSystemStatus();
  const { connected } = useEventStream();
  const { user, authRequired } = useAuth();
  const [mobileNav, setMobileNav] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setMobileNav(false), [location.pathname]);

  return (
    <SystemContext.Provider value={system}>
      <div className="flex h-full">
        <aside className="hidden shrink-0 flex-col border-r border-ink-800 bg-ink-900 md:flex md:w-[68px] lg:w-60">
          <div className="flex h-14 items-center border-b border-ink-800 px-5 md:max-lg:justify-center md:max-lg:px-0">
            <span className="lg:hidden">
              <Logo compact />
            </span>
            <span className="hidden lg:inline-flex">
              <Logo />
            </span>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            <Sidebar />
          </div>
          <div className="border-t border-ink-800 px-5 py-3 font-mono text-[10.5px] leading-relaxed text-ink-400 md:max-lg:hidden">
            AI output requires human verification.
          </div>
        </aside>

        {mobileNav && (
          <div className="fixed inset-0 z-40 bg-black/60 md:hidden" onClick={() => setMobileNav(false)}>
            <aside className="h-full w-64 border-r border-ink-700 bg-ink-900" onClick={(e) => e.stopPropagation()}>
              <div className="flex h-14 items-center justify-between border-b border-ink-800 px-4">
                <Logo />
                <IconButton label="Close navigation" onClick={() => setMobileNav(false)}>
                  <X className="size-4" />
                </IconButton>
              </div>
              <Sidebar onNavigate={() => setMobileNav(false)} />
            </aside>
          </div>
        )}

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex h-14 shrink-0 items-center gap-3 border-b border-ink-800 bg-ink-950/90 px-4 backdrop-blur md:px-6">
            <IconButton label="Open navigation" className="md:hidden" onClick={() => setMobileNav(true)}>
              <Menu className="size-5" />
            </IconButton>
            <div className="flex min-w-0 flex-1 items-center gap-2.5 overflow-hidden">
              <ModeIndicator status={system.status} />
              <span
                className={clsx("hidden items-center gap-1.5 text-[12px] sm:inline-flex", connected ? "text-ink-300" : "text-warn-300")}
                title={connected ? "Real-time event channel connected" : "Real-time channel reconnecting"}
              >
                <span className={clsx("size-1.5 rounded-full", connected ? "bg-signal-400" : "bg-warn-400 animate-pulse-dot")} />
                {connected ? "Realtime" : "Reconnecting…"}
              </span>
            </div>
            <KillSwitch {...system} />
            {authRequired && <DemoSessionControls />}
            <NavLink to="/guide" className="hidden items-center gap-1.5 rounded-md px-2 py-1.5 text-[12px] text-ink-300 hover:bg-ink-800 hover:text-ink-50 sm:inline-flex" aria-label="Open usage guide">
              <BookOpen className="size-4" /><span>Guide</span>
            </NavLink>
            <Button size="sm" variant="ghost" className="inline-flex" icon={<CircleHelp className="size-4" />} onClick={() => setTourOpen(true)} aria-label="Open welcome tour"><span className="max-sm:sr-only">Tour</span></Button>
            {authRequired && <UserMenu />}
          </header>
          <WeaponAlertBar />
          <RecognitionToasts />
          <main className="min-h-0 flex-1 overflow-y-auto">
            <div className="mx-auto w-full max-w-[1480px] px-4 py-6 md:px-6 lg:px-8">
              <Outlet />
            </div>
          </main>
          {user && <WelcomeTour username={user.username} role={user.role} autoOpen={authRequired} forceOpen={tourOpen} onForceClose={() => setTourOpen(false)} />}
        </div>
      </div>
    </SystemContext.Provider>
  );
}

export function RequireRole({ role, children }: { role: "operator" | "admin"; children: ReactNode }) {
  const { can } = useAuth();
  if (can(role)) return <>{children}</>;
  return (
    <div className="rounded-lg border border-ink-700 bg-ink-900 px-6 py-10 text-center">
      <p className="font-display text-base font-semibold text-ink-100">{role === "admin" ? "Administrator access required" : "Operator access required"}</p>
      <p className="mt-1 text-[13px] text-ink-400">Your role does not permit this action. Ask an administrator if you need access.</p>
    </div>
  );
}
