"use client";

import { CheckCircle2, CircleAlert, CircleDashed } from "lucide-react";

import { ErrorState } from "@/components/states/error-state";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

import { useReadiness, type ReadyResponse } from "./use-readiness";

const LABELS: Record<string, string> = {
  database: "Database (PostgreSQL)",
  redis: "Cache & queue (Redis)",
  storage: "File storage (S3)",
  worker: "Background worker",
};

type Check = ReadyResponse["checks"][string];

function CheckRow({ name, check }: { name: string; check: Check }) {
  const ok = check.status === "ok";
  const informational = name === "worker";
  const tone = ok ? "success" : informational ? "warning" : "danger";
  const Icon = ok ? CheckCircle2 : informational ? CircleDashed : CircleAlert;
  const meta =
    check.latency_ms != null
      ? `${Math.round(check.latency_ms)} ms`
      : check.age_seconds != null
        ? `heartbeat ${Math.round(check.age_seconds)} s ago`
        : null;

  return (
    <li className="flex items-center gap-3 py-3">
      <Icon aria-hidden className={ok ? "size-5 text-success" : informational ? "size-5 text-warning" : "size-5 text-danger"} />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">{LABELS[name] ?? name}</p>
        {check.error && <p className="truncate text-xs text-text-muted">{check.error}</p>}
      </div>
      {meta && <span className="tabular text-xs text-text-muted">{meta}</span>}
      <Badge tone={tone}>{check.status}</Badge>
    </li>
  );
}

export function ReadinessPanel() {
  const { data, error, isPending, refetch } = useReadiness();

  if (isPending) {
    return (
      <Card aria-busy="true" aria-label="Loading system status">
        <CardHeader>
          <Skeleton className="h-6 w-48" />
          <Skeleton className="h-4 w-64" />
        </CardHeader>
        <CardContent className="space-y-3">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </CardContent>
      </Card>
    );
  }

  if (error) {
    return <ErrorState title="Can't reach the API" error={error} onRetry={() => void refetch()} />;
  }

  const healthy = data.status === "ok";
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center gap-2">
          <CardTitle>{healthy ? "All systems operational" : "Some systems are degraded"}</CardTitle>
          <Badge tone={healthy ? "success" : "danger"}>{data.status}</Badge>
        </div>
        <CardDescription>
          API v{data.version} · {data.environment} · refreshes every 15 s
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y divide-border">
          {Object.entries(data.checks).map(([name, check]) => (
            <CheckRow key={name} name={name} check={check} />
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
