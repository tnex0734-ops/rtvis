import { useState, type FormEvent } from "react";
import { ApiError } from "../lib/api";
import type { AuthorizationStatus, Person } from "../lib/types";
import { Button, Checkbox, Field, Input, Notice, Select, Textarea } from "./ui";

export interface PersonFormValues {
  full_name: string;
  roll_number: string;
  department: string;
  email: string;
  notes: string;
  authorization_status: AuthorizationStatus;
  notice_provided: boolean;
  consent_reference: string;
  is_active: boolean;
}

export function personToForm(p?: Person | null): PersonFormValues {
  return {
    full_name: p?.full_name ?? "",
    roll_number: p?.roll_number ?? "",
    department: p?.department ?? "",
    email: p?.email ?? "",
    notes: p?.notes ?? "",
    authorization_status: p?.authorization_status ?? "pending",
    notice_provided: p?.notice_provided ?? false,
    consent_reference: p?.consent_reference ?? "",
    is_active: p?.is_active ?? true,
  };
}

function validate(v: PersonFormValues): Record<string, string> {
  const errors: Record<string, string> = {};
  if (v.full_name.trim().length < 2) errors.full_name = "Enter the person's full name.";
  if (!/^[A-Za-z0-9][A-Za-z0-9/_.-]{0,63}$/.test(v.roll_number.trim())) errors.roll_number = "Use letters, digits, '/', '_', '.' or '-' (max 64).";
  if (v.email.trim() && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email.trim())) errors.email = "Enter a valid email address.";
  if (v.authorization_status === "authorized") {
    if (!v.notice_provided) errors.notice_provided = "Confirm the person received the privacy notice before authorizing.";
    if (!v.consent_reference.trim()) errors.consent_reference = "Record the consent or authorization reference.";
  }
  return errors;
}

export function PersonForm({ initial, departments, submitLabel, onSubmit, onCancel, editing }: { initial: PersonFormValues; departments: string[]; submitLabel: string; onSubmit: (values: PersonFormValues) => Promise<void>; onCancel?: () => void; editing?: boolean }) {
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof PersonFormValues>(key: K, value: PersonFormValues[K]) => setValues((v) => ({ ...v, [key]: value }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const found = validate(values);
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      await onSubmit(values);
    } catch (error) {
      if (error instanceof ApiError) {
        setFormError(error.detail);
        const fieldErrors: Record<string, string> = {};
        error.fields.forEach((f) => f.field && (fieldErrors[f.field] = f.message));
        if (error.status === 409) fieldErrors.roll_number = error.detail;
        setErrors(fieldErrors);
      } else setFormError("Could not save. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate className="space-y-5">
      {formError && <Notice tone="fault">{formError}</Notice>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name" required htmlFor="pf-name" error={errors.full_name}>
          <Input id="pf-name" value={values.full_name} onChange={(e) => set("full_name", e.target.value)} maxLength={160} />
        </Field>
        <Field label="Roll number" required htmlFor="pf-roll" error={errors.roll_number} hint="Unique. Stored in upper case.">
          <Input id="pf-roll" value={values.roll_number} onChange={(e) => set("roll_number", e.target.value.toUpperCase())} maxLength={64} className="font-mono" />
        </Field>
        <Field label="Department" htmlFor="pf-dept">
          <Input id="pf-dept" list="pf-departments" value={values.department} onChange={(e) => set("department", e.target.value)} maxLength={120} />
          <datalist id="pf-departments">
            {departments.map((d) => (
              <option key={d} value={d} />
            ))}
          </datalist>
        </Field>
        <Field label="Email" htmlFor="pf-email" error={errors.email}>
          <Input id="pf-email" type="email" value={values.email} onChange={(e) => set("email", e.target.value)} maxLength={160} />
        </Field>
      </div>
      <Field label="Profile notes" htmlFor="pf-notes" hint="Administrative notes only. Do not record judgements about behaviour.">
        <Textarea id="pf-notes" value={values.notes} onChange={(e) => set("notes", e.target.value)} maxLength={2000} />
      </Field>

      <fieldset className="space-y-4 rounded-lg border border-ink-700 bg-ink-850 p-4">
        <legend className="px-1 font-mono text-[11px] tracking-[0.14em] text-ink-300 uppercase">Notice, consent & authorization</legend>
        <Field label="Authorization status" htmlFor="pf-auth" hint="Only authorized people can be enrolled and matched. Revoking removes their templates from matching immediately.">
          <Select id="pf-auth" value={values.authorization_status} onChange={(e) => set("authorization_status", e.target.value as AuthorizationStatus)}>
            <option value="pending">Pending — not used for recognition</option>
            <option value="authorized">Authorized — may be enrolled and matched</option>
            <option value="revoked">Revoked — templates disabled</option>
          </Select>
        </Field>
        <div>
          <Checkbox checked={values.notice_provided} onChange={(v) => set("notice_provided", v)} label="The person received the privacy notice describing face recognition, retention and their rights." />
          {errors.notice_provided && <p className="mt-1 text-[12px] text-fault-300">{errors.notice_provided}</p>}
        </div>
        <Field label="Consent / authorization reference" htmlFor="pf-consent" error={errors.consent_reference} hint="e.g. signed form ID, policy reference or ticket number.">
          <Input id="pf-consent" value={values.consent_reference} onChange={(e) => set("consent_reference", e.target.value)} maxLength={255} />
        </Field>
        {editing && <Checkbox checked={values.is_active} onChange={(v) => set("is_active", v)} label="Active record (inactive people are excluded from matching)" />}
      </fieldset>

      <div className="flex justify-end gap-2">
        {onCancel && (
          <Button variant="ghost" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
        )}
        <Button type="submit" variant="primary" loading={busy}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}

export function formToPayload(v: PersonFormValues, editing = false) {
  const payload: Record<string, unknown> = {
    full_name: v.full_name.trim(),
    roll_number: v.roll_number.trim().toUpperCase(),
    department: v.department.trim() || null,
    email: v.email.trim() || null,
    notes: v.notes.trim() || null,
    authorization_status: v.authorization_status,
    notice_provided: v.notice_provided,
    consent_reference: v.consent_reference.trim() || null,
  };
  if (editing) payload.is_active = v.is_active;
  return payload;
}
