"use client";

import { BookOpen, Dumbbell, Plus, Search } from "lucide-react";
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
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

import { GOAL_LABEL, useCreatePlan, useWorkoutPlans, type WorkoutPlan } from "./api";

export const PLAN_STATUS_TONE = { draft: "info", published: "success", archived: "neutral" } as const;

export function WorkoutPlansList({ basePath }: { basePath: string }) {
  const { me } = useAuth();
  const canEdit = me?.permissions.includes("workouts.manage") ?? false;
  const [kind, setKind] = useState<"template" | "member">("template");
  const [status, setStatus] = useState<"" | "draft" | "published" | "archived">("");
  const [search, setSearch] = useState("");
  const q = useDeferredValue(search.trim());
  const { data, error, isPending, refetch } = useWorkoutPlans({ kind, status: status || undefined, q });
  const [creating, setCreating] = useState(false);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Workout plans"
        description="Reusable templates and personal plans. Members always follow a published version."
        actions={
          <>
            <Button variant="secondary" asChild>
              <Link href={`${basePath}/exercises`}>
                <BookOpen aria-hidden /> Exercise library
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
            <Skeleton key={i} className="h-36" />
          ))}
        </div>
      ) : error ? (
        <ErrorState error={error} title="Couldn't load plans" onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState
          icon={Dumbbell}
          title={kind === "template" ? "No templates yet" : "No personal plans yet"}
          description={kind === "template" ? "Build a template once and assign it to many members." : "Personal plans are built for one member."}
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

function PlanCard({ plan, href }: { plan: WorkoutPlan; href: string }) {
  return (
    <Link href={href} className="group">
      <Card className="h-full transition-colors group-hover:border-lime-strong/50">
        <CardHeader>
          <div className="flex items-start justify-between gap-2">
            <CardTitle className="text-base">{plan.name}</CardTitle>
            <Badge tone={PLAN_STATUS_TONE[plan.status]}>{plan.status === "published" && plan.has_draft ? "Published · draft" : plan.status}</Badge>
          </div>
          <CardDescription>
            {GOAL_LABEL[plan.goal]} · {plan.level}
            {plan.member_name && ` · for ${plan.member_name}`}
          </CardDescription>
        </CardHeader>
        <CardContent className="text-sm text-text-muted">
          {plan.days_per_week ? `${plan.days_per_week} days/week` : "Not published yet"} · {plan.active_assignments} member(s) · updated {formatDate(plan.updated_at)}
        </CardContent>
      </Card>
    </Link>
  );
}

function CreatePlanDialog({ open, onClose, basePath }: { open: boolean; onClose: () => void; basePath: string }) {
  const create = useCreatePlan();
  const router = useRouter();
  return (
    <Dialog open={open} onClose={() => { create.reset(); onClose(); }} title="New workout plan" description="Starts as a draft. Personal plans for one member can be made from a template with Duplicate.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          create.mutate(
            {
              name: String(f.get("name")).trim(),
              description: String(f.get("description") ?? "").trim() || null,
              goal: f.get("goal") as WorkoutPlan["goal"],
              level: f.get("level") as WorkoutPlan["level"],
              kind: "template",
            },
            { onSuccess: (plan) => router.push(`${basePath}/${plan.id}`) },
          );
        }}
      >
        {create.error && <Alert tone="danger">{create.error instanceof ApiError ? create.error.detail : "Couldn't create the plan."}</Alert>}
        <FormField label="Name" name="name" required minLength={2} placeholder="Push / Pull / Legs" />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Goal">
            {(id) => (
              <Select id={id} name="goal" defaultValue="general">
                {Object.entries(GOAL_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Level">
            {(id) => (
              <Select id={id} name="level" defaultValue="beginner">
                <option value="beginner">Beginner</option>
                <option value="intermediate">Intermediate</option>
                <option value="advanced">Advanced</option>
              </Select>
            )}
          </Field>
        </div>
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
