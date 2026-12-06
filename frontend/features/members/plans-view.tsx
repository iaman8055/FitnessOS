"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Pencil, Plus, Tag } from "lucide-react";
import { useState, type FormEvent } from "react";

import { PageHeader } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatMoney, parseMoney } from "@/lib/money";

import { memberKeys, useMembershipPlans, type MembershipPlan } from "./api";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail : "Something went wrong. Try again.");

function duration(p: MembershipPlan): string {
  const unit = p.duration_unit === "month" ? "month" : "day";
  return `${p.duration_value} ${unit}${p.duration_value === 1 ? "" : "s"}`;
}

export function MembershipPlansView() {
  const { me } = useAuth();
  const canEdit = me?.permissions.includes("memberships.plans") ?? false;
  const [showArchived, setShowArchived] = useState(false);
  const { data, error, isPending, refetch } = useMembershipPlans(showArchived);
  const [editing, setEditing] = useState<MembershipPlan | "new" | null>(null);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Membership plans"
        description="What you sell at the desk. Editing a plan only affects future sales; sold memberships keep their terms."
        actions={
          canEdit && (
            <Button onClick={() => setEditing("new")}>
              <Plus aria-hidden /> New plan
            </Button>
          )
        }
      />
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} className="size-4 accent-lime-strong" />
        Show archived plans
      </label>
      {isPending ? (
        <Skeleton className="h-48" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load plans" onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState icon={Tag} title="No plans yet" description="Create plans like Monthly, Quarterly and Annual to start selling memberships." />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((p) => (
            <Card key={p.id} className={p.status === "archived" ? "opacity-60" : ""}>
              <CardHeader className="flex-row items-start justify-between gap-2">
                <div>
                  <CardTitle>{p.name}</CardTitle>
                  <CardDescription>{duration(p)}</CardDescription>
                </div>
                <div className="flex items-center gap-1">
                  {p.status === "archived" && <Badge tone="neutral">Archived</Badge>}
                  {canEdit && (
                    <Button size="icon" variant="ghost" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}>
                      <Pencil />
                    </Button>
                  )}
                </div>
              </CardHeader>
              <CardContent className="space-y-1 text-sm">
                <p className="text-2xl font-bold tabular">{formatMoney(p.price_minor, p.currency)}</p>
                {p.registration_fee_minor > 0 && <p className="text-text-muted">+ {formatMoney(p.registration_fee_minor, p.currency)} registration (first time)</p>}
                <p className="text-text-muted">
                  {p.freeze_max_times > 0 ? `Up to ${p.freeze_max_times} freeze(s), ${p.freeze_max_days} days` : "No freezes"}
                  {p.grace_days > 0 && ` · ${p.grace_days}-day grace`}
                </p>
                {p.includes_pt && <p className="text-text-muted">Includes {p.pt_sessions ?? ""} PT sessions</p>}
                {p.description && <p className="pt-1">{p.description}</p>}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
      {me?.permissions.includes("memberships.manage") && <ReminderCard />}
      <PlanDialog plan={editing} onClose={() => setEditing(null)} />
    </div>
  );
}

