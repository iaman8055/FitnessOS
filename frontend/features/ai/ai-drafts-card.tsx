"use client";

import { Dumbbell, Loader2, Salad, Sparkles } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDateTime } from "@/lib/format";

import { aiErrorText, isOpen, KIND_LABEL, useAiRequests, useAiUsage, useRequestNutritionDraft, useRequestWorkoutDraft, type AiRequest, type WorkoutDraftRequest } from "./api";

const EQUIPMENT = ["barbell", "dumbbells", "bench", "rack", "cable", "machine", "kettlebell", "pull-up bar", "resistance band", "treadmill", "bike", "rower"];
const STATUS_TONE = { queued: "info", running: "info", succeeded: "success", failed: "danger" } as const;

/**
 * Ask for AI-assisted drafts for one member. Drafts land as personal plans in draft status;
 * nothing reaches the member until a trainer reviews and publishes.
 */
export function AiDraftsCard({ memberId, workoutsPath, nutritionPath }: { memberId: string; workoutsPath: string; nutritionPath: string }) {
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const usage = useAiUsage();
  const ok = Boolean(usage.data?.available);
  const requests = useAiRequests(memberId, ok);
  const [dialog, setDialog] = useState<null | "workout" | "nutrition">(null);

  if (usage.isPending) return <Skeleton className="h-32" />;
  if (usage.error || !usage.data?.available) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Sparkles aria-hidden className="size-4" /> AI drafts
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-text-muted">{usage.error ? aiErrorText(usage.error) : "AI drafts aren't set up on this server yet."}</p>
        </CardContent>
      </Card>
    );
  }
  const u = usage.data;
  const limitReached = u.limit !== null && u.used_this_month >= u.limit;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Sparkles aria-hidden className="size-4" /> AI drafts
        </CardTitle>
        <CardDescription>
          Drafts use the member&apos;s profile, targets and your libraries. You review and edit before anything is published. {u.limit !== null ? `${u.used_this_month} of ${u.limit} used this month.` : `${u.used_this_month} used this month.`}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap gap-2">
          {can("workouts.manage") && (
            <Button size="sm" variant="secondary" disabled={limitReached} onClick={() => setDialog("workout")}>
              <Dumbbell aria-hidden /> Draft workout plan
            </Button>
          )}
          {can("nutrition.manage") && (
            <Button size="sm" variant="secondary" disabled={limitReached} onClick={() => setDialog("nutrition")}>
              <Salad aria-hidden /> Draft meal plan
            </Button>
          )}
        </div>
        {limitReached && <Alert tone="info">This month&apos;s AI draft allowance is used up.</Alert>}
        {requests.isPending ? (
          <Skeleton className="h-16" />
        ) : (
          requests.data &&
          requests.data.length > 0 && (
            <ul className="divide-y divide-border text-sm">
              {requests.data.slice(0, 6).map((r) => (
                <RequestRow key={r.id} r={r} href={r.created_plan_id ? `${r.kind === "workout" ? workoutsPath : nutritionPath}/${r.created_plan_id}` : null} />
              ))}
            </ul>
          )
        )}
      </CardContent>
      <WorkoutDialog open={dialog === "workout"} onClose={() => setDialog(null)} memberId={memberId} />
      <NutritionDialog open={dialog === "nutrition"} onClose={() => setDialog(null)} memberId={memberId} />
    </Card>
  );
}

