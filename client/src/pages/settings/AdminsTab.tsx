import { KeyRound, Pencil, Plus, Trash2, UserPlus, Wand2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { useAuth } from "../../auth/AuthProvider";
import { Badge, Button, Card, CardHeader, Checkbox, ConfirmDialog, EmptyState, ErrorState, Field, IconButton, Input, Modal, Mono, Notice, Select, SkeletonRows, Table, Td, Th } from "../../components/ui";
import { api, ApiError, errorMessage } from "../../lib/api";
import { fmt } from "../../lib/format";
import { useAsync } from "../../lib/hooks";
import type { Role, User } from "../../lib/types";

const ROLE_INFO: Record<Role, string> = {
  viewer: "Read-only access to dashboards, records and reports.",
  operator: "Viewer access plus camera control, human review, exports and reports.",
  admin: "Full access, including enrollment, cameras, settings and accounts.",
};

export function passwordProblem(password: string): string | null {
  if (password.length < 10) return "Use at least 10 characters.";
  if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) return "Include both letters and numbers.";
  if (password.length > 256) return "Password is too long.";
  return null;
}

function generatePassword(): string {
  const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789";
  const bytes = new Uint32Array(16);
  crypto.getRandomValues(bytes);
  let out = Array.from(bytes, (b) => alphabet[b % alphabet.length]).join("");
  // Guarantee at least one digit and one letter.
  out = `${out.slice(0, 14)}${2 + (bytes[0] % 8)}${alphabet[bytes[1] % 24]}`;
  return out;
}

function RoleBadge({ role }: { role: Role }) {
  return <Badge tone={role === "admin" ? "signal" : role === "operator" ? "info" : "neutral"}>{role}</Badge>;
}

interface AccountForm {
  username: string;
  display_name: string;
  role: Role;
  password: string;
  confirm: string;
  is_active: boolean;
}

