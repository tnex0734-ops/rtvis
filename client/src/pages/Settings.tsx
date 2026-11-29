import { Camera, Users } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { RequireRole } from "../components/Layout";
import { PageHelp } from "../components/PageHelp";
import { LinkButton, PageHeader, Tabs } from "../components/ui";
import type { Role } from "../lib/types";
import { AdminsTab } from "./settings/AdminsTab";
import { AuditTab, LogsTab } from "./settings/LogsTab";
import { ProcessingTab, RetentionTab } from "./settings/ProcessingTab";
import { AccountTab, SystemTab } from "./settings/SystemTab";

type TabKey = "processing" | "retention" | "system" | "admins" | "audit" | "logs" | "account";

const TABS: { value: TabKey; label: string; role: Role }[] = [
  { value: "processing", label: "Recognition & processing", role: "viewer" },
  { value: "retention", label: "Data retention", role: "viewer" },
  { value: "system", label: "System & models", role: "viewer" },
  { value: "admins", label: "Administrators", role: "admin" },
  { value: "audit", label: "Audit log", role: "operator" },
  { value: "logs", label: "Server logs", role: "admin" },
  { value: "account", label: "My account", role: "viewer" },
];

export default function SettingsPage() {
  const { can, authRequired } = useAuth();
  const [params, setParams] = useSearchParams();
  const visible = TABS.filter((t) => can(t.role) && (authRequired || (t.value !== "admins" && t.value !== "account")));
  const requested = params.get("tab") as TabKey | null;
  const tab: TabKey = requested && visible.some((t) => t.value === requested) ? requested : "processing";
  const required = visible.find((t) => t.value === tab)?.role ?? "viewer";

  const body = (() => {
    switch (tab) {
      case "processing":
        return <ProcessingTab />;
      case "retention":
        return <RetentionTab />;
      case "system":
        return <SystemTab />;
      case "admins":
        return <AdminsTab />;
      case "audit":
        return <AuditTab />;
      case "logs":
        return <LogsTab />;
      case "account":
        return <AccountTab />;
    }
  })();

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Admin"
        title="System settings"
        description="Recognition thresholds, tracking, retention, accounts, audit trail and model status. People and cameras are managed on their own pages."
        actions={
          <>
            <LinkButton to="/people" icon={<Users className="size-3.5" />}>
              People &amp; faces
            </LinkButton>
            <LinkButton to="/cameras" icon={<Camera className="size-3.5" />}>
              Cameras
            </LinkButton>
          </>
        }
      />
      <PageHelp
        id="settings"
        summary="Use these tabs to tune recognition and weapon-class processing, review retention and model health, and manage accounts and audit information. Changes to processing settings affect subsequent camera work."
        steps={[
          { title: "Choose a tab", body: "Processing controls detection, recognition and weapon-class settings; the other tabs cover retention, models, accounts and logs." },
          { title: "Review the guidance", body: "Descriptions explain what each setting changes and when a value needs care." },
          { title: "Save carefully", body: "Only administrators can edit settings; other roles see read-only values." },
        ]}
        tips={["AI output, including weapon-class alerts, is advisory and requires human verification."]}
      />
      <Tabs
        tabs={visible.map(({ value, label }) => ({ value, label }))}
        value={tab}
        onChange={(value) => {
          const next = new URLSearchParams(params);
          next.set("tab", value);
          setParams(next, { replace: true });
        }}
      />
      {required === "viewer" ? body : <RequireRole role={required}>{body}</RequireRole>}
    </div>
  );
}
