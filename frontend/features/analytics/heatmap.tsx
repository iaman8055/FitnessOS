"use client";

import { useState } from "react";

import { cn } from "@/lib/utils";

import { fmtAvg, hourLabel, hourRange, WEEKDAYS, WEEKDAYS_LONG, type HeatCell } from "./api";

export type Metric = "avg_present" | "avg_check_ins";

const METRIC_LABEL: Record<Metric, string> = {
  avg_present: "in the gym (est.)",
  avg_check_ins: "check-ins",
};

const STEPS = 5;

function step(value: number, max: number): number {
  if (value <= 0 || max <= 0) return 0;
  return Math.min(STEPS, Math.max(1, Math.ceil((value / max) * STEPS)));
}

/** Visible hour columns: the span of open or active hours, so overnight closures don't waste width. */
function hourSpan(cells: HeatCell[]): number[] {
  const used = cells.filter((c) => c.open || c.avg_check_ins > 0).map((c) => c.hour);
  if (used.length === 0) return Array.from({ length: 18 }, (_, i) => i + 5);
  const lo = Math.min(...used);
  const hi = Math.max(...used);
  return Array.from({ length: hi - lo + 1 }, (_, i) => lo + i);
}

/**
 * Weekday × hour heatmap on the sequential lime ramp (one hue, light → dark = fewer → more).
 * No numbers in cells; hover/focus a cell for its values (status line), and the table view
 * lists every value so nothing depends on colour or hovering.
 */
export function PeakHeatmap({ cells, metric, openingHoursKnown }: { cells: HeatCell[]; metric: Metric; openingHoursKnown: boolean }) {
  const hours = hourSpan(cells);
  const max = Math.max(0, ...cells.map((c) => c[metric]));
  const byKey = new Map(cells.map((c) => [`${c.weekday}-${c.hour}`, c]));
  const peak = cells.reduce<HeatCell | null>((best, c) => (c[metric] > (best?.[metric] ?? 0) ? c : best), null);
  const [active, setActive] = useState<HeatCell | null>(null);
  const shown = active ?? peak;

  return (
    <figure className="space-y-3">
      <figcaption className="sr-only">
        Average {METRIC_LABEL[metric]} by weekday and hour. {peak ? `Busiest: ${WEEKDAYS_LONG[peak.weekday]} ${hourRange(peak.hour)}.` : "No visits yet."}
      </figcaption>
      <div className="overflow-x-auto pb-1">
        <div
          className="grid min-w-[520px] gap-[2px]"
          style={{ gridTemplateColumns: `2.75rem repeat(${hours.length}, minmax(14px, 1fr))` }}
          onPointerLeave={() => setActive(null)}
        >
          <span />
          {hours.map((h) => (
            <span key={h} className="pb-1 text-center text-[11px] text-text-muted tabular">
              {h % 3 === 0 ? hourLabel(h, true) : ""}
            </span>
          ))}
          {WEEKDAYS.map((day, wd) => (
            <Row key={day} day={day}>
              {hours.map((h) => {
                const c = byKey.get(`${wd}-${h}`);
                if (!c) return <span key={h} />;
                const v = c[metric];
                const s = step(v, max);
                const closed = openingHoursKnown && !c.open && v === 0;
                return (
                  <button
                    key={h}
                    type="button"
                    aria-label={`${WEEKDAYS_LONG[wd]} ${hourRange(h)}: ${fmtAvg(v)} ${METRIC_LABEL[metric]} on average${closed ? " (closed)" : ""}`}
                    onPointerEnter={() => setActive(c)}
                    onFocus={() => setActive(c)}
                    onBlur={() => setActive(null)}
                    className={cn(
                      "h-7 rounded-[4px] outline-none focus-visible:ring-2 focus-visible:ring-ring",
                      closed && "border border-dashed border-border bg-transparent",
                      active === c && "ring-2 ring-text",
                    )}
                    style={closed ? undefined : { background: `var(--seq-${s})` }}
                  />
                );
              })}
            </Row>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p role="status" className="min-h-5 text-sm">
          {shown && shown[metric] > 0 ? (
            <>
              <span className="font-medium">
                {WEEKDAYS_LONG[shown.weekday]} {hourRange(shown.hour)}
              </span>
              <span className="text-text-muted">
                {" "}
                · {fmtAvg(shown.avg_present)} in the gym (est.) · {fmtAvg(shown.avg_check_ins)} check-ins on average
                {!active && " · busiest"}
              </span>
            </>
          ) : shown ? (
            <span className="text-text-muted">
              {WEEKDAYS_LONG[shown.weekday]} {hourRange(shown.hour)} · no visits on average
            </span>
          ) : (
            <span className="text-text-muted">No visits in this range.</span>
          )}
        </p>
        <Legend max={max} metric={metric} showClosed={openingHoursKnown} />
      </div>

      <details className="text-xs text-text-muted">
        <summary className="cursor-pointer">Show as table</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[520px] text-left">
            <thead>
              <tr>
                <th className="py-1 pr-2 font-medium">Hour</th>
                {WEEKDAYS.map((d) => (
                  <th key={d} className="py-1 text-right font-medium">
                    {d}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {hours.map((h) => (
                <tr key={h}>
                  <td className="py-0.5 pr-2">{hourRange(h)}</td>
                  {WEEKDAYS.map((d, wd) => (
                    <td key={d} className="tabular py-0.5 text-right text-text">
                      {fmtAvg(byKey.get(`${wd}-${h}`)?.[metric] ?? 0)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

function Row({ day, children }: { day: string; children: React.ReactNode }) {
  return (
    <>
      <span className="flex items-center text-xs text-text-muted">{day}</span>
      {children}
    </>
  );
}

function Legend({ max, metric, showClosed }: { max: number; metric: Metric; showClosed: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-text-muted" aria-label="Colour scale">
      <span>Avg {METRIC_LABEL[metric]}:</span>
      <span className="tabular">0</span>
      <span className="flex gap-[2px]">
        {Array.from({ length: STEPS + 1 }, (_, i) => (
          <span key={i} className="h-3 w-5 rounded-[3px]" style={{ background: `var(--seq-${i})` }} />
        ))}
      </span>
      <span className="tabular">{fmtAvg(max)}</span>
      {showClosed && (
        <span className="ml-2 flex items-center gap-1">
          <span className="h-3 w-5 rounded-[3px] border border-dashed border-border" /> Closed
        </span>
      )}
    </div>
  );
}
