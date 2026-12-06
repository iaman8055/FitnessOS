"use client";

import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type PeakHours = S["PeakHoursOut"];
export type HeatCell = S["HeatCell"];
export type CrowdInsights = S["CrowdInsightsOut"];
export type RangeDays = 7 | 28 | 56 | 84 | 182;

export const RANGES: { days: RangeDays; label: string }[] = [
  { days: 7, label: "Last 7 days" },
  { days: 28, label: "Last 4 weeks" },
  { days: 56, label: "Last 8 weeks" },
  { days: 84, label: "Last 12 weeks" },
  { days: 182, label: "Last 6 months" },
];

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const WEEKDAYS_LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export const analyticsError = (e: unknown) =>
  e instanceof ApiError ? (e.isFeatureLocked ? "Peak-hour analytics are part of the biometric attendance feature, which isn't in this gym's plan." : e.detail) : "Something went wrong. Try again.";

export function usePeakHours(days: RangeDays, branchId?: string, enabled = true) {
  return useQuery({
    queryKey: ["gym", "attendance", "peak-hours", days, branchId ?? null],
    enabled,
    retry: false,
    refetchInterval: 120_000,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/analytics/peak-hours", { params: { query: { days, branch_id: branchId } } })),
  });
}

export function useCrowdInsights() {
  return useQuery({
    queryKey: ["me", "crowd-insights"],
    retry: false,
    refetchInterval: 300_000,
    queryFn: async () => unwrap(await api.GET("/api/v1/me/crowd-insights")),
  });
}

/** "6 am", "12 pm", "9 pm". */
export function hourLabel(h: number, short = false): string {
  const suffix = h < 12 ? "am" : "pm";
  const n = h % 12 === 0 ? 12 : h % 12;
  return short ? `${n}${suffix[0]}` : `${n} ${suffix}`;
}

export function hourRange(h: number): string {
  return `${hourLabel(h)}–${hourLabel((h + 1) % 24)}`;
}

export const fmtAvg = (v: number) => (v >= 10 ? Math.round(v).toString() : v.toFixed(1).replace(/\.0$/, ""));