function RequestRow({ r, href }: { r: AiRequest; href: string | null }) {
  return (
    <li className="space-y-1 py-2">
      <div className="flex items-center justify-between gap-2">
        <span className="font-medium">{KIND_LABEL[r.kind]}</span>
        <Badge tone={STATUS_TONE[r.status]}>
          {isOpen(r) && <Loader2 aria-hidden className="size-3 animate-spin" />} {r.status === "queued" || r.status === "running" ? "Preparing…" : r.status === "succeeded" ? "Ready for review" : "Failed"}
        </Badge>
      </div>
      <p className="text-xs text-text-muted">{formatDateTime(r.created_at)}</p>
      {href && r.status === "succeeded" && (
        <Link href={href} className="text-sm font-medium text-accent-text hover:underline">
          Review the draft →
        </Link>
      )}
      {r.status === "failed" && (
        <div className="text-xs text-danger">
          {r.error}
          {r.validation_errors && r.validation_errors.length > 0 && (
            <details className="mt-1 text-text-muted">
              <summary className="cursor-pointer">Why it was rejected</summary>
              <ul className="ml-4 list-disc">
                {r.validation_errors.map((e) => (
                  <li key={e}>{e}</li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </li>
  );
}

function WorkoutDialog({ open, onClose, memberId }: { open: boolean; onClose: () => void; memberId: string }) {
  const req = useRequestWorkoutDraft();
  const [equipment, setEquipment] = useState<string[]>([]);
  const close = () => {
    req.reset();
    onClose();
  };
  return (
    <Dialog open={open} onClose={close} title="Draft a workout plan" description="The draft uses only exercises from your library. It appears as a personal plan in draft status." className="max-w-xl">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          req.mutate(
            {
              member_id: memberId,
              goal: f.get("goal") as WorkoutDraftRequest["goal"],
              level: f.get("level") as WorkoutDraftRequest["level"],
              days_per_week: Number(f.get("days")),
              session_minutes: Number(f.get("minutes")),
              equipment,
              focus: String(f.get("focus") ?? "").trim() || null,
            },
            { onSuccess: close },
          );
        }}
      >
        {req.error && <Alert tone="danger">{aiErrorText(req.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Goal">
            {(id) => (
              <Select id={id} name="goal" defaultValue="general">
                <option value="general">General fitness</option>
                <option value="fat_loss">Fat loss</option>
                <option value="hypertrophy">Muscle gain</option>
                <option value="strength">Strength</option>
                <option value="endurance">Endurance</option>
              </Select>
            )}
          </Field>
          <Field label="Experience">
            {(id) => (
              <Select id={id} name="level" defaultValue="beginner">
                <option value="beginner">Beginner</option>
                <option value="intermediate">Intermediate</option>
                <option value="advanced">Advanced</option>
              </Select>
            )}
          </Field>
          <FormField label="Days per week" name="days" type="number" min={1} max={7} defaultValue={3} required />
          <FormField label="Minutes per session" name="minutes" type="number" min={20} max={150} defaultValue={60} required />
        </div>
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Equipment available</legend>
          <p className="text-xs text-text-muted">Leave all unticked for a fully equipped gym. Bodyweight is always allowed.</p>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {EQUIPMENT.map((eq) => (
              <label key={eq} className="flex items-center gap-2 text-sm capitalize">
                <input type="checkbox" className="size-4 accent-lime-strong" checked={equipment.includes(eq)} onChange={() => setEquipment((c) => (c.includes(eq) ? c.filter((x) => x !== eq) : [...c, eq]))} />
                {eq}
              </label>
            ))}
          </div>
        </fieldset>
        <Field label="Coaching notes (optional)" hint="Injuries, preferences, priorities. Don't include names or contact details.">
          {(id) => <Textarea id={id} name="focus" maxLength={500} placeholder="Avoid overhead pressing (shoulder), prefers machines, wants stronger glutes" />}
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={req.isPending}>
            <Sparkles aria-hidden /> Create draft
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function NutritionDialog({ open, onClose, memberId }: { open: boolean; onClose: () => void; memberId: string }) {
  const req = useRequestNutritionDraft();
  const close = () => {
    req.reset();
    onClose();
  };
  return (
    <Dialog open={open} onClose={close} title="Draft a meal plan" description="Built on the member's saved targets (or a calculated estimate), diet and restrictions, using foods from your library.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          req.mutate(
            {
              member_id: memberId,
              meals_per_day: Number(f.get("meals")),
              alternatives_per_meal: Number(f.get("alts")),
              cuisine: String(f.get("cuisine") ?? "").trim() || null,
              notes: String(f.get("notes") ?? "").trim() || null,
            },
            { onSuccess: close },
          );
        }}
      >
        {req.error && <Alert tone="danger">{aiErrorText(req.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Meals per day" name="meals" type="number" min={3} max={6} defaultValue={4} required />
          <FormField label="Alternatives per meal" name="alts" type="number" min={0} max={2} defaultValue={1} required />
        </div>
        <FormField label="Cuisine" name="cuisine" maxLength={60} placeholder="South Indian, Gujarati…" />
        <Field label="Coaching notes (optional)" hint="Don't include names or contact details.">
          {(id) => <Textarea id={id} name="notes" maxLength={500} placeholder="Eats lunch at office canteen, prefers light dinners" />}
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={req.isPending}>
            <Sparkles aria-hidden /> Create draft
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
