import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { AuthProvider, useAuth } from "./auth/AuthProvider";
import { AppLayout } from "./components/Layout";
import { Spinner } from "./components/ui";
import LoginPage from "./pages/Login";
import { EventStreamProvider } from "./realtime/EventStream";

const Home = lazy(() => import("./pages/Home"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Analyze = lazy(() => import("./pages/Analyze"));
const LiveMonitoring = lazy(() => import("./pages/LiveMonitoring"));
const MyCamera = lazy(() => import("./pages/MyCamera"));
const People = lazy(() => import("./pages/People"));
const PersonProfile = lazy(() => import("./pages/PersonProfile"));
const Sightings = lazy(() => import("./pages/Sightings"));
const Trace = lazy(() => import("./pages/Trace"));
const Reports = lazy(() => import("./pages/Reports"));
const Cameras = lazy(() => import("./pages/Cameras"));
const SettingsPage = lazy(() => import("./pages/Settings"));
const Guide = lazy(() => import("./pages/Guide"));
const NotFound = lazy(() => import("./pages/NotFound"));

function FullScreenLoader() {
  return (
    <div className="flex h-full items-center justify-center">
      <Spinner label="Loading rtvis" />
    </div>
  );
}

function Protected({ children }: { children: ReactNode }) {
  const { user, authRequired, ready } = useAuth();
  const location = useLocation();
  if (!ready) return <FullScreenLoader />;
  if (authRequired && !user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <>{children}</>;
}

function LoginRoute() {
  const { authRequired, ready } = useAuth();
  if (!ready) return <FullScreenLoader />;
  if (!authRequired) return <Navigate to="/" replace />;
  return <LoginPage />;
}

function Page({ children }: { children: ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="py-16 text-center">
          <Spinner />
        </div>
      }
    >
      {children}
    </Suspense>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <EventStreamProvider>
        <Routes>
          <Route path="/login" element={<LoginRoute />} />
          <Route
            element={
              <Protected>
                <AppLayout />
              </Protected>
            }
          >
            <Route index element={<Page><Home /></Page>} />
            <Route path="dashboard" element={<Page><Dashboard /></Page>} />
            <Route path="analyze" element={<Page><Analyze /></Page>} />
            <Route path="live" element={<Page><LiveMonitoring /></Page>} />
            <Route path="camera" element={<Page><MyCamera /></Page>} />
            <Route path="people" element={<Page><People /></Page>} />
            <Route path="people/:id" element={<Page><PersonProfile /></Page>} />
            <Route path="sightings" element={<Page><Sightings /></Page>} />
            <Route path="trace" element={<Page><Trace /></Page>} />
            <Route path="reports" element={<Page><Reports /></Page>} />
            <Route path="cameras" element={<Page><Cameras /></Page>} />
            <Route path="settings" element={<Page><SettingsPage /></Page>} />
            <Route path="guide" element={<Page><Guide /></Page>} />
            <Route path="*" element={<Page><NotFound /></Page>} />
          </Route>
        </Routes>
        <Toaster
          theme="dark"
          position="bottom-right"
          toastOptions={{ classNames: { toast: "!bg-ink-850 !border-ink-600 !text-ink-100", description: "!text-ink-300" } }}
        />
      </EventStreamProvider>
    </AuthProvider>
  );
}
