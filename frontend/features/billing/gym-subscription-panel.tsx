"use client";

import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { FormField } from "@/components/forms/form-field";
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
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/errors";
import { formatDate, formatDateTime, humanize } from "@/lib/format";
import { formatMoney, INTERVAL_LABEL } from "@/lib/money";

import {
  useAddOverride,
  useAssignPlan,
  useCancelSubscription,
  useFeatures,
  useGymSubscription,
  usePlans,
  useRemoveOverride,
  useResumeSubscription,
  type Invoice,
  type SubscriptionOverview,
} from "./api";
import { EntitlementsTable } from "./entitlements-table";
import { InvoiceTable, PaymentDialog, VoidDialog } from "./invoices-view";

const errorText = (e: unknown) =>
  e instanceof ApiError ? e.detail : "Something went wrong. Try again.";

export function subscriptionTone(status: string) {
  return status === "active"
    ? "success"
    : status === "trialing"
      ? "info"
      : status === "past_due"
        ? "warning"
        : "danger";
}

export function SubscriptionSummary({ o }: { o: SubscriptionOverview }) {
  const sub = o.subscription;
  if (!sub)
    return <p className="text-sm text-text-muted">No subscription yet.</p>;
  return (
    <div className="space-y-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-lg font-semibold">{sub.plan_name}</span>
        <Badge tone={subscriptionTone(sub.status)}>
          {humanize(sub.status)}
        </Badge>
        {sub.cancel_at_period_end && (
          <Badge tone="warning">Cancels at period end</Badge>
        )}
      </div>
      {sub.price && (
        <p>
          {formatMoney(sub.price.amount_minor, sub.price.currency)}{" "}
          {INTERVAL_LABEL[sub.price.billing_interval]} + tax
        </p>
      )}
      {sub.status === "trialing" && (
        <p className="text-text-muted">
          Trial ends {formatDateTime(sub.trial_ends_at)}
        </p>
      )}
      {sub.current_period_end && sub.status !== "trialing" && (
        <p className="text-text-muted">
          Current period {formatDate(sub.current_period_start)} –{" "}
          {formatDate(sub.current_period_end)}
        </p>
      )}
      {sub.past_due_since && (
        <p className="text-warning">
          Payment overdue since {formatDate(sub.past_due_since)}
        </p>
      )}
      {sub.ended_at && (
        <p className="text-text-muted">Ended {formatDate(sub.ended_at)}</p>
      )}
    </div>
  );
}

