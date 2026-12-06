import { Check, Minus } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

import type { Entitlement, Feature } from "./api";

/** Features grouped as limits (with usage meters) and on/off features. */
export function EntitlementsTable({ entitlements, catalog }: { entitlements: Entitlement[]; catalog: Feature[] }) {
  const byKey = Object.fromEntries(catalog.map((f) => [f.key, f]));
  const limits = entitlements.filter((e) => byKey[e.key]?.kind === "limit");
  const toggles = entitlements.filter((e) => byKey[e.key]?.kind === "boolean");
  return (
    <div className="space-y-5">
      <ul className="grid gap-3 sm:grid-cols-2">
        {limits.map((e) => {
          const f = byKey[e.key]!;
          const used = e.used ?? 0;
          const pct = e.limit ? Math.min(100, Math.round((used / e.limit) * 100)) : 0;
          return (
            <li key={e.key} className="rounded-md border border-border p-3">
              <div className="flex items-center justify-between gap-2 text-sm">
                <span className="font-medium">{f.name}</span>
                {e.source === "override" && <Badge tone="warning">Override</Badge>}
              </div>
              <p className="tabular mt-1 text-sm">
                {used} / {!e.enabled ? "not included" : e.limit === null ? "unlimited" : e.limit}
                {f.unit && e.enabled && <span className="text-text-muted"> {f.unit}</span>}
              </p>
              {e.enabled && e.limit !== null && (
                <div
                  className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-muted"
                  role="meter"
                  aria-label={`${f.name} usage`}
                  aria-valuemin={0}
                  aria-valuemax={e.limit}
                  aria-valuenow={used}
                >
                  <div className={cn("h-full rounded-full", pct >= 100 ? "bg-danger" : pct >= 80 ? "bg-warning" : "bg-lime-strong")} style={{ width: `${pct}%` }} />
                </div>
              )}
            </li>
          );
        })}
      </ul>
      <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
        {toggles.map((e) => {
          const f = byKey[e.key]!;
          return (
            <li key={e.key} className="flex items-center gap-2 text-sm">
              {e.enabled ? <Check aria-hidden className="size-4 text-success" /> : <Minus aria-hidden className="size-4 text-text-muted" />}
              <span className={e.enabled ? "" : "text-text-muted"}>{f.name}</span>
              <span className="sr-only">{e.enabled ? "included" : "not included"}</span>
              {e.source === "override" && <Badge tone="warning">Override</Badge>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
