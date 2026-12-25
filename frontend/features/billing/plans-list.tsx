"use client";

import { Layers, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PageHeader } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { EmptyState } from "@/components/states/empty-state";
import { QuoteLoader } from "@/components/states/quote-loader";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { ApiError } from "@/lib/api/errors";
import { humanize, statusTone } from "@/lib/format";
import { formatMoney, INTERVAL_LABEL } from "@/lib/money";

import { useCreatePlan, usePlans } from "./api";

export function PlansList() {
  const { data, error, isPending, refetch } = usePlans();
  const [creating, setCreating] = useState(false);

  return (
    <div className="space-y-5">
      <PageHeader
        title="SaaS plans"
        description="What each plan costs and which features and limits it grants. Changes apply to subscribed gyms immediately."
        actions={
          <Button onClick={() => setCreating(true)}>
            <Plus aria-hidden /> New plan
          </Button>
        }
      />
      {isPending ? (
        <QuoteLoader label="Loading plans" />
      ) : error ? (
        <ErrorState
          error={error}
          title="Couldn't load plans"
          onRetry={() => void refetch()}
        />
      ) : data.length === 0 ? (
        <EmptyState
          icon={Layers}
          title="No plans yet"
          description="Create a plan, set its features and add a price, then activate it."
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((p) => {
            const active = p.prices.filter((x) => x.active);
            const enabled = p.features.filter((f) => f.enabled).length;
            return (
              <Link
                key={p.id}
                href={`/platform/plans/${p.id}`}
                className="group"
              >
                <Card className="h-full transition-colors group-hover:border-lime-strong/50">
                  <CardHeader>
                    <div className="flex items-center justify-between gap-2">
                      <CardTitle>{p.name}</CardTitle>
                      <Badge
                        tone={
                          p.status === "active"
                            ? "success"
                            : statusTone(p.status)
                        }
                      >
                        {humanize(p.status)}
                      </Badge>
                    </div>
                    <CardDescription>
                      {p.code} ·{" "}
                      {p.trial_days ? `${p.trial_days}-day trial` : "no trial"}{" "}
                      {p.is_public ? "" : "· private"}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-2 text-sm">
                    {active.length === 0 ? (
                      <p className="text-text-muted">No active price</p>
                    ) : (
                      active.map((x) => (
                        <p key={x.id}>
                          <span className="tabular font-semibold">
                            {formatMoney(x.amount_minor, x.currency)}
                          </span>{" "}
                          <span className="text-text-muted">
                            {INTERVAL_LABEL[x.billing_interval]}
                          </span>
                        </p>
                      ))
                    )}
                    <p className="text-text-muted">
                      {enabled} features on · {p.subscribers} gym
                      {p.subscribers === 1 ? "" : "s"} subscribed
                    </p>
                  </CardContent>
                </Card>
              </Link>
            );
          })}
        </div>
      )}
      <CreatePlanDialog open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}

function CreatePlanDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const create = useCreatePlan();
  const router = useRouter();
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="New plan"
      description="Plans start as drafts. Gyms can only be moved to active plans."
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          create.mutate(
            {
              code: String(f.get("code")).trim(),
              name: String(f.get("name")).trim(),
              trial_days: Number(f.get("trial_days") || 0),
              is_public: true,
              sort_order: 0,
            },
            { onSuccess: (plan) => router.push(`/platform/plans/${plan.id}`) },
          );
        }}
      >
        {create.error && (
          <Alert tone="danger">
            {create.error instanceof ApiError
              ? create.error.detail
              : "Couldn't create the plan."}
          </Alert>
        )}
        <FormField
          label="Name"
          name="name"
          required
          minLength={2}
          placeholder="Growth"
        />
        <FormField
          label="Code"
          name="code"
          required
          pattern="[a-z0-9]+(-[a-z0-9]+)*"
          hint="Stable identifier, e.g. growth"
        />
        <FormField
          label="Trial days"
          name="trial_days"
          type="number"
          min={0}
          max={90}
          defaultValue={14}
        />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={create.isPending}>
            {create.isPending ? "Creating…" : "Create plan"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
