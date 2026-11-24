import type { ReactNode } from "react";

export const CHART = {
  grid: "#21262a",
  axis: "#6b747b",
  signal: "#c5f277",
  info: "#6cc4d9",
  warn: "#f2b84b",
  muted: "#98a1a7",
  fault: "#ef6a5e",
};

export const axisProps = {
  stroke: CHART.axis,
  tick: { fill: CHART.axis, fontSize: 11 },
  tickLine: false,
  axisLine: { stroke: CHART.grid },
} as const;

export function ChartTooltip({ active, payload, label, labelFormatter }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string | number; labelFormatter?: (label: string | number) => ReactNode }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border border-ink-600 bg-ink-850 px-3 py-2 text-[12px] shadow-lg">
      {label !== undefined && <p className="mb-1 font-mono text-ink-300">{labelFormatter ? labelFormatter(label) : label}</p>}
      {payload.map((p) => (
        <p key={p.name} className="flex items-center gap-2 text-ink-100">
          <span className="size-2 rounded-full" style={{ background: p.color }} />
          {p.name}
          <span className="tabular ml-auto pl-4 font-mono">{p.value}</span>
        </p>
      ))}
    </div>
  );
}

/** Horizontal bar list — compact and readable for categorical counts. */
export function BarList({ rows, color = CHART.signal, empty = "No data in this window." }: { rows: { label: ReactNode; value: number; key: string }[]; color?: string; empty?: string }) {
  if (!rows.length) return <p className="py-6 text-center text-[13px] text-ink-400">{empty}</p>;
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul className="space-y-2.5">
      {rows.map((row) => (
        <li key={row.key}>
          <div className="mb-1 flex items-center justify-between text-[12.5px]">
            <span className="truncate text-ink-200">{row.label}</span>
            <span className="tabular font-mono text-ink-300">{row.value.toLocaleString()}</span>
          </div>
          <div className="h-1.5 rounded-full bg-ink-800">
            <div className="h-full rounded-full transition-[width] duration-300" style={{ width: `${(row.value / max) * 100}%`, background: color }} />
          </div>
        </li>
      ))}
    </ul>
  );
}
