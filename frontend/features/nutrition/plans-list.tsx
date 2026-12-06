"use client";

import { Apple, Plus, Salad, Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";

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
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

import { DIET_LABEL, errorText, useCreateNutritionPlan, useNutritionPlans, type Diet, type NutritionPlan } from "./api";

export const PLAN_STATUS_TONE = { draft: "info", published: "success", archived: "neutral" } as const;

export function NutritionPlansList({ basePath }: { basePath: string }) {
  const { me } = useAuth();
  const canEdit = me?.permissions.includes("nutrition.manage") ?? false;
  const [kind, setKind] = useState<"template" | "member">("template");
  const [status, setStatus] = useState<"" | "draft" | "published" | "archived">("");
  const [search, setSearch] = useState("");
  const q = useDeferredValue(search.trim());
  const { data, error, isPending, refetch } = useNutritionPlans({ kind, status: status || undefined, q });
  const [creating, setCreating] = useState(false);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Nutrition plans"
        description="Meal plans with approved alternatives. Members follow a published version and log what they actually ate."
        actions={
          <>
            <Button variant="secondary" asChild>
              <Link href={`${basePath}/foods`}>
                <Apple aria-hidden /> Food library
              </Link>
            </Button>
            {canEdit && (
              <Button onClick={() => setCreating(true)}>
                <Plus aria-hidden /> New plan
              </Button>
            )}
          </>
        }
      />
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div role="tablist" aria-label="Plan type" className="flex rounded-md border border-border p-0.5">
          {(["template", "member"] as const).map((k) => (
            <button
              key={k}
              role="tab"
              type="button"
              aria-selected={kind === k}
              onClick={() => setKind(k)}
              className={cn("rounded px-3 py-1.5 text-sm font-medium", kind === k ? "bg-obsidian text-cloud" : "text-text-muted")}
            >
              {k === "template" ? "Templates" : "Personal plans"}
            </button>
          ))}
        </div>
        <div className="relative flex-1">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted" />
          <Input type="search" aria-label="Search plans" className="pl-9" placeholder="Search plans" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Select aria-label="Status" className="sm:w-40" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
          <option value="">Active plans</option>
          <option value="draft">Drafts</option>
          <option value="published">Published</option>
          <option value="archived">Archived</option>
        </Select>
      </div>
      {isPending ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-32" />
          ))}
        </div>
      ) : error ? (
        <ErrorState error={error} title="Couldn't load plans" onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState
          icon={Salad}
          title={kind === "template" ? "No templates yet" : "No personal plans yet"}
          description={kind === "template" ? "Build a meal plan once and assign it to many members." : "Personal plans are built for one member."}
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((p) => (
            <PlanCard key={p.id} plan={p} href={`${basePath}/${p.id}`} />
          ))}
        </div>
      )}
      <CreatePlanDialog open={creating} onClose={() => setCreating(false)} basePath={basePath} />
    </div>
  );
}

function PlanCard({ plan, href }: { plan: NutritionPlan; href: string }) {
  return (
    <Link href={href} className="group">
      <Card className="h-full transition-colors group-hover:border-lime-strong/50">
        <CardHeader>
          <div className="flex items-start justify-between gap-2">
            <CardTitle className="text-base">{plan.name}</CardTitle>
            <Badge tone={PLAN_STATUS_TONE[plan.status]}>{plan.status === "published" && plan.has_draft ? "Published · draft" : plan.status}</Badge>
          </div>
          <CardDescription>
            {plan.diet ? DIET_LABEL[plan.diet] : "Any diet"}
            {plan.member_name && ` · for ${plan.member_name}`}
          </CardDescription>
        </CardHeader>
        <CardContent className="text-sm text-text-muted">
          {plan.active_assignments} member(s) · updated {formatDate(plan.updated_at)}
        </CardContent>
      </Card>
    </Link>
  );
}

export function DietSelect({ name, defaultValue }: { name: string; defaultValue?: Diet | null }) {
  return (
    <Field label="Diet">
      {(id) => (
        <Select id={id} name={name} defaultValue={defaultValue ?? ""}>
          <option value="">Any</option>
          {Object.entries(DIET_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

function CreatePlanDialog({ open, onClose, basePath }: { open: boolean; onClose: () => void; basePath: string }) {
  const create = useCreateNutritionPlan();
  const router = useRouter();
  return (
    <Dialog open={open} onClose={() => { create.reset(); onClose(); }} title="New nutrition plan" description="Starts as a draft. Make a personal copy for one member from their profile.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          create.mutate(
            {
              name: String(f.get("name")).trim(),
              description: String(f.get("description") ?? "").trim() || null,
              diet: (String(f.get("diet")) || null) as Diet | null,
              kind: "template",
            },
            { onSuccess: (plan) => router.push(`${basePath}/${plan.id}`) },
          );
        }}
      >
        {create.error && <Alert tone="danger">{errorText(create.error)}</Alert>}
        <FormField label="Name" name="name" required minLength={2} placeholder="Veg fat loss · 1800 kcal" />
        <DietSelect name="diet" />
        <Field label="Description">{(id) => <Textarea id={id} name="description" maxLength={2000} />}</Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={create.isPending}>
            Create plan
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
