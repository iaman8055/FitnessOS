"use client";

import { Gauge } from "lucide-react";

import { PageHeader } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { useMySubscription, type Feature } from "./api";
import { EntitlementsTable } from "./entitlements-table";
import { SubscriptionSummary } from "./gym-subscription-panel";
import { InvoiceTable } from "./invoices-view";

/** The owner can't call the platform feature catalog, so names come from this static copy of
 * the catalog labels (keys and kinds are authoritative from the API response). */
const NAMES: Record<string, [string, "boolean" | "limit", string | null]> = {
  "members.max": ["Members", "limit", "members"],
  "staff.max": ["Staff & trainers", "limit", "people"],
  "branches.max": ["Branches", "limit", "branches"],
  "ai_generations.monthly": ["AI plan drafts", "limit", "per month"],
  audit_log: ["Activity log", "boolean", null],
  custom_roles: ["Custom staff roles", "boolean", null],
  workouts: ["Workout plans", "boolean", null],
  nutrition: ["Nutrition", "boolean", null],
  ai_plans: ["AI personalisation", "boolean", null],
  biometric_attendance: ["Biometric attendance", "boolean", null],
  community: ["Community", "boolean", null],
  whatsapp: ["WhatsApp", "boolean", null],
  advanced_reports: ["Advanced reports", "boolean", null],
};

export function MyPlanView() {
  const { data, error, isPending, refetch } = useMySubscription();
  const catalog: Feature[] = (data?.entitlements ?? []).map((e) => {
    const [name, kind, unit] = NAMES[e.key] ?? [
      e.key,
      e.limit === null && !e.enabled ? "boolean" : "limit",
      null,
    ];
    return { key: e.key, name, kind, unit, description: "" };
  });
  const unpaid = data?.invoices.filter((i) => i.status === "issued") ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Plan & usage"
        description="Your FitnessOS subscription, what it includes and your invoices."
      />
      {isPending ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState
          error={error}
          title="Couldn't load your plan"
          onRetry={() => void refetch()}
        />
      ) : !data.subscription ? (
        <EmptyState
          icon={Gauge}
          title="No plan yet"
          description="Contact FitnessOS to choose a plan for your gym."
        />
      ) : (
        <>
          {unpaid.some((i) => i.overdue) && (
            <Alert tone="danger">
              An invoice is overdue. Pay it to keep full access; after the grace
              period the gym becomes read-only.
            </Alert>
          )}
          <Card>
            <CardHeader>
              <CardTitle>Current plan</CardTitle>
              <CardDescription>
                To change plans or update billing details, contact FitnessOS
                support.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <SubscriptionSummary o={data} />
              <EntitlementsTable
                entitlements={data.entitlements}
                catalog={catalog}
              />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Invoices</CardTitle>
              {unpaid.length > 0 && (
                <CardDescription>
                  Outstanding:{" "}
                  {formatMoney(
                    unpaid.reduce(
                      (sum, i) => sum + i.total_minor - i.paid_minor,
                      0,
                    ),
                    unpaid[0]!.currency,
                  )}{" "}
                  · next due {formatDate(unpaid[unpaid.length - 1]!.due_at)}
                </CardDescription>
              )}
            </CardHeader>
            <CardContent>
              {data.invoices.length === 0 ? (
                <p className="text-sm text-text-muted">No invoices yet.</p>
              ) : (
                <InvoiceTable
                  invoices={data.invoices}
                  basePath="/gym/plan/invoices"
                />
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
