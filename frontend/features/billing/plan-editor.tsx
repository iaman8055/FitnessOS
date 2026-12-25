"use client";

import { ArrowLeft, Plus } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Table, Td, Th } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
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
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/errors";
import { formatDate, humanize } from "@/lib/format";
import { formatMoney, INTERVAL_LABEL, parseMoney } from "@/lib/money";

import {
  useAddPrice,
  useDeactivatePrice,
  useFeatures,
  usePlan,
  useSetPlanFeatures,
  useUpdatePlan,
  type Feature,
  type Plan,
  type PlanFeature,
} from "./api";

const errorText = (e: unknown) =>
  e instanceof ApiError ? e.detail : "Something went wrong. Try again.";

export function PlanEditor({ planId }: { planId: string }) {
  const plan = usePlan(planId);
  const features = useFeatures();

  if (plan.isPending || features.isPending)
    return <QuoteLoader label="Loading plan" />;
  if (plan.error)
    return (
      <ErrorState
        error={plan.error}
        title="Couldn't load the plan"
        onRetry={() => void plan.refetch()}
      />
    );
  if (features.error)
    return (
      <ErrorState
        error={features.error}
        title="Couldn't load the feature catalog"
      />
    );

  return (
    <div className="space-y-6">
      <Link
        href="/platform/plans"
        className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline"
      >
        <ArrowLeft aria-hidden className="size-4" /> Plans
      </Link>
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-bold">{plan.data.name}</h1>
        <Badge tone={plan.data.status === "active" ? "success" : "neutral"}>
          {humanize(plan.data.status)}
        </Badge>
        <span className="text-sm text-text-muted">
          {plan.data.subscribers} gym{plan.data.subscribers === 1 ? "" : "s"}{" "}
          subscribed
        </span>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <DetailsCard plan={plan.data} />
        <PricesCard plan={plan.data} />
      </div>
      {/* Remount when the saved plan changes so the grid resets to server state. */}
      <FeaturesCard
        key={JSON.stringify(plan.data.features)}
        plan={plan.data}
        catalog={features.data}
      />
    </div>
  );
}

