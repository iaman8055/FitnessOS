"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type ReportScope = "gym" | "platform";
export type Catalog = S["ReportCatalogOut"];
export type ReportDef = S["ReportDefOut"];
export type ReportFilter = S["ReportFilterOut"];
export type ReportColumn = S["ReportColumnOut"];
export type ReportData = S["ReportDataOut"];
export type ReportQuery = S["ReportQuery"];
export type ExportJob = S["ExportOut"];
export type ExportFormat = ExportJob["format"];

export const reportError = (e: unknown) =>
  e instanceof ApiError ? (e.isFeatureLocked ? "This report is part of Advanced reports. Upgrade the plan to use it." : e.detail) : "Something went wrong. Try again.";

export const basePath = (scope: ReportScope) => (scope === "gym" ? "/gym/reports" : "/platform/reports");

export function useReportCatalog(scope: ReportScope) {
  return useQuery({
    queryKey: [scope, "report-catalog"],
    queryFn: async () =>
      scope === "gym" ? unwrap(await api.GET("/api/v1/gym/report-catalog")) : unwrap(await api.GET("/api/v1/platform/report-catalog")),
    staleTime: 5 * 60_000,
  });
}

export function useReportData(scope: ReportScope, key: string, query: ReportQuery, enabled: boolean) {
  return useQuery({
    queryKey: [scope, "report", key, query],
    queryFn: async () => {
      const opts = { params: { path: { key } }, body: query };
      return scope === "gym"
        ? unwrap(await api.POST("/api/v1/gym/report-catalog/{key}/query", opts))
        : unwrap(await api.POST("/api/v1/platform/report-catalog/{key}/query", opts));
    },
    enabled,
    placeholderData: keepPreviousData,
  });
}

const EXPORTS = (scope: ReportScope) => [scope, "report-exports"] as const;

export function useExports(scope: ReportScope, enabled = true) {
  return useQuery({
    queryKey: EXPORTS(scope),
    queryFn: async () =>
      scope === "gym" ? unwrap(await api.GET("/api/v1/gym/report-exports")) : unwrap(await api.GET("/api/v1/platform/report-exports")),
    enabled,
    // Poll while anything is still being prepared.
    refetchInterval: (q) => (q.state.data?.some((e) => e.status === "queued" || e.status === "running") ? 2_000 : false),
  });
}

export function useCreateExport(scope: ReportScope, key: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["ExportCreate"]) => {
      const opts = { params: { path: { key } }, body };
      return scope === "gym"
        ? unwrap(await api.POST("/api/v1/gym/report-catalog/{key}/exports", opts))
        : unwrap(await api.POST("/api/v1/platform/report-catalog/{key}/exports", opts));
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: EXPORTS(scope) }),
  });
}

export function formatBytes(n: number | null | undefined): string {
  if (!n) return "";
  return n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
}
