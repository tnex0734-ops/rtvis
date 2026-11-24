import { Eye, EyeOff, Lock } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { Logo } from "../components/domain";
import { Button, Field, Input, Notice } from "../components/ui";
import { ApiError } from "../lib/api";

export default function LoginPage() {
  const { user, ready, login, expiredMessage } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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
              <div>
                <p className="text-ink-500">detector</p>
                <p className="mt-1 text-ink-100">YOLOv8n</p>
              </div>
              <div>
                <p className="text-ink-500">tracker</p>
                <p className="mt-1 text-ink-100">ByteTrack</p>
              </div>
              <div>
                <p className="text-ink-500">faces</p>
                <p className="mt-1 text-ink-100">ArcFace · ONNX</p>
              </div>
            </div>
          </div>
          <p className="max-w-md text-[12px] text-ink-500">
            Authorized use only. Access, enrollment, exports and configuration changes are audit logged.
          </p>
        </div>
      </section>

      <section className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            <Logo />
          </div>
          <h2 className="text-[22px] font-semibold text-ink-50">Sign in</h2>
          <p className="mt-1 text-[13.5px] text-ink-300">Use the account issued by your RTVIS administrator.</p>

          {expiredMessage && !error && (
            <Notice tone="warn" className="mt-5">
              {expiredMessage}
            </Notice>
          )}
          {error && (
            <Notice tone="fault" className="mt-5">
              {error}
            </Notice>
          )}

          <form className="mt-6 space-y-4" onSubmit={submit} noValidate>
            <Field label="Username" htmlFor="username">
              <Input id="username" autoComplete="username" autoFocus value={username} onChange={(e) => setUsername(e.target.value)} />
            </Field>
            <Field label="Password" htmlFor="password">
              <div className="relative">
                <Input
                  id="password"
                  type={show ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="pr-10"
                />
                <button
                  type="button"
                  onClick={() => setShow((v) => !v)}
                  aria-label={show ? "Hide password" : "Show password"}
                  className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-ink-400 hover:text-ink-100"
                >
                  {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              </div>
            </Field>
            <Button type="submit" variant="primary" className="w-full" loading={busy} icon={<Lock className="size-4" />}>
              Sign in
            </Button>
          </form>
          <p className="mt-6 text-[12px] leading-relaxed text-ink-400">
            There is no default password. Administrators are created with{" "}
            <code className="rounded bg-ink-800 px-1 py-0.5 font-mono text-[11.5px] text-ink-200">python -m app.cli create-admin</code>. Sessions expire automatically and repeated failures are rate limited.
          </p>
        </div>
      </section>
    </div>
  );
}