function DetailsCard({ plan }: { plan: Plan }) {
  const update = useUpdatePlan(plan.id);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    update.mutate({
      name: String(f.get("name")).trim(),
      description: String(f.get("description")).trim() || null,
      status: f.get("status") as Plan["status"],
      trial_days: Number(f.get("trial_days")),
      is_public: f.get("is_public") === "on",
      sort_order: Number(f.get("sort_order")),
    });
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>Details</CardTitle>
        <CardDescription>
          Retiring a plan keeps existing gyms on it but stops new assignments.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          key={plan.id + plan.status}
          onSubmit={submit}
          className="space-y-4"
        >
          {update.error && (
            <Alert tone="danger">{errorText(update.error)}</Alert>
          )}
          {update.isSuccess && <Alert tone="success">Saved.</Alert>}
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField
              label="Name"
              name="name"
              defaultValue={plan.name}
              required
            />
            <Field label="Status">
              {(id) => (
                <Select id={id} name="status" defaultValue={plan.status}>
                  <option value="draft">Draft</option>
                  <option value="active">Active</option>
                  <option value="retired">Retired</option>
                </Select>
              )}
            </Field>
            <FormField
              label="Trial days"
              name="trial_days"
              type="number"
              min={0}
              max={90}
              defaultValue={plan.trial_days}
            />
            <FormField
              label="Sort order"
              name="sort_order"
              type="number"
              min={0}
              max={1000}
              defaultValue={plan.sort_order}
            />
          </div>
          <Field label="Description">
            {(id) => (
              <Textarea
                id={id}
                name="description"
                defaultValue={plan.description ?? ""}
              />
            )}
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              name="is_public"
              defaultChecked={plan.is_public}
              className="size-4 accent-lime-strong"
            />
            Offered publicly (self-signup and plan lists)
          </label>
          <div className="flex justify-end">
            <Button type="submit" disabled={update.isPending}>
              {update.isPending ? "Saving…" : "Save details"}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function PricesCard({ plan }: { plan: Plan }) {
  const add = useAddPrice(plan.id);
  const deactivate = useDeactivatePrice(plan.id);
  const [amount, setAmount] = useState("");
  const [interval, setInterval] = useState<"month" | "quarter" | "year">(
    "month",
  );
  const parsed = parseMoney(amount);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Prices</CardTitle>
        <CardDescription>
          A new price replaces the active one for the same interval for new
          subscribers. Existing gyms keep their price.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {(add.error || deactivate.error) && (
          <Alert tone="danger">
            {errorText(add.error ?? deactivate.error)}
          </Alert>
        )}
        <ul className="divide-y divide-border">
          {plan.prices.length === 0 && (
            <li className="py-2 text-sm text-text-muted">No prices yet.</li>
          )}
          {plan.prices.map((p) => (
            <li
              key={p.id}
              className="flex items-center justify-between gap-2 py-2 text-sm"
            >
              <span className={p.active ? "" : "text-text-muted line-through"}>
                <span className="tabular font-semibold">
                  {formatMoney(p.amount_minor, p.currency)}
                </span>{" "}
                {INTERVAL_LABEL[p.billing_interval]}
                <span className="text-xs text-text-muted">
                  {" "}
                  · since {formatDate(p.created_at)}
                </span>
              </span>
              {p.active && (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={deactivate.isPending}
                  onClick={() => deactivate.mutate(p.id)}
                >
                  Deactivate
                </Button>
              )}
            </li>
          ))}
        </ul>
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (parsed === null) return;
            add.mutate(
              {
                billing_interval: interval,
                amount_minor: parsed,
                currency: "INR",
              },
              { onSuccess: () => setAmount("") },
            );
          }}
        >
          <div className="w-36 space-y-1.5">
            <label htmlFor="price-amount" className="text-sm font-medium">
              Amount (₹, excl. tax)
            </label>
            <Input
              id="price-amount"
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              placeholder="3,499"
            />
          </div>
          <Select
            aria-label="Billing interval"
            className="w-36"
            value={interval}
            onChange={(e) => setInterval(e.target.value as typeof interval)}
          >
            <option value="month">Monthly</option>
            <option value="quarter">Quarterly</option>
            <option value="year">Yearly</option>
          </Select>
          <Button
            type="submit"
            variant="secondary"
            disabled={parsed === null || add.isPending}
          >
            <Plus aria-hidden /> Add price
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function FeaturesCard({ plan, catalog }: { plan: Plan; catalog: Feature[] }) {
  const save = useSetPlanFeatures(plan.id);
  const [initialRows] = useState<Record<string, PlanFeature>>(() => {
    const saved = Object.fromEntries(
      plan.features.map((f) => [f.feature_key, f]),
    );
    return Object.fromEntries(
      catalog.map((f) => [
        f.key,
        saved[f.key] ?? {
          feature_key: f.key,
          enabled: false,
          limit_value: f.kind === "limit" ? 0 : null,
        },
      ]),
    );
  });
  const [rows, setRows] = useState(initialRows);
  const dirty = JSON.stringify(rows) !== JSON.stringify(initialRows);
  const set = (key: string, patch: Partial<PlanFeature>) =>
    setRows((r) => ({ ...r, [key]: { ...r[key]!, ...patch } }));

  return (
    <Card>
      <CardHeader>
        <CardTitle>Features & limits</CardTitle>
        <CardDescription>
          Turning a feature off blocks it for every gym on this plan straight
          away (unless the gym has an override).
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {save.error && <Alert tone="danger">{errorText(save.error)}</Alert>}
        <Table>
          <thead>
            <tr>
              <Th>Feature</Th>
              <Th>Included</Th>
              <Th>Limit</Th>
            </tr>
          </thead>
          <tbody>
            {catalog.map((f) => {
              const row = rows[f.key]!;
              const unlimited =
                f.kind === "limit" && row.enabled && row.limit_value === null;
              return (
                <tr key={f.key}>
                  <Td>
                    <p className="font-medium">{f.name}</p>
                    <p className="text-xs text-text-muted">{f.description}</p>
                  </Td>
                  <Td>
                    <input
                      type="checkbox"
                      aria-label={`Include ${f.name}`}
                      className="size-4 accent-lime-strong"
                      checked={row.enabled}
                      onChange={(e) =>
                        set(f.key, {
                          enabled: e.target.checked,
                          limit_value:
                            f.kind === "limit"
                              ? e.target.checked
                                ? (row.limit_value ?? 0)
                                : 0
                              : null,
                        })
                      }
                    />
                  </Td>
                  <Td>
                    {f.kind === "limit" ? (
                      <div className="flex items-center gap-3">
                        <Input
                          type="number"
                          min={0}
                          aria-label={`${f.name} limit`}
                          className="h-9 w-28"
                          disabled={!row.enabled || unlimited}
                          value={row.limit_value ?? ""}
                          onChange={(e) =>
                            set(f.key, {
                              limit_value:
                                e.target.value === ""
                                  ? 0
                                  : Math.max(0, Number(e.target.value)),
                            })
                          }
                        />
                        <label className="flex items-center gap-1.5 text-xs">
                          <input
                            type="checkbox"
                            className="size-3.5 accent-lime-strong"
                            disabled={!row.enabled}
                            checked={unlimited}
                            onChange={(e) =>
                              set(f.key, {
                                limit_value: e.target.checked ? null : 0,
                              })
                            }
                          />
                          Unlimited
                        </label>
                        {f.unit && (
                          <span className="text-xs text-text-muted">
                            {f.unit}
                          </span>
                        )}
                      </div>
                    ) : (
                      <span className="text-xs text-text-muted">On/off</span>
                    )}
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
        <div className="flex justify-end">
          <Button
            disabled={!dirty || save.isPending}
            onClick={() => save.mutate(Object.values(rows))}
          >
            {save.isPending ? "Saving…" : "Save features"}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