function PlanDialog({ plan, onClose }: { plan: MembershipPlan | "new" | null; onClose: () => void }) {
  const qc = useQueryClient();
  const isNew = plan === "new";
  const p = plan && plan !== "new" ? plan : null;
  const [pt, setPt] = useState(p?.includes_pt ?? false);
  const save = useMutation({
    mutationFn: async (body: Record<string, unknown>) =>
      p
        ? unwrap(await api.PATCH("/api/v1/gym/membership-plans/{plan_id}", { params: { path: { plan_id: p.id } }, body }))
        : unwrap(await api.POST("/api/v1/gym/membership-plans", { body: body as never })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["gym", "membership-plans"] });
      onClose();
    },
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const money = (k: string) => parseMoney(String(f.get(k) || "0")) ?? 0;
    const num = (k: string) => Number(f.get(k) || 0);
    const body: Record<string, unknown> = {
      name: String(f.get("name")).trim(),
      description: String(f.get("description") ?? "").trim() || null,
      duration_value: num("duration_value"),
      duration_unit: f.get("duration_unit"),
      price_minor: money("price"),
      registration_fee_minor: money("registration_fee"),
      freeze_max_days: num("freeze_max_days"),
      freeze_max_times: num("freeze_max_times"),
      grace_days: num("grace_days"),
      includes_pt: pt,
      pt_sessions: pt ? num("pt_sessions") || null : null,
    };
    if (p) body.status = f.get("status");
    save.mutate(body);
  };
  return (
    <Dialog open={plan !== null} onClose={() => { save.reset(); onClose(); }} title={isNew ? "New membership plan" : `Edit ${p?.name ?? ""}`} className="max-w-2xl">
      {plan !== null && (
        <form key={p?.id ?? "new"} onSubmit={submit} className="space-y-4">
          {save.error && <Alert tone="danger">{errorText(save.error)}</Alert>}
          {p && <Alert tone="info">Changes apply to new sales and renewals only.</Alert>}
          <div className="grid gap-4 sm:grid-cols-3">
            <FormField label="Name" name="name" required defaultValue={p?.name} className="sm:col-span-1" />
            <FormField label="Duration" name="duration_value" type="number" min={1} max={730} required defaultValue={p?.duration_value ?? 1} />
            <Field label="Unit">
              {(id) => (
                <Select id={id} name="duration_unit" defaultValue={p?.duration_unit ?? "month"}>
                  <option value="month">Months</option>
                  <option value="day">Days</option>
                </Select>
              )}
            </Field>
            <FormField label="Price (₹)" name="price" inputMode="decimal" required defaultValue={p ? (p.price_minor / 100).toFixed(2) : ""} />
            <FormField label="Registration fee (₹)" name="registration_fee" inputMode="decimal" defaultValue={p ? (p.registration_fee_minor / 100).toFixed(2) : "0"} />
            <FormField label="Grace days" name="grace_days" type="number" min={0} max={60} defaultValue={p?.grace_days ?? 0} hint="Access after the end date" />
            <FormField label="Max freezes" name="freeze_max_times" type="number" min={0} max={12} defaultValue={p?.freeze_max_times ?? 0} />
            <FormField label="Max freeze days" name="freeze_max_days" type="number" min={0} max={365} defaultValue={p?.freeze_max_days ?? 0} />
            {p && (
              <Field label="Status">
                {(id) => (
                  <Select id={id} name="status" defaultValue={p.status}>
                    <option value="active">Active</option>
                    <option value="archived">Archived (not sold)</option>
                  </Select>
                )}
              </Field>
            )}
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={pt} onChange={(e) => setPt(e.target.checked)} className="size-4 accent-lime-strong" />
            Includes personal training
          </label>
          {pt && <FormField label="PT sessions" name="pt_sessions" type="number" min={1} max={500} defaultValue={p?.pt_sessions ?? 8} />}
          <Field label="Description">{(id) => <Textarea id={id} name="description" defaultValue={p?.description ?? ""} maxLength={1000} />}</Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? "Saving…" : "Save plan"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

const OFFSET_OPTIONS = [-14, -7, -3, -1, 0, 1, 3, 7];
const offsetLabel = (o: number) => (o < 0 ? `${-o} day${o === -1 ? "" : "s"} before` : o === 0 ? "On the end date" : `${o} day${o === 1 ? "" : "s"} after`);

function ReminderCard() {
  const qc = useQueryClient();
  const rules = useQuery({ queryKey: memberKeys.reminders, queryFn: async () => unwrap(await api.GET("/api/v1/gym/reminder-rules")) });
  const save = useMutation({
    mutationFn: async (offsets: number[]) => unwrap(await api.PUT("/api/v1/gym/reminder-rules", { body: { offsets } })),
    onSuccess: (data) => qc.setQueryData(memberKeys.reminders, data),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <BellRing aria-hidden className="size-5" /> Renewal reminders
        </CardTitle>
        <CardDescription>Members with the app get an in-app reminder on these days. Email and WhatsApp arrive in a later phase.</CardDescription>
      </CardHeader>
      <CardContent>
        {rules.isPending ? (
          <Skeleton className="h-16" />
        ) : rules.error ? (
          <ErrorState error={rules.error} title="Couldn't load reminder settings" />
        ) : (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate(new FormData(e.currentTarget).getAll("o").map(Number));
            }}
          >
            {save.error && <Alert tone="danger">{errorText(save.error)}</Alert>}
            {save.isSuccess && <Alert tone="success">Reminder days saved.</Alert>}
            <div className="flex flex-wrap gap-x-5 gap-y-2">
              {OFFSET_OPTIONS.map((o) => (
                <label key={o} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" name="o" value={o} defaultChecked={rules.data.offsets.includes(o)} className="size-4 accent-lime-strong" />
                  {offsetLabel(o)}
                </label>
              ))}
            </div>
            <Button type="submit" size="sm" disabled={save.isPending}>
              Save reminder days
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