function AccountModal({ open, editing, self, onClose, onSaved }: { open: boolean; editing: User | null; self: boolean; onClose: () => void; onSaved: () => void }) {
  const initial: AccountForm = editing
    ? { username: editing.username, display_name: editing.display_name ?? "", role: editing.role, password: "", confirm: "", is_active: editing.is_active }
    : { username: "", display_name: "", role: "operator", password: "", confirm: "", is_active: true };
  const [v, setV] = useState<AccountForm>(initial);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState(false);
  const set = <K extends keyof AccountForm>(k: K, value: AccountForm[K]) => setV((s) => ({ ...s, [k]: value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const found: Record<string, string> = {};
    if (!editing && !/^[a-z0-9._-]{3,64}$/.test(v.username.trim().toLowerCase())) found.username = "3–64 characters: lowercase letters, digits, '.', '_' or '-'.";
    if (!editing || v.password) {
      const problem = passwordProblem(v.password);
      if (problem) found.password = problem;
      else if (v.password !== v.confirm) found.confirm = "Passwords do not match.";
    }
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      if (editing) {
        const body: Record<string, unknown> = { display_name: v.display_name.trim() || null };
        if (!self) {
          body.role = v.role;
          body.is_active = v.is_active;
        }
        if (v.password) body.password = v.password;
        await api.patch<User>(`/api/admins/${editing.id}`, body);
        toast.success(`Account ${editing.username} updated.${v.password ? " Their other sessions were signed out." : ""}`);
      } else {
        await api.post<User>("/api/admins", { username: v.username.trim().toLowerCase(), display_name: v.display_name.trim() || null, role: v.role, password: v.password });
        toast.success(`Account ${v.username.trim().toLowerCase()} created. Share the password through a secure channel.`);
      }
      onSaved();
      onClose();
    } catch (error) {
      if (error instanceof ApiError) {
        setFormError(error.detail);
        const fe: Record<string, string> = {};
        error.fields.forEach((f) => f.field && (fe[f.field] = f.message));
        if (error.status === 409) fe.username = error.detail;
        setErrors(fe);
      } else setFormError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title={editing ? `Edit ${editing.username}` : "Create account"} description={editing ? "Leave the password empty to keep it unchanged." : "There is no default password. Set a strong one and share it securely."}>
      <form onSubmit={submit} noValidate className="space-y-4">
        {formError && <Notice tone="fault">{formError}</Notice>}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Username" required={!editing} htmlFor="ac-user" error={errors.username} hint={editing ? "Usernames cannot be changed." : undefined}>
            <Input id="ac-user" value={v.username} disabled={!!editing} onChange={(e) => set("username", e.target.value.toLowerCase())} className="font-mono" autoComplete="off" maxLength={64} />
          </Field>
          <Field label="Display name" htmlFor="ac-name" error={errors.display_name}>
            <Input id="ac-name" value={v.display_name} onChange={(e) => set("display_name", e.target.value)} maxLength={120} />
          </Field>
        </div>
        <Field label="Role" htmlFor="ac-role" hint={self ? "You cannot change your own role." : ROLE_INFO[v.role]} error={errors.role}>
          <Select id="ac-role" value={v.role} disabled={self} onChange={(e) => set("role", e.target.value as Role)}>
            <option value="viewer">Viewer</option>
            <option value="operator">Operator</option>
            <option value="admin">Administrator</option>
          </Select>
        </Field>
        {self ? (
          <Notice tone="info">Change your own password from the My account tab, which asks for your current password and keeps this session signed in.</Notice>
        ) : (
          <>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={editing ? "New password" : "Password"} required={!editing} htmlFor="ac-pass" error={errors.password} hint="At least 10 characters with letters and numbers.">
            <Input id="ac-pass" type={shown ? "text" : "password"} value={v.password} onChange={(e) => set("password", e.target.value)} autoComplete="new-password" className="font-mono" />
          </Field>
          <Field label="Confirm password" required={!editing} htmlFor="ac-confirm" error={errors.confirm}>
            <Input id="ac-confirm" type={shown ? "text" : "password"} value={v.confirm} onChange={(e) => set("confirm", e.target.value)} autoComplete="new-password" className="font-mono" />
          </Field>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <Button
            variant="secondary"
            size="sm"
            icon={<Wand2 className="size-3.5" />}
            onClick={() => {
              const pw = generatePassword();
              setV((s) => ({ ...s, password: pw, confirm: pw }));
              setShown(true);
            }}
          >
            Generate strong password
          </Button>
          <Checkbox checked={shown} onChange={setShown} label="Show password" />
        </div>
          </>
        )}
        {editing && !self && <Checkbox checked={v.is_active} onChange={(x) => set("is_active", x)} label="Account active (inactive accounts cannot sign in and their sessions are revoked)" />}
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={busy}>
            {editing ? "Save changes" : "Create account"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export function AdminsTab() {
  const { user } = useAuth();
  const accounts = useAsync((signal) => api.get<User[]>("/api/admins", undefined, signal), []);
  const [modal, setModal] = useState<{ open: boolean; editing: User | null; key: number }>({ open: false, editing: null, key: 0 });
  const [deleting, setDeleting] = useState<User | null>(null);
  const [busy, setBusy] = useState(false);

  const open = (editing: User | null) => setModal((m) => ({ open: true, editing, key: m.key + 1 }));
  const remove = async () => {
    if (!deleting) return;
    setBusy(true);
    try {
      await api.del(`/api/admins/${deleting.id}`);
      toast.success(`Account ${deleting.username} deleted.`);
      setDeleting(null);
      accounts.reload();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };
  const toggleActive = async (account: User) => {
    try {
      await api.patch<User>(`/api/admins/${account.id}`, { is_active: !account.is_active });
      toast.success(`${account.username} ${account.is_active ? "deactivated" : "reactivated"}.`);
      accounts.reload();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  };

  const list = accounts.data ?? [];
  const activeAdmins = list.filter((a) => a.role === "admin" && a.is_active).length;

  return (
    <Card>
      <CardHeader
        title="Accounts and roles"
        subtitle={`${list.length} account${list.length === 1 ? "" : "s"} · ${activeAdmins} active administrator${activeAdmins === 1 ? "" : "s"}. At least one active administrator is always required.`}
        actions={
          <Button variant="primary" icon={<UserPlus className="size-3.5" />} onClick={() => open(null)}>
            New account
          </Button>
        }
      />
      {accounts.error && !accounts.data ? (
        <ErrorState message={accounts.error} onRetry={accounts.reload} />
      ) : !accounts.data ? (
        <SkeletonRows rows={4} />
      ) : list.length === 0 ? (
        <EmptyState title="No accounts" action={<Button icon={<Plus className="size-3.5" />} onClick={() => open(null)}>Create account</Button>} />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Username</Th>
              <Th>Display name</Th>
              <Th>Role</Th>
              <Th>Status</Th>
              <Th>Last sign-in</Th>
              <Th>Created</Th>
              <Th className="text-right">Actions</Th>
            </tr>
          </thead>
          <tbody>
            {list.map((account) => {
              const self = account.id === user?.id;
              return (
                <tr key={account.id}>
                  <Td>
                    <span className="flex items-center gap-2">
                      <Mono className="text-ink-50">{account.username}</Mono>
                      {self && <Badge tone="muted">you</Badge>}
                    </span>
                  </Td>
                  <Td>{account.display_name || <span className="text-ink-400">—</span>}</Td>
                  <Td>
                    <RoleBadge role={account.role} />
                  </Td>
                  <Td>
                    <Badge tone={account.is_active ? "signal" : "muted"} dot>
                      {account.is_active ? "Active" : "Inactive"}
                    </Badge>
                  </Td>
                  <Td className="whitespace-nowrap text-ink-300" >
                    <span title={fmt.dateTime(account.last_login_at)}>{fmt.relative(account.last_login_at)}</span>
                  </Td>
                  <Td className="font-mono text-[12.5px] whitespace-nowrap text-ink-300">{fmt.date(account.created_at)}</Td>
                  <Td className="text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-1">
                      <IconButton label={`Edit ${account.username}`} onClick={() => open(account)}>
                        <Pencil className="size-3.5" />
                      </IconButton>
                      {!self && (
                        <>
                          <Button size="sm" variant="ghost" onClick={() => toggleActive(account)}>
                            {account.is_active ? "Deactivate" : "Reactivate"}
                          </Button>
                          <IconButton label={`Delete ${account.username}`} onClick={() => setDeleting(account)}>
                            <Trash2 className="size-3.5 text-fault-400" />
                          </IconButton>
                        </>
                      )}
                    </div>
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      )}
      <div className="flex items-start gap-2 border-t border-ink-700 px-5 py-3 text-[12.5px] text-ink-400">
        <KeyRound className="mt-0.5 size-3.5 shrink-0" />
        Passwords are stored as salted scrypt hashes. Resetting a password signs that account out everywhere. Changes are recorded in the audit log.
      </div>
      {modal.open && <AccountModal key={modal.key} open={modal.open} editing={modal.editing} self={modal.editing?.id === user?.id} onClose={() => setModal((m) => ({ ...m, open: false }))} onSaved={accounts.reload} />}
      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={remove}
        busy={busy}
        title={`Delete ${deleting?.username ?? "account"}?`}
        confirmLabel="Delete account"
        message="The account and its sessions are removed. Existing audit entries keep the username for accountability. Consider deactivating instead if access may be needed again."
      />
    </Card>
  );
}
