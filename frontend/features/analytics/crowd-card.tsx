"use client";

import { Users } from "lucide-react";

import { cn } from "@/lib/utils";

import { hourLabel, hourRange, useCrowdInsights } from "./api";

/**
 * Member home: how busy the member's branch usually is today, hour by hour. Usual levels only
 * (relative to the branch's own busiest hour); "Live" appears only where devices record exits.
 * Hidden entirely when the gym's plan doesn't include attendance analytics.
 */
export function CrowdCard() {
  const { data, error } = useCrowdInsights();
  if (error || !data) return null;
  if (!data.available) {
    return (
      <section aria-label="Crowd times" className="rounded-lg border border-border p-4">
        <p className="flex items-center gap-2 text-sm font-semibold">
          <Users aria-hidden className="size-4 text-text-muted" /> Crowd times
        </p>
        <p className="mt-1 text-xs text-text-muted">{data.reason}</p>
      </section>
    );
  }
  const hours = data.hours.filter((h) => h.open);
  return (
    <section aria-label="Crowd times" className="space-y-3 rounded-lg border border-border p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs text-text-muted">{data.branch_name ? `Crowd at ${data.branch_name}` : "Crowd"}</p>
          <p className="font-display text-lg font-bold">{data.live_label ?? data.now_label ?? "Closed now"}</p>
        </div>
        {data.live_level ? (
          <span className="rounded-full bg-lime px-2 py-0.5 text-xs font-semibold text-obsidian">Live</span>
        ) : (
          <span className="rounded-full border border-border px-2 py-0.5 text-xs text-text-muted">Usual</span>
        )}
      </div>
      {hours.length > 0 && (
        <div>
          <div className="flex h-16 items-end gap-[2px]" role="img" aria-label={`Usually today: ${hours.map((h) => `${hourLabel(h.hour)} ${h.level}`).join(", ")}`}>
            {hours.map((h) => (
              <div
                key={h.hour}
                title={`${hourRange(h.hour)}: usually ${h.level}`}
                className={cn("flex-1 rounded-t-[4px]", h.hour === data.now_hour ? "bg-lime" : "bg-[var(--seq-3)]")}
                style={{ height: `${Math.max(6, h.relative * 100)}%` }}
              />
            ))}
          </div>
          <div className="mt-1 flex justify-between text-[11px] text-text-muted">
            <span>{hourLabel(hours[0]!.hour)}</span>
            <span>{hourLabel(hours[hours.length - 1]!.hour)}</span>
          </div>
        </div>
      )}
      {data.quiet_times_today.length > 0 && (
        <p className="text-sm">
          Usually quiet later today: <span className="font-semibold">{data.quiet_times_today.map((h) => hourLabel(h)).join(", ")}</span>
        </p>
      )}
      <p className="text-xs text-text-muted">{data.basis}</p>
    </section>
  );
}