export function GymSubscriptionPanel({ gymId }: { gymId: string }) {
  const { data, error, isPending, refetch } = useGymSubscription(gymId);
  const features = useFeatures();
  const resume = useResumeSubscription(gymId);
  const removeOverride = useRemoveOverride(gymId);
  const [dialog, setDialog] = useState<null | "plan" | "cancel" | "override">(
    null,
  );
  const [paying, setPaying] = useState<Invoice | null>(null);
  const [voiding, setVoiding] = useState<Invoice | null>(null);

  if (isPending || features.isPending) return <Skeleton className="h-64" />;
  if (error)
    return (
      <ErrorState
        error={error}
        title="Couldn't load the subscription"
        onRetry={() => void refetch()}
      />
    );
  const sub = data.subscription;
  const open = sub && ["trialing", "active", "past_due"].includes(sub.status);
  const featureName = (key: string) =>
    features.data?.find((f) => f.key === key)?.name ?? key;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex-row items-start justify-between gap-3">
          <div>
            <CardTitle>Subscription</CardTitle>
            <CardDescription>
              Plan changes apply immediately; the next invoice uses the new
              price (no proration).
            </CardDescription>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={() => setDialog("plan")}>
              {open ? "Change plan" : "Assign plan"}
            </Button>
            {open && sub.cancel_at_period_end && (
              <Button
                size="sm"
                variant="secondary"
                disabled={resume.isPending}
                onClick={() => resume.mutate()}
              >
                Keep subscription
              </Button>
            )}
            {open && !sub.cancel_at_period_end && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setDialog("cancel")}
              >
                Cancel
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-5">
          {(resume.error || removeOverride.error) && (
            <Alert tone="danger">
              {errorText(resume.error ?? removeOverride.error)}
            </Alert>
          )}
          <SubscriptionSummary o={data} />
          {features.data && (
            <EntitlementsTable
              entitlements={data.entitlements}
              catalog={features.data}
            />
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex-row items-start justify-between">
            <div>
              <CardTitle>Overrides</CardTitle>
              <CardDescription>
                Per-gym exceptions to the plan. Audited.
              </CardDescription>
            </div>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setDialog("override")}
            >
              <Plus aria-hidden /> Add
            </Button>
          </CardHeader>
          <CardContent>
            {data.overrides.length === 0 ? (
              <p className="text-sm text-text-muted">No overrides.</p>
            ) : (
              <ul className="divide-y divide-border">
                {data.overrides.map((o) => (
                  <li
                    key={o.id}
                    className="flex items-start justify-between gap-3 py-2 text-sm"
                  >
                    <div>
                      <p className="font-medium">
                        {featureName(o.feature_key)}:{" "}
                        {o.unlimited
                          ? "unlimited"
                          : o.limit_value !== null
                            ? o.limit_value
                            : o.enabled
                              ? "on"
                              : "off"}
                      </p>
                      <p className="text-xs text-text-muted">
                        {o.reason}
                        {o.expires_at
                          ? ` · until ${formatDate(o.expires_at)}`
                          : ""}
                      </p>
                    </div>
                    <Button
                      size="icon"
                      variant="ghost"
                      aria-label={`Remove override for ${featureName(o.feature_key)}`}
                      disabled={removeOverride.isPending}
                      onClick={() => removeOverride.mutate(o.id)}
                    >
                      <Trash2 />
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Subscription history</CardTitle>
          </CardHeader>
          <CardContent>
            {data.events.length === 0 ? (
              <p className="text-sm text-text-muted">No events.</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {data.events.map((e) => (
                  <li key={e.id} className="flex justify-between gap-3">
                    <span>
                      {humanize(e.event_type)}
                      {e.to_status && e.from_status !== e.to_status && (
                        <span className="text-text-muted">
                          {" "}
                          → {humanize(e.to_status)}
                        </span>
                      )}
                    </span>
                    <span className="whitespace-nowrap text-xs text-text-muted">
                      {formatDateTime(e.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Invoices</CardTitle>
        </CardHeader>
        <CardContent>
          {data.invoices.length === 0 ? (
            <p className="text-sm text-text-muted">No invoices yet.</p>
          ) : (
            <InvoiceTable
              invoices={data.invoices}
              onPay={setPaying}
              onVoid={setVoiding}
            />
          )}
        </CardContent>
      </Card>

      <AssignPlanDialog
        open={dialog === "plan"}
        onClose={() => setDialog(null)}
        gymId={gymId}
        current={data}
      />
      <CancelDialog
        open={dialog === "cancel"}
        onClose={() => setDialog(null)}
        gymId={gymId}
        trialing={sub?.status === "trialing"}
      />
      <OverrideDialog
        open={dialog === "override"}
        onClose={() => setDialog(null)}
        gymId={gymId}
      />
      <PaymentDialog invoice={paying} onClose={() => setPaying(null)} />
      <VoidDialog invoice={voiding} onClose={() => setVoiding(null)} />
    </div>
  );
}

function AssignPlanDialog({
  open,
  onClose,
  gymId,
  current,
}: {
  open: boolean;
  onClose: () => void;
  gymId: string;
  current: SubscriptionOverview;
}) {
  const plans = usePlans();
  const assign = useAssignPlan(gymId);
  const activePlans = plans.data?.filter((p) => p.status === "active") ?? [];
  const [planId, setPlanId] = useState("");
  const plan =
    activePlans.find(
      (p) => p.id === (planId || current.subscription?.plan_id),
    ) ?? activePlans[0];
  const prices = plan?.prices.filter((p) => p.active) ?? [];
  const trialing = current.subscription?.status === "trialing";
  const hasOpen =
    current.subscription &&
    ["trialing", "active", "past_due"].includes(current.subscription.status);
  const sold = hasOpen ? current.subscription : null;
  // The price already sold, when the dialog shows that plan; otherwise the plan's first price.
  const defaultPrice =
    sold &&
    plan?.id === sold.plan_id &&
    sold.price &&
    prices.some((p) => p.id === sold.price!.id)
      ? sold.price.id
      : (prices[0]?.id ?? "");

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={hasOpen ? "Change plan" : "Assign plan"}
    >
      {plans.isPending ? (
        <Skeleton className="h-32" />
      ) : activePlans.length === 0 ? (
        <Alert tone="info">
          There are no active plans. Activate a plan under SaaS plans first.
        </Alert>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const priceId = String(f.get("price_id") || "");
            assign.mutate(
              {
                plan_id: plan!.id,
                price_id: priceId || null,
                start_trial: f.get("mode") === "trial",
              },
              { onSuccess: onClose },
            );
          }}
        >
          {assign.error && (
            <Alert tone="danger">{errorText(assign.error)}</Alert>
          )}
          {sold && (
            <div className="rounded-md border border-border bg-surface-muted/50 p-3 text-sm">
              <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
                Current plan
              </p>
              <p className="mt-1 font-semibold">
                {sold.plan_name}
                {sold.price
                  ? ` · ${formatMoney(sold.price.amount_minor, sold.price.currency)} ${INTERVAL_LABEL[sold.price.billing_interval]}`
                  : " · no price"}
              </p>
              <p className="text-xs text-text-muted">
                {sold.status === "trialing" && sold.trial_ends_at
                  ? `Trial until ${formatDate(sold.trial_ends_at)}`
                  : sold.current_period_start && sold.current_period_end
                    ? `Current period ${formatDate(sold.current_period_start)} – ${formatDate(sold.current_period_end)}`
                    : humanize(sold.status)}
              </p>
            </div>
          )}
          <Field label="Plan">
            {(id) => (
              <Select
                id={id}
                value={plan?.id}
                onChange={(e) => setPlanId(e.target.value)}
              >
                {activePlans.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                    {sold?.plan_id === p.id ? " (current)" : ""}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field
            label="Price"
            hint="Billed manually; an invoice is issued at the start of each period."
          >
            {(id, d) => (
              <Select
                id={id}
                aria-describedby={d}
                name="price_id"
                key={plan?.id}
                defaultValue={defaultPrice}
              >
                <option value="">
                  {prices.length ? "No price (trial only)" : "No active prices"}
                </option>
                {prices.map((p) => (
                  <option key={p.id} value={p.id}>
                    {formatMoney(p.amount_minor, p.currency)}{" "}
                    {INTERVAL_LABEL[p.billing_interval]}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {(!hasOpen || trialing) && (
            <Field label="Start">
              {(id) => (
                <Select
                  id={id}
                  name="mode"
                  defaultValue={
                    !hasOpen && plan && plan.trial_days > 0 ? "trial" : "now"
                  }
                >
                  {(trialing || (plan && plan.trial_days > 0)) && (
                    <option value="trial">
                      {trialing
                        ? "Keep the current trial"
                        : `Free trial (${plan?.trial_days} days)`}
                    </option>
                  )}
                  <option value="now">
                    Bill now (starts the first paid period)
                  </option>
                </Select>
              )}
            </Field>
          )}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={assign.isPending}>
              {assign.isPending ? "Saving…" : "Save"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

function CancelDialog({
  open,
  onClose,
  gymId,
  trialing,
}: {
  open: boolean;
  onClose: () => void;
  gymId: string;
  trialing: boolean;
}) {
  const cancel = useCancelSubscription(gymId);
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Cancel subscription"
      description="When it ends, the gym becomes read-only (expired) until a plan is assigned again."
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          cancel.mutate(
            {
              at_period_end: !trialing && f.get("when") === "end",
              reason: String(f.get("reason")).trim(),
            },
            { onSuccess: onClose },
          );
        }}
      >
        {cancel.error && <Alert tone="danger">{errorText(cancel.error)}</Alert>}
        {!trialing && (
          <Field label="When">
            {(id) => (
              <Select id={id} name="when" defaultValue="end">
                <option value="end">At the end of the current period</option>
                <option value="now">Immediately</option>
              </Select>
            )}
          </Field>
        )}
        <Field label="Reason">
          {(id) => (
            <Textarea
              id={id}
              name="reason"
              required
              minLength={3}
              maxLength={500}
            />
          )}
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Back
          </Button>
          <Button
            type="submit"
            variant="destructive"
            disabled={cancel.isPending}
          >
            Cancel subscription
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function OverrideDialog({
  open,
  onClose,
  gymId,
}: {
  open: boolean;
  onClose: () => void;
  gymId: string;
}) {
  const features = useFeatures();
  const add = useAddOverride(gymId);
  const [key, setKey] = useState("");
  const feature =
    features.data?.find((f) => f.key === key) ?? features.data?.[0];
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Add override"
      description="Replaces any existing override for the same feature."
    >
      {feature && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const value = String(f.get("value"));
            const expires = String(f.get("expires_at"));
            add.mutate(
              {
                feature_key: feature.key,
                enabled:
                  feature.kind === "boolean"
                    ? value === "on"
                    : value === "off"
                      ? false
                      : null,
                limit_value:
                  feature.kind === "limit" && value === "limit"
                    ? Number(f.get("limit_value"))
                    : null,
                unlimited: feature.kind === "limit" && value === "unlimited",
                reason: String(f.get("reason")).trim(),
                expires_at: expires
                  ? new Date(`${expires}T23:59:59`).toISOString()
                  : null,
              },
              { onSuccess: onClose },
            );
          }}
        >
          {add.error && <Alert tone="danger">{errorText(add.error)}</Alert>}
          <Field label="Feature">
            {(id) => (
              <Select
                id={id}
                value={feature.key}
                onChange={(e) => setKey(e.target.value)}
              >
                {features.data!.map((f) => (
                  <option key={f.key} value={f.key}>
                    {f.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Value">
            {(id) => (
              <Select
                id={id}
                name="value"
                key={feature.key}
                defaultValue={feature.kind === "boolean" ? "on" : "limit"}
              >
                {feature.kind === "boolean" ? (
                  <>
                    <option value="on">Enabled</option>
                    <option value="off">Disabled</option>
                  </>
                ) : (
                  <>
                    <option value="limit">Set a limit</option>
                    <option value="unlimited">Unlimited</option>
                    <option value="off">Not available</option>
                  </>
                )}
              </Select>
            )}
          </Field>
          {feature.kind === "limit" && (
            <FormField
              label="Limit (when “Set a limit”)"
              name="limit_value"
              type="number"
              min={0}
              defaultValue={0}
            />
          )}
          <FormField label="Expires (optional)" name="expires_at" type="date" />
          <Field label="Reason">
            {(id) => (
              <Textarea
                id={id}
                name="reason"
                required
                minLength={3}
                maxLength={500}
              />
            )}
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={add.isPending}>
              Add override
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
