"use client";

import { Download, Loader2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDateTime } from "@/lib/format";

import { formatBytes, useExports, type ExportJob, type ReportScope } from "./api";

const TONE: Record<ExportJob["status"], "info" | "success" | "danger" | "neutral"> = {
  queued: "info",
  running: "info",
  ready: "success",
  failed: "danger",
  expired: "neutral",
};

/** Your exports from the last 7 days; files can be downloaded for 24 hours. */
export function ExportsPanel({ scope, reportKey }: { scope: ReportScope; reportKey?: string }) {
  const { data, isPending } = useExports(scope);
  const items = (data ?? []).filter((e) => !reportKey || e.report_key === reportKey).slice(0, 10);
  return (
    <Card className="h-fit">
      <CardHeader>
        <CardTitle>Downloads</CardTitle>
        <CardDescription>Exports are prepared in the background and kept for 24 hours.</CardDescription>
      </CardHeader>
      <CardContent>
        {isPending ? (
          <Skeleton className="h-24" />
        ) : items.length === 0 ? (
          <p className="text-sm text-text-muted">No exports yet.</p>
        ) : (
          <ul className="space-y-2">
            {items.map((e) => (
              <li key={e.id} className="rounded-md border border-border p-2.5 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <p className="min-w-0 truncate font-medium">{e.report_title}</p>
                  <Badge tone={TONE[e.status]}>{e.format.toUpperCase()}</Badge>
                </div>
                <p className="text-xs text-text-muted">
                  {e.params.from && e.params.to ? `${e.params.from} → ${e.params.to} · ` : ""}
                  {formatDateTime(e.created_at)}
                </p>
                {e.status === "ready" && e.download_url ? (
                  <a href={e.download_url} className="mt-1 inline-flex items-center gap-1.5 text-sm font-medium text-info hover:underline">
                    <Download aria-hidden className="size-4" /> Download
                    <span className="text-xs text-text-muted">
                      {e.row_count?.toLocaleString()} rows · {formatBytes(e.size_bytes)}
                    </span>
                  </a>
                ) : e.status === "queued" || e.status === "running" ? (
                  <p className="mt-1 inline-flex items-center gap-1.5 text-xs text-text-muted">
                    <Loader2 aria-hidden className="size-3.5 animate-spin" /> Preparing…
                  </p>
                ) : e.status === "failed" ? (
                  <p className="mt-1 text-xs text-danger">{e.error}</p>
                ) : (
                  <p className="mt-1 text-xs text-text-muted">Expired. Export it again.</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
