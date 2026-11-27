import { Plus, RotateCcw, Save, X } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { Badge, Button, Card, CardHeader, Field, Input, Notice, Select, Switch } from "../../components/ui";
import { api, ApiError, errorMessage } from "../../lib/api";
import { COCO_CLASSES } from "../../lib/coco";
import { className, PRIORITY_CLASSES } from "../../lib/format";
import type { SettingSchema, SettingsResponse, WeaponClassOption } from "../../lib/types";

type DraftValue = string | boolean | string[];
type Draft = Record<string, DraftValue>;

/** Keys rendered with a slider next to the numeric input (0–1 scores). */
const SLIDER_KEYS = new Set(["recognition_threshold", "detection_confidence"]);

function toDraft(schema: SettingSchema[], values: Record<string, unknown>): Draft {
  const draft: Draft = {};
  for (const item of schema) {
    const value = values[item.key] ?? item.value;
    if (item.type === "bool") draft[item.key] = Boolean(value);
    else if (item.type === "list" || item.type === "weapon_list") draft[item.key] = Array.isArray(value) ? (value as string[]) : [];
    else draft[item.key] = value === null || value === undefined ? "" : String(value);
  }
  return draft;
}

function sameValue(item: SettingSchema, draft: DraftValue, saved: unknown): boolean {
  if (item.type === "list" || item.type === "weapon_list") return JSON.stringify(draft) === JSON.stringify(saved ?? []);
  if (item.type === "bool") return draft === Boolean(saved);
  return Number(draft) === Number(saved);
}

function validate(item: SettingSchema, value: DraftValue): string | null {
  if (item.type === "float" || item.type === "int") {
    const text = String(value).trim();
    if (text === "" || Number.isNaN(Number(text))) return "Enter a number.";
    const n = Number(text);
    if (item.type === "int" && !Number.isInteger(n)) return "Enter a whole number.";
    if (item.minimum !== null && item.minimum !== undefined && n < item.minimum) return `Minimum is ${item.minimum}.`;
    if (item.maximum !== null && item.maximum !== undefined && n > item.maximum) return `Maximum is ${item.maximum}.`;
  }
  if (item.type === "list" && Array.isArray(value) && value.length === 0) return "Select at least one class.";
  if (item.type === "weapon_list" && Array.isArray(value) && value.length === 0) return "Select at least one weapon class, or turn detection off.";
  return null;
}

function stepFor(item: SettingSchema): number {
  if (item.type === "int") return 1;
  if (item.maximum !== null && item.maximum !== undefined && item.maximum <= 1) return 0.01;
  return 0.5;
}

// ------------------------------------------------------------------ class picker

