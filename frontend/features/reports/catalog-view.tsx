"use client";

import { ChevronRight, Lock } from "lucide-react";
import Link from "next/link";

import { PageHeader } from "@/components/data/data";
import { ErrorState } from "@/components/states/error-state";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

import { basePath, useReportCatalog, type ReportDef, type ReportScope } from "./api";
import { ExportsPanel } from "./exports-panel";

export function ReportCatalogView({ scope }: { scope: ReportScope }) {
  const { data, error, isPending, refetch } = useReportCatalog(scope);
  const groups = new Map<string, ReportDef[]>();
  for (const r of data?.reports ?? []) groups.set(r.category, [...(groups.get(r.category) ?? []), r]);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Reports"
        description={
          scope === "gym"
            ? "Revenue, memberships, members, attendance, trainers and enquiries. Every figure is computed from the records themselves."
            : "Gyms, growth and subscription billing across the platform."
        }
      />
      {isPending ? (
        <Skeleton className="h-96" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load reports" onRetry={() => void refetch()} />
      ) : (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <div className="grid gap-4 md:grid-cols-2">
            {[...groups.entries()].map(([category, reports]) => (
              <Card key={category}>
                <CardHeader>
                  <CardTitle>{category}</CardTitle>
                </CardHeader>
                <CardContent className="space-y-1 p-2 pt-0">
                  {reports.map((r) => (
                    <Link
                      key={r.key}
                      href={`${basePath(scope)}/${r.key}`}
                      className="flex items-center gap-3 rounded-md px-3 py-2.5 hover:bg-surface-muted"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="flex items-center gap-2 text-sm font-medium">
                          {r.title}
                          {!r.available && (
                            <Badge tone="neutral">
                              <Lock aria-hidden className="size-3" /> Advanced
                            </Badge>
                          )}
                        </p>
                        <p className="text-xs text-text-muted">{r.description}</p>
                      </div>
                      <ChevronRight aria-hidden className="size-4 text-text-muted" />
                    </Link>
                  ))}
                </CardContent>
              </Card>
            ))}
          </div>
          {data.can_export && <ExportsPanel scope={scope} />}
        </div>
      )}
    </div>
  );
}
