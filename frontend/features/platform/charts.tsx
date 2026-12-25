"use client";

import { useId, useState } from "react";

import { cn } from "@/lib/utils";

/** Categorical slot 1 (validated reference palette): one series, so one hue, no legend. */
const SERIES = "#257de0";
const fmt = new Intl.NumberFormat("en-IN");

/** A clean axis maximum and ticks (0 … max) for counts. */
function niceTicks(max: number, count = 4): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(
    1,
    [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag,
  );
  const top = Math.ceil(max / step) * step;
  return Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
}

export type Datum = {
  key: string;
  label: string;
  value: number;
  detail?: string;
};

function TableView({
  caption,
  data,
  valueLabel,
}: {
  caption: string;
  data: Datum[];
  valueLabel: string;
}) {
  return (
    <details className="mt-3 text-sm">
      <summary className="cursor-pointer text-xs font-medium text-text-muted hover:text-text">
        View as table
      </summary>
      <table className="mt-2 w-full text-left">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="text-xs text-text-muted">
            <th className="py-1 font-medium">Item</th>
            <th className="py-1 text-right font-medium">{valueLabel}</th>
          </tr>
        </thead>
        <tbody>
          {data.map((d) => (
            <tr key={d.key} className="border-t border-border">
              <td className="py-1">{d.label}</td>
              <td className="tabular py-1 text-right">{fmt.format(d.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/**
 * Vertical columns for a count over time. Values on the latest and the highest column only;
 * the rest are read from the axis or the hover/focus tooltip.
 */
export function ColumnChart({
  data,
  caption,
  valueLabel,
  height = 180,
}: {
  data: Datum[];
  caption: string;
  valueLabel: string;
  height?: number;
}) {
  const [active, setActive] = useState<string | null>(null);
  const ticks = niceTicks(Math.max(...data.map((d) => d.value), 0));
  const top = ticks[ticks.length - 1]!;
  const peak = data.reduce(
    (m, d) => (d.value > m.value ? d : m),
    data[0] ?? { key: "", value: 0 },
  );
  const last = data[data.length - 1];
  const id = useId();

  return (
    <figure aria-labelledby={id}>
      <figcaption id={id} className="sr-only">
        {caption}
      </figcaption>
      <div className="flex gap-2">
        {/* y-axis */}
        <div
          className="relative w-7 shrink-0 text-right text-[11px] text-text-muted"
          style={{ height }}
          aria-hidden
        >
          {ticks.map((t) => (
            <span
              key={t}
              className="tabular absolute right-0"
              style={{
                bottom: `${(t / top) * 100}%`,
                transform: "translateY(50%)",
              }}
            >
              {fmt.format(t)}
            </span>
          ))}
        </div>
        <div className="min-w-0 flex-1">
          <div className="relative" style={{ height }}>
            {/* recessive grid */}
            {ticks.map((t) => (
              <div
                key={t}
                aria-hidden
                className="absolute inset-x-0 border-t border-border/70"
                style={{ bottom: `${(t / top) * 100}%` }}
              />
            ))}
            <div
              className="absolute inset-0 flex items-end gap-0.5"
              role="list"
            >
              {data.map((d) => {
                const pct = top ? (d.value / top) * 100 : 0;
                const showValue =
                  d.value > 0 && (d.key === last?.key || d.key === peak.key);
                const isActive = active === d.key;
                return (
                  <div
                    key={d.key}
                    role="listitem"
                    tabIndex={0}
                    aria-label={`${d.label}: ${fmt.format(d.value)} ${valueLabel.toLowerCase()}`}
                    onMouseEnter={() => setActive(d.key)}
                    onMouseLeave={() => setActive(null)}
                    onFocus={() => setActive(d.key)}
                    onBlur={() => setActive(null)}
                    className="group relative flex h-full flex-1 cursor-default items-end justify-center rounded-sm outline-none hover:bg-text/[0.03] focus-visible:ring-2 focus-visible:ring-info"
                  >
                    <div
                      className={cn(
                        "w-full max-w-10 rounded-t transition-opacity",
                        active && !isActive && "opacity-50",
                      )}
                      style={{
                        height: `${pct}%`,
                        minHeight: d.value > 0 ? 3 : 0,
                        backgroundColor: SERIES,
                      }}
                    />
                    {showValue && !isActive && (
                      <span
                        className="tabular absolute text-xs font-semibold"
                        style={{ bottom: `calc(${pct}% + 4px)` }}
                      >
                        {fmt.format(d.value)}
                      </span>
                    )}
                    {isActive && (
                      <span
                        role="tooltip"
                        className="absolute z-10 whitespace-nowrap rounded-md bg-obsidian px-2.5 py-1.5 text-xs text-cloud shadow-lg"
                        style={{ bottom: `calc(${pct}% + 8px)` }}
                      >
                        <span className="block font-semibold">{d.label}</span>
                        <span className="tabular">
                          {fmt.format(d.value)} {valueLabel.toLowerCase()}
                        </span>
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
          {/* x-axis */}
          <div
            className="mt-1.5 flex gap-0.5 text-[11px] text-text-muted"
            aria-hidden
          >
            {data.map((d) => (
              <span key={d.key} className="flex-1 truncate text-center">
                {d.label.split(" ")[0]}
              </span>
            ))}
          </div>
        </div>
      </div>
      <TableView caption={caption} data={data} valueLabel={valueLabel} />
    </figure>
  );
}

/** Horizontal bars for comparing a few categories; the value sits at each bar's tip. */
export function BarChart({
  data,
  caption,
  valueLabel,
  renderLabel,
}: {
  data: Datum[];
  caption: string;
  valueLabel: string;
  renderLabel?: (d: Datum) => React.ReactNode;
}) {
  const [active, setActive] = useState<string | null>(null);
  const max = Math.max(...data.map((d) => d.value), 1);
  const total = data.reduce((sum, d) => sum + d.value, 0);
  const id = useId();

  return (
    <figure aria-labelledby={id}>
      <figcaption id={id} className="sr-only">
        {caption}
      </figcaption>
      <ul className="space-y-2.5">
        {data.map((d) => {
          const isActive = active === d.key;
          const share = total ? Math.round((d.value / total) * 100) : 0;
          return (
            <li
              key={d.key}
              tabIndex={0}
              aria-label={`${d.label}: ${fmt.format(d.value)} (${share}%)`}
              onMouseEnter={() => setActive(d.key)}
              onMouseLeave={() => setActive(null)}
              onFocus={() => setActive(d.key)}
              onBlur={() => setActive(null)}
              className="relative grid grid-cols-[7rem_1fr] items-center gap-3 rounded-md px-1 py-0.5 outline-none hover:bg-text/[0.03] focus-visible:ring-2 focus-visible:ring-info"
            >
              <span className="truncate text-sm">
                {renderLabel ? renderLabel(d) : d.label}
              </span>
              <span className="flex items-center gap-2">
                <span
                  className={cn(
                    "h-3 rounded-r transition-opacity",
                    active && !isActive && "opacity-50",
                  )}
                  style={{
                    width: `${(d.value / max) * 100}%`,
                    minWidth: d.value > 0 ? 3 : 0,
                    backgroundColor: SERIES,
                  }}
                />
                <span className="tabular text-sm font-semibold">
                  {fmt.format(d.value)}
                </span>
              </span>
              {isActive && (
                <span
                  role="tooltip"
                  className="absolute right-0 top-full z-10 mt-1 whitespace-nowrap rounded-md bg-obsidian px-2.5 py-1.5 text-xs text-cloud shadow-lg"
                >
                  <span className="font-semibold">{d.label}</span> ·{" "}
                  {fmt.format(d.value)} {valueLabel.toLowerCase()} ({share}%)
                  {d.detail && (
                    <span className="block text-cloud/70">{d.detail}</span>
                  )}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      <TableView caption={caption} data={data} valueLabel={valueLabel} />
    </figure>
  );
}
