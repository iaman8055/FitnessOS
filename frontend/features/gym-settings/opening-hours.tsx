"use client";

import { useState } from "react";

import { Input } from "@/components/ui/input";

export const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
type Day = (typeof DAYS)[number];
const LABEL: Record<Day, string> = { mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu", fri: "Fri", sat: "Sat", sun: "Sun" };
export type Hours = Partial<Record<Day, { open: string; close: string }[]>>;

/** One open/close interval per day (covers almost every gym; split shifts can come later).
 * Calls onChange with the API shape; closed days are omitted. */
export function OpeningHoursEditor({ value, onChange }: { value: Hours; onChange: (h: Hours) => void }) {
  const [rows, setRows] = useState(() =>
    Object.fromEntries(
      DAYS.map((d) => [d, { open: value[d]?.[0]?.open ?? "06:00", close: value[d]?.[0]?.close ?? "22:00", on: Boolean(value[d]?.length) }]),
    ) as Record<Day, { open: string; close: string; on: boolean }>,
  );
  const update = (day: Day, patch: Partial<(typeof rows)[Day]>) => {
    const next = { ...rows, [day]: { ...rows[day], ...patch } };
    setRows(next);
    onChange(Object.fromEntries(DAYS.filter((d) => next[d].on).map((d) => [d, [{ open: next[d].open, close: next[d].close }]])) as Hours);
  };
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium">Opening hours</legend>
      {DAYS.map((d) => {
        const r = rows[d];
        const invalid = r.on && r.close <= r.open;
        return (
          <div key={d} className="flex flex-wrap items-center gap-2 text-sm">
            <label className="flex w-20 items-center gap-2">
              <input type="checkbox" checked={r.on} onChange={(e) => update(d, { on: e.target.checked })} className="size-4 accent-lime-strong" />
              {LABEL[d]}
            </label>
            {r.on ? (
              <>
                <Input type="time" aria-label={`${LABEL[d]} opens`} className="h-9 w-28" value={r.open} onChange={(e) => update(d, { open: e.target.value })} />
                <span className="text-text-muted">to</span>
                <Input
                  type="time"
                  aria-label={`${LABEL[d]} closes`}
                  aria-invalid={invalid || undefined}
                  className="h-9 w-28"
                  value={r.close}
                  onChange={(e) => update(d, { close: e.target.value })}
                />
                {invalid && <span className="text-xs text-danger">Must close after opening</span>}
              </>
            ) : (
              <span className="text-text-muted">Closed</span>
            )}
          </div>
        );
      })}
    </fieldset>
  );
}