function ClassPicker({ value, onChange, disabled }: { value: string[]; onChange: (v: string[]) => void; disabled?: boolean }) {
  const [candidate, setCandidate] = useState("");
  const available = COCO_CLASSES.filter((c) => !value.includes(c));
  const add = (name: string) => {
    if (!name || value.includes(name)) return;
    onChange([...value, name]);
    setCandidate("");
  };
  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap gap-1.5" aria-label="Selected object classes">
        {value.map((name) => {
          const locked = name === "person";
          return (
            <span
              key={name}
              className="inline-flex items-center gap-1 rounded-md border border-ink-600 bg-ink-800 py-0.5 pr-1 pl-2 text-[12.5px] text-ink-100"
            >
              {className(name)}
              {PRIORITY_CLASSES.includes(name) && <span className="size-1.5 rounded-full bg-signal-400" title="Priority class" />}
              {!locked && !disabled ? (
                <button
                  type="button"
                  aria-label={`Remove ${className(name)}`}
                  onClick={() => onChange(value.filter((v) => v !== name))}
                  className="rounded p-0.5 text-ink-400 transition-colors duration-150 hover:bg-ink-700 hover:text-ink-50"
                >
                  <X className="size-3" />
                </button>
              ) : (
                <span className="px-1 text-[10.5px] text-ink-400">{locked ? "always" : ""}</span>
              )}
            </span>
          );
        })}
      </div>
      {!disabled && (
        <div className="flex flex-wrap gap-2">
          <Select aria-label="Add an object class" value={candidate} onChange={(e) => setCandidate(e.target.value)} className="max-w-xs">
            <option value="">Add a COCO class…</option>
            {available.map((c) => (
              <option key={c} value={c}>
                {className(c)}
              </option>
            ))}
          </Select>
          <Button variant="secondary" icon={<Plus className="size-3.5" />} onClick={() => add(candidate)} disabled={!candidate}>
            Add
          </Button>
          {PRIORITY_CLASSES.some((c) => !value.includes(c)) && (
            <Button variant="ghost" onClick={() => onChange([...value, ...PRIORITY_CLASSES.filter((c) => !value.includes(c))])}>
              Add priority classes
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

const WEAPON_FAMILIES: { key: WeaponClassOption["family"]; label: string; note?: string }[] = [
  { key: "bladed", label: "Bladed" },
  { key: "firearm", label: "Firearms" },
  { key: "generic", label: "Unspecified" },
  { key: "tool", label: "Everyday tools", note: "Off by default to avoid routine false alarms." },
];

function WeaponClassPicker({
  value,
  options,
  onChange,
  disabled,
}: {
  value: string[];
  options: WeaponClassOption[];
  onChange: (v: string[]) => void;
  disabled?: boolean;
}) {
  const selected = new Set(value);
  const toggle = (key: string) => {
    if (selected.has(key)) onChange(value.filter((item) => item !== key));
    else onChange([...value, key]);
  };
  const reset = () => onChange(options.filter((option) => option.default_enabled).map((option) => option.key));

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        {WEAPON_FAMILIES.map((family) => {
          const familyOptions = options.filter((option) => option.family === family.key);
          if (!familyOptions.length) return null;
          return (
            <fieldset key={family.key} className="rounded-md border border-ink-700 bg-ink-850/60 p-3">
              <legend className="px-1 text-[12.5px] font-semibold text-ink-100">{family.label}</legend>
              {family.note && <p className="mb-2 text-[11.5px] text-ink-400">{family.note}</p>}
              <div className="space-y-2">
                {familyOptions.map((option) => (
                  <label key={option.key} className={"flex items-start gap-2.5 text-[13px] text-ink-200" + (disabled ? " opacity-60" : " cursor-pointer")}>
                    <input
                      type="checkbox"
                      checked={selected.has(option.key)}
                      disabled={disabled}
                      onChange={() => toggle(option.key)}
                      className="mt-0.5 size-4 shrink-0 accent-[#c5f277]"
                    />
                    <span>{option.label}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          );
        })}
      </div>
      {!disabled && (
        <button type="button" className="text-[12.5px] text-info-400 underline-offset-2 hover:underline" onClick={reset}>
          Reset to defaults
        </button>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ form

export interface SettingsSection {
  title: string;
  subtitle?: ReactNode;
  keys: string[];
  footer?: ReactNode;
}

export function SettingsForm({
  data,
  sections,
  editable,
  onSaved,
  formId,
}: {
  data: SettingsResponse;
  sections: SettingsSection[];
  editable: boolean;
  onSaved: (response: SettingsResponse) => void;
  formId: string;
}) {
  const byKey = useMemo(() => Object.fromEntries(data.schema.map((s) => [s.key, s])), [data.schema]);
  // A string signature keeps the memo stable when callers pass a new `sections` array each render.
  const signature = sections.flatMap((s) => s.keys).join("|");
  const items = useMemo(
    () =>
      signature
        .split("|")
        .filter((k) => byKey[k])
        .map((k) => byKey[k]),
    [signature, byKey],
  );
  const [draft, setDraft] = useState<Draft>(() => toDraft(items, data.values));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDraft(toDraft(items, data.values));
    setErrors({});
  }, [items, data.values]);

  const dirtyKeys = items.filter((item) => !sameValue(item, draft[item.key], data.values[item.key])).map((i) => i.key);
  const set = (key: string, value: DraftValue) => setDraft((d) => ({ ...d, [key]: value }));

  const save = async () => {
    const found: Record<string, string> = {};
    for (const key of dirtyKeys) {
      const problem = validate(byKey[key], draft[key]);
      if (problem) found[key] = problem;
    }
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length) return;
    const values: Record<string, unknown> = {};
    for (const key of dirtyKeys) {
      const item = byKey[key];
      values[key] = item.type === "float" || item.type === "int" ? Number(draft[key]) : draft[key];
    }
    setSaving(true);
    try {
      const response = await api.patch<SettingsResponse>("/api/settings", { values });
      onSaved(response);
      const changed = response.changed ?? [];
      toast.success(changed.length ? `Saved: ${changed.map((k) => byKey[k]?.label ?? k).join(", ")}.` : "No changes to save.");
    } catch (error) {
      setFormError(error instanceof ApiError ? error.detail : errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const renderField = (item: SettingSchema) => {
    const value = draft[item.key];
    const id = `${formId}-${item.key}`;
    const dirty = dirtyKeys.includes(item.key);
    if (item.type === "bool") {
      return (
        <div key={item.key} className="flex items-start justify-between gap-4 py-1">
          <Switch checked={Boolean(value)} onChange={(v) => set(item.key, v)} label={item.label} description={item.description} disabled={!editable} />
          {dirty && <Badge tone="warn">Unsaved</Badge>}
        </div>
      );
    }
    if (item.type === "list" || item.type === "weapon_list") {
      return (
        <Field key={item.key} label={item.label} hint={item.description} error={errors[item.key]}>
          {item.type === "weapon_list" ? (
            <WeaponClassPicker value={value as string[]} options={item.options ?? []} onChange={(v) => set(item.key, v)} disabled={!editable} />
          ) : (
            <ClassPicker value={value as string[]} onChange={(v) => set(item.key, v)} disabled={!editable} />
          )}
        </Field>
      );
    }
    const range = `${item.minimum ?? "–"} to ${item.maximum ?? "–"}`;
    return (
      <Field
        key={item.key}
        label={item.label}
        htmlFor={id}
        error={errors[item.key]}
        hint={
          <>
            {item.description} <span className="font-mono text-ink-400">Range {range}.</span>
          </>
        }
      >
        <div className="flex items-center gap-3">
          {SLIDER_KEYS.has(item.key) && (
            <input
              type="range"
              aria-label={`${item.label} slider`}
              min={item.minimum ?? 0}
              max={item.maximum ?? 1}
              step={stepFor(item)}
              value={Number(value) || 0}
              disabled={!editable}
              onChange={(e) => set(item.key, e.target.value)}
              className="h-1.5 w-full max-w-xs cursor-pointer accent-[#c5f277] disabled:cursor-not-allowed"
            />
          )}
          <Input
            id={id}
            type="number"
            inputMode="decimal"
            min={item.minimum ?? undefined}
            max={item.maximum ?? undefined}
            step={stepFor(item)}
            value={String(value)}
            disabled={!editable}
            onChange={(e) => set(item.key, e.target.value)}
            className="tabular w-32 font-mono"
          />
          {dirty && <Badge tone="warn">Unsaved</Badge>}
        </div>
      </Field>
    );
  };

  return (
    <div className="space-y-5">
      {!editable && <Notice tone="info">Only administrators can change these settings. Values are shown read-only for your role.</Notice>}
      {formError && <Notice tone="fault">{formError}</Notice>}
      {sections.map((section) => (
        <Card key={section.title}>
          <CardHeader title={section.title} subtitle={section.subtitle} />
          <div className="space-y-5 p-5">
            {section.keys.filter((k) => byKey[k]).map((k) => renderField(byKey[k]))}
            {section.footer}
          </div>
        </Card>
      ))}
      {editable && (
        <div className="sticky bottom-0 z-10 -mx-1 flex flex-wrap items-center justify-end gap-3 rounded-lg border border-ink-700 bg-ink-900/95 px-4 py-3 backdrop-blur">
          <span className="mr-auto text-[13px] text-ink-300">
            {dirtyKeys.length ? `${dirtyKeys.length} unsaved change${dirtyKeys.length === 1 ? "" : "s"}` : "All changes saved"}
          </span>
          <Button variant="ghost" icon={<RotateCcw className="size-3.5" />} disabled={!dirtyKeys.length || saving} onClick={() => setDraft(toDraft(items, data.values))}>
            Discard
          </Button>
          <Button variant="primary" icon={<Save className="size-3.5" />} loading={saving} disabled={!dirtyKeys.length} onClick={save}>
            Save settings
          </Button>
        </div>
      )}
    </div>
  );
}
