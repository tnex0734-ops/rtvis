import { Plus, ScanFace, Search, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../auth/AuthProvider";
import { AuthorizationBadge, EnrollmentBadge, ModeBadge } from "../components/domain";
import { PageHelp } from "../components/PageHelp";
import { formToPayload, PersonForm, personToForm } from "../components/PersonForm";
import { RegisterFaceWizard } from "../components/RegisterFaceWizard";
import { Badge, Button, Card, EmptyState, ErrorState, Input, Modal, Mono, PageHeader, Pagination, Select, SkeletonRows, Table, Td, Th } from "../components/ui";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { useAsync, useDebounced } from "../lib/hooks";
import type { Page, Person } from "../lib/types";

const PAGE_SIZE = 20;

export default function People() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [department, setDepartment] = useState("");
  const [kind, setKind] = useState("");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const [params, setParams] = useSearchParams();
  const [wizard, setWizard] = useState(false);
  useEffect(() => {
    if (params.get("register") === "1") {
      if (can("admin")) setWizard(true);
      else toast.info("Registering a face needs the Admin role. In a demo session, set “Viewing as” to Admin in the top bar.");
      const next = new URLSearchParams(params);
      next.delete("register");
      setParams(next, { replace: true });
    }
  }, [params, setParams, can]);
  const term = useDebounced(q, 300);

  const departments = useAsync((signal) => api.get<string[]>("/api/people/departments", undefined, signal), []);
  const people = useAsync(
    (signal) =>
      api.get<Page<Person>>(
        "/api/people",
        { q: term, authorization_status: status, department, synthetic: kind === "" ? undefined : kind === "synthetic", page, page_size: PAGE_SIZE },
        signal,
      ),
    [term, status, department, kind, page],
  );

  const create = async (values: ReturnType<typeof personToForm>) => {
    const person = await api.post<Person>("/api/people", formToPayload(values));
    toast.success(`${person.full_name} registered. Add face images to enroll.`);
    setCreating(false);
    navigate(`/people/${person.id}`);
  };

  const filtered = term || status || department || kind;
  return (
    <div>
      <PageHeader
        eyebrow="Registry"
        title="People & faces"
        description="People who may be recognised. Only people who were told about face recognition and agreed (consent recorded) can have a face registered; everyone else is shown as Unknown."
        actions={
          can("admin") && (
            <>
              <Button variant="primary" icon={<ScanFace className="size-4" />} onClick={() => setWizard(true)}>
                Register a face (guided)
              </Button>
              <Button variant="outline" icon={<Plus className="size-4" />} onClick={() => setCreating(true)}>
                Add record only
              </Button>
            </>
          )
        }
      />
      <PageHelp
        id="people"
        summary="This is the list of people the system may recognise. Registering a face takes three steps: details and consent, face photos, then a quality check."
        steps={[
          { title: "Press “Register a face (guided)”", body: "Enter name, ID and the consent reference, or use a fictional sample person." },
          { title: "Add 1–10 face photos", body: "Each photo is quality-checked. Only a numeric face template is kept, never the photo." },
          { title: "Test it", body: "Check a different photo on Analyse › Photo, or analyse the walkthrough video, and see the person suggested." },
          { title: "Open a person", body: "Click a row to see their profile, movement history, stored templates and to revoke or delete them." },
        ]}
        tips={[
          "Records marked DEMO are fictional demo data. They have no face templates and are never matched by the real models.",
          "Revoking a person stops matching immediately; deleting templates removes them permanently.",
        ]}
        role="Viewing: everyone · Registering, editing and removing: Admin"
        links={[{ to: "/analyze?tab=photo", label: "Check a photo" }]}
      />
      <Card>
        <div className="flex flex-wrap items-end gap-3 border-b border-ink-700 p-4">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-400" />
            <Input
              aria-label="Search by name, roll number or department"
              placeholder="Search name, roll number or department"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
              className="pl-9"
            />
          </div>
          <Select aria-label="Authorization status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="w-48">
            <option value="">Any authorization</option>
            <option value="authorized">Authorized</option>
            <option value="pending">Pending</option>
            <option value="revoked">Revoked</option>
          </Select>
          <Select aria-label="Department" value={department} onChange={(e) => { setDepartment(e.target.value); setPage(1); }} className="w-48">
            <option value="">All departments</option>
            {(departments.data ?? []).map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </Select>
          <Select aria-label="Record type" value={kind} onChange={(e) => { setKind(e.target.value); setPage(1); }} className="w-48">
            <option value="">Real and demo</option>
            <option value="real">Real records only</option>
            <option value="synthetic">Demo records only</option>
          </Select>
        </div>

        {people.error && !people.data ? (
          <ErrorState message={people.error} onRetry={people.reload} />
        ) : !people.data ? (
          <SkeletonRows rows={8} />
        ) : people.data.items.length === 0 ? (
          <EmptyState
            icon={<UserRound className="size-5" />}
            title={filtered ? "No one matches these filters" : "No individuals registered yet"}
            description={filtered ? "Try a different name, roll number or filter." : "Register an authorized person, record their consent, then enroll face images."}
            action={!filtered && can("admin") ? <Button variant="primary" onClick={() => setWizard(true)}>Register a face (guided)</Button> : undefined}
          />
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Name</Th>
                  <Th>Roll number</Th>
                  <Th>Department</Th>
                  <Th>Authorization</Th>
                  <Th>Enrollment</Th>
                  <Th className="text-right">Sightings</Th>
                  <Th>Last seen</Th>
                </tr>
              </thead>
              <tbody>
                {people.data.items.map((p) => (
                  <tr key={p.id} className="cursor-pointer transition-colors duration-150 hover:bg-ink-850" onClick={() => navigate(`/people/${p.id}`)}>
                    <Td>
                      <Link to={`/people/${p.id}`} className="font-medium text-ink-50 hover:text-signal-300" onClick={(e) => e.stopPropagation()}>
                        {p.full_name}
                      </Link>
                      <span className="ml-2 inline-flex gap-1">
                        {p.is_synthetic && <ModeBadge mode="demo" />}
                        {!p.is_active && <Badge tone="muted">Inactive</Badge>}
                      </span>
                    </Td>
                    <Td>
                      <Mono>{p.roll_number}</Mono>
                    </Td>
                    <Td className="text-ink-300">{p.department ?? "—"}</Td>
                    <Td>
                      <AuthorizationBadge status={p.authorization_status} />
                    </Td>
                    <Td>
                      <EnrollmentBadge status={p.enrollment_status} count={p.enrollment_count} />
                    </Td>
                    <Td className="tabular text-right font-mono">{fmt.int(p.sighting_count)}</Td>
                    <Td className="text-ink-300">
                      {p.last_seen_at ? (
                        <span title={fmt.dateTime(p.last_seen_at)}>
                          {fmt.relative(p.last_seen_at)} {p.last_seen_camera && <Mono className="text-ink-400">· {p.last_seen_camera}</Mono>}
                        </span>
                      ) : (
                        "Never"
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination page={page} pageSize={PAGE_SIZE} total={people.data.total} onPage={setPage} />
          </>
        )}
      </Card>

      <RegisterFaceWizard open={wizard} onClose={() => setWizard(false)} onRegistered={() => people.reload()} />
      <Modal open={creating} onClose={() => setCreating(false)} title="Add a record only" description="Creates the registry record without photos. Add face photos later on the profile page, or use the guided registration." wide>
        <PersonForm initial={personToForm()} departments={departments.data ?? []} submitLabel="Register" onSubmit={create} onCancel={() => setCreating(false)} />
      </Modal>
    </div>
  );
}
