import { Eye, EyeOff, Lock, ShieldCheck, UserRound, Wrench } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { Logo } from "../components/domain";
import { Button, Card, Field, Input, Notice } from "../components/ui";
import { ApiError, api } from "../lib/api";
import type { DemoAccessInfo, Role } from "../lib/types";

const ICONS: Record<Role, typeof ShieldCheck> = { admin: ShieldCheck, operator: Wrench, viewer: UserRound };

export default function LoginPage() {
  const { user, ready, login, enterDemo, expiredMessage } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [demoError, setDemoError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demoBusy, setDemoBusy] = useState<Role | null>(null);
  const [demoInfo, setDemoInfo] = useState<DemoAccessInfo | null>(null);

  useEffect(() => {
    api.get<DemoAccessInfo>("/api/auth/demo").then(setDemoInfo).catch(() => setDemoInfo({ enabled: false, roles: [] }));
  }, []);

  if (ready && user) return <Navigate to={from} replace />;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!username.trim() || !password) {
      setError("Enter your username and password.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Sign-in failed. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const startDemo = async (role: Role) => {
    setDemoBusy(role);
    setDemoError(null);
    try {
      await enterDemo(role);
      navigate(from, { replace: true });
    } catch (err) {
      setDemoError(err instanceof ApiError ? err.detail : "Demo access could not be started. Try again.");
    } finally {
      setDemoBusy(null);
    }
  };

  return (
    <div className="grid min-h-full lg:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden overflow-hidden border-r border-ink-800 bg-ink-900 lg:block" aria-hidden>
        <div className="absolute inset-0 bg-[linear-gradient(rgba(197,242,119,0.05)_1px,transparent_1px),linear-gradient(90deg,rgba(197,242,119,0.05)_1px,transparent_1px)] bg-[size:48px_48px]" />
        <div className="relative flex h-full flex-col justify-between p-12">
          <Logo />
          <div className="viewfinder max-w-xl rounded-lg border border-ink-700 bg-ink-950/70 p-8">
            <p className="font-mono text-[11px] tracking-[0.2em] text-signal-400 uppercase">Real-time visual intelligence</p>
            <h1 className="mt-3 text-[34px] leading-[1.12] font-semibold text-ink-50">
              Detection, recognition and movement history — with a human in the loop.
            </h1>
            <p className="mt-4 text-[14px] leading-relaxed text-ink-300">
              YOLOv8 detection, ByteTrack tracking and ArcFace matching against consented, enrolled faces. Every match is labelled as an AI result until a reviewer verifies it.
            </p>
            <div className="mt-8 grid grid-cols-3 gap-4 border-t border-ink-700 pt-6 font-mono text-[11.5px] text-ink-300">
              <div><p className="text-ink-500">detector</p><p className="mt-1 text-ink-100">YOLOv8n</p></div>
              <div><p className="text-ink-500">tracker</p><p className="mt-1 text-ink-100">ByteTrack</p></div>
              <div><p className="text-ink-500">faces</p><p className="mt-1 text-ink-100">ArcFace · ONNX</p></div>
            </div>
          </div>
          <p className="max-w-md text-[12px] text-ink-500">Authorized use only. Access, enrollment, exports and configuration changes are audit logged.</p>
        </div>
      </section>

      <section className="flex items-center justify-center overflow-y-auto px-6 py-12">
        <div className="w-full max-w-md">
          <div className="mb-8 lg:hidden"><Logo /></div>
          <h2 className="text-[22px] font-semibold text-ink-50">Sign in</h2>
          <p className="mt-1 text-[13.5px] text-ink-300">Use the account issued by your RTVIS administrator.</p>

          {expiredMessage && !error && <Notice tone="warn" className="mt-5">{expiredMessage}</Notice>}
          {error && <Notice tone="fault" className="mt-5">{error}</Notice>}

          <form className="mt-6 space-y-4" onSubmit={submit} noValidate>
            <Field label="Username" htmlFor="username">
              <Input id="username" autoComplete="username" autoFocus value={username} onChange={(e) => setUsername(e.target.value)} />
            </Field>
            <Field label="Password" htmlFor="password">
              <div className="relative">
                <Input id="password" type={show ? "text" : "password"} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className="pr-10" />
                <button type="button" onClick={() => setShow((v) => !v)} aria-label={show ? "Hide password" : "Show password"} className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-ink-400 hover:text-ink-100">
                  {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              </div>
            </Field>
            <Button type="submit" variant="primary" className="w-full" loading={busy} icon={<Lock className="size-4" />}>Sign in</Button>
          </form>

          {demoInfo?.enabled && (
            <section aria-labelledby="demo-entry-title" className="mt-7 border-t border-ink-700 pt-6">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 id="demo-entry-title" className="text-[15px] font-semibold text-ink-50">Explore without signing in</h3>
                  <p className="mt-1 text-[12.5px] leading-relaxed text-ink-300">Choose a role to explore the application. Demo sessions are clearly marked; account management is disabled.</p>
                </div>
                <span className="shrink-0 rounded border border-signal-700 bg-signal-950 px-2 py-1 font-mono text-[10px] text-signal-300">DEMO</span>
              </div>
              {demoError && <Notice tone="fault" className="mt-3">{demoError}</Notice>}
              <div className="mt-3 space-y-2">
                {demoInfo.roles.map((item) => {
                  const Icon = ICONS[item.role];
                  return (
                    <Card key={item.role} className="flex items-center gap-3 p-3">
                      <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-ink-800 text-signal-300"><Icon className="size-4" /></span>
                      <div className="min-w-0 flex-1">
                        <p className="text-[13px] font-medium text-ink-100">{item.label}</p>
                        <p className="mt-0.5 text-[11.5px] leading-snug text-ink-400">{item.description}</p>
                      </div>
                      <Button size="sm" variant={item.role === "admin" ? "primary" : "outline"} loading={demoBusy === item.role} disabled={demoBusy !== null} onClick={() => startDemo(item.role)}>Try</Button>
                    </Card>
                  );
                })}
              </div>
              <p className="mt-3 text-[11.5px] leading-relaxed text-ink-400">Demo mode is for exploration only. AI results need human verification; never use demo data for real decisions.</p>
            </section>
          )}

          <p className="mt-6 text-[12px] leading-relaxed text-ink-400">
            There is no default password. Administrators are created with <code className="rounded bg-ink-800 px-1 py-0.5 font-mono text-[11.5px] text-ink-200">python -m app.cli create-admin</code>. Sessions expire automatically and repeated failures are rate limited.
          </p>
        </div>
      </section>
    </div>
  );
}
