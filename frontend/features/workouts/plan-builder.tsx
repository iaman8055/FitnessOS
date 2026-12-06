"use client";

import { ArrowDown, ArrowLeft, ArrowUp, Copy, Eye, Pencil, Plus, Send, Trash2, UserPlus, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormField } from "@/components/forms/form-field";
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
import { formatDate, formatDateTime } from "@/lib/format";

import {
  GOAL_LABEL,
  toDoc,
  useArchivePlan,
  useDiscardDraft,
  useDuplicate,
  usePublish,
  useSaveDraft,
  useUpdatePlan,
  useWorkoutPlan,
  useWorkoutVersion,
  type ExerciseRef,
  type WorkoutDoc,
  type WorkoutPlanDetail,
  type WorkoutVersion,
} from "./api";
import { AssignPlanDialog } from "./assign-dialog";
import { ExercisePicker } from "./exercise-picker";
import { PLAN_STATUS_TONE } from "./plans-list";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail : "Something went wrong. Try again.");
type DayDoc = WorkoutDoc["days"][number];
type ItemDoc = DayDoc["exercises"][number];

function move<T>(list: T[], from: number, to: number): T[] {
  if (to < 0 || to >= list.length) return list;
  const copy = [...list];
  const [item] = copy.splice(from, 1);
  copy.splice(to, 0, item!);
  return copy;
}

function namesOf(v: WorkoutVersion | null | undefined): Record<string, ExerciseRef> {
  const out: Record<string, ExerciseRef> = {};
  for (const d of v?.days ?? [])
    for (const e of d.exercises) {
      out[e.exercise.id] = e.exercise;
      for (const a of e.alternatives) out[a.id] = a;
    }
  return out;
}

export function PlanBuilder({ planId, basePath }: { planId: string; basePath: string }) {
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const { data: plan, error, isPending, refetch } = useWorkoutPlan(planId);
  const [viewing, setViewing] = useState<string | null>(null);
  const [dialog, setDialog] = useState<null | "details" | "publish" | "duplicate" | "assign">(null);

  if (isPending) return <Skeleton className="h-[32rem]" />;
  if (error) return <ErrorState error={error} title="Couldn't load this plan" onRetry={() => void refetch()} />;

  const draft = plan.editable?.status === "draft" ? plan.editable : null;
  const archived = plan.status === "archived";

  return (
    <div className="space-y-6">
      <Link href={basePath} className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Workout plans
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold">{plan.name}</h1>
            <Badge tone={PLAN_STATUS_TONE[plan.status]}>{plan.status}</Badge>
            {plan.origin === "ai_assisted" && <Badge tone="info">AI-assisted</Badge>}
          </div>
          <p className="text-sm text-text-muted">
            {GOAL_LABEL[plan.goal]} · {plan.level} · {plan.kind === "member" ? `personal plan for ${plan.member_name}` : "template"} · {plan.active_assignments} member(s) on it
          </p>
          {plan.description && <p className="max-w-2xl text-sm">{plan.description}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          {can("workouts.manage") && !archived && (
            <Button variant="ghost" size="sm" onClick={() => setDialog("details")}>
              <Pencil aria-hidden /> Details
            </Button>
          )}
          {can("workouts.manage") && (
            <Button variant="secondary" size="sm" onClick={() => setDialog("duplicate")}>
              <Copy aria-hidden /> Duplicate
            </Button>
          )}
          {can("workouts.manage") && <ArchiveButton plan={plan} />}
          {can("workouts.assign") && plan.current_version_id && !archived && (
            <Button size="sm" onClick={() => setDialog("assign")}>
              <UserPlus aria-hidden /> Assign
            </Button>
          )}
        </div>
      </div>

      {archived && <Alert tone="info">This plan is archived. Unarchive it to edit or assign it.</Alert>}
      {plan.origin === "ai_assisted" && !plan.current_version_id && (
        <Alert tone="info">This draft was prepared with AI assistance. Check it against the member&apos;s needs, edit anything that doesn&apos;t fit, then publish.</Alert>
      )}

      <div className="grid gap-6 xl:grid-cols-[1fr_18rem]">
        <div>
          {viewing ? (
            <VersionViewer planId={plan.id} versionId={viewing} onClose={() => setViewing(null)} />
          ) : (
            <Editor
              key={`${plan.editable?.id}-${plan.editable?.status}`}
              plan={plan}
              canEdit={can("workouts.manage") && !archived}
              canPublish={can("workouts.publish") && !archived && Boolean(draft)}
              onPublish={() => setDialog("publish")}
            />
          )}
        </div>
        <Card className="h-fit">
          <CardHeader>
            <CardTitle className="text-base">Versions</CardTitle>
            <CardDescription>Published versions never change; members keep the version they were given.</CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2 text-sm">
              {plan.versions.map((v) => (
                <li key={v.id} className="flex items-start justify-between gap-2">
                  <div>
                    <p className="font-medium">
                      v{v.version_no} {v.id === plan.current_version_id && <Badge tone="success">current</Badge>}
                      {v.status === "draft" && <Badge tone="info">draft</Badge>}
                    </p>
                    <p className="text-xs text-text-muted">
                      {v.published_at ? formatDate(v.published_at) : "Not published"}
                      {v.active_assignments > 0 && ` · ${v.active_assignments} member(s)`}
                    </p>
                    {v.change_note && <p className="text-xs text-text-muted">{v.change_note}</p>}
                  </div>
                  {v.status === "published" && (
                    <Button size="icon" variant="ghost" aria-label={`View version ${v.version_no}`} onClick={() => setViewing(v.id)}>
                      <Eye />
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>

      <DetailsDialog open={dialog === "details"} onClose={() => setDialog(null)} plan={plan} />
      <PublishDialog open={dialog === "publish"} onClose={() => setDialog(null)} plan={plan} />
      <DuplicateDialog open={dialog === "duplicate"} onClose={() => setDialog(null)} plan={plan} basePath={basePath} />
      <AssignPlanDialog open={dialog === "assign"} onClose={() => setDialog(null)} plan={plan} />
    </div>
  );
}

function Editor({ plan, canEdit, canPublish, onPublish }: { plan: WorkoutPlanDetail; canEdit: boolean; canPublish: boolean; onPublish: () => void }) {
  const source = plan.editable;
  const isDraft = source?.status === "draft";
  const [editing, setEditing] = useState(isDraft);
  const [doc, setDoc] = useState<WorkoutDoc>(() => toDoc(source));
  const [names, setNames] = useState<Record<string, ExerciseRef>>(() => namesOf(source));
  const [dirty, setDirty] = useState(false);
  const [picker, setPicker] = useState<null | { day: number; alternativeFor?: number }>(null);
  const save = useSaveDraft(plan.id);
  const discard = useDiscardDraft(plan.id);

  const update = (fn: (d: WorkoutDoc) => WorkoutDoc) => {
    setDoc((d) => fn(d));
    setDirty(true);
  };
  const setDay = (i: number, patch: Partial<DayDoc>) => update((d) => ({ ...d, days: d.days.map((x, j) => (j === i ? { ...x, ...patch } : x)) }));
  const setItem = (di: number, ii: number, patch: Partial<ItemDoc>) =>
    setDay(di, { exercises: doc.days[di]!.exercises.map((x, j) => (j === ii ? { ...x, ...patch } : x)) });

  if (!source && !canEdit) return <p className="text-sm text-text-muted">This plan has no content yet.</p>;

  if (!editing) {
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-text-muted">
            Showing published v{source?.version_no}
            {source?.published_at && ` (${formatDateTime(source.published_at)})`}.
          </p>
          {canEdit && (
            <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>
              <Pencil aria-hidden /> Edit (creates a new draft)
            </Button>
          )}
        </div>
        <ReadOnlyVersion version={source!} />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="sticky top-14 z-10 flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface/95 p-3 backdrop-blur">
        <p className="text-sm">
          {isDraft ? `Editing draft v${source?.version_no}` : "New draft"}
          {dirty && <span className="text-warning"> · unsaved changes</span>}
        </p>
        <div className="flex flex-wrap gap-2">
          {isDraft && plan.current_version_id && (
            <Button size="sm" variant="ghost" disabled={discard.isPending} onClick={() => discard.mutate()}>
              Discard draft
            </Button>
          )}
          <Button size="sm" variant="secondary" disabled={!dirty || save.isPending} onClick={() => save.mutate(doc, { onSuccess: () => setDirty(false) })}>
            {save.isPending ? "Saving…" : "Save draft"}
          </Button>
          {canPublish && (
            <Button size="sm" disabled={dirty} title={dirty ? "Save the draft first" : undefined} onClick={onPublish}>
              <Send aria-hidden /> Publish
            </Button>
          )}
        </div>
      </div>
      {(save.error || discard.error) && <Alert tone="danger">{errorText(save.error ?? discard.error)}</Alert>}

      <Card>
        <CardContent className="grid gap-4 pt-5 sm:grid-cols-3">
          <FormField label="Weeks" type="number" min={1} max={52} value={doc.weeks} onChange={(e) => update((d) => ({ ...d, weeks: Math.max(1, Number(e.target.value) || 1) }))} />
          <FormField label="Split" placeholder="Push / Pull / Legs" value={doc.split_name ?? ""} onChange={(e) => update((d) => ({ ...d, split_name: e.target.value || null }))} />
          <FormField label="Notes for the member" value={doc.notes ?? ""} onChange={(e) => update((d) => ({ ...d, notes: e.target.value || null }))} />
        </CardContent>
      </Card>

      {doc.days.map((day, di) => (
        <Card key={di}>
          <CardHeader className="flex-row items-start gap-2">
            <div className="grid flex-1 gap-3 sm:grid-cols-[1fr_8rem]">
              <Input aria-label={`Day ${di + 1} title`} value={day.title} onChange={(e) => setDay(di, { title: e.target.value })} className="font-semibold" />
              <Input
                aria-label={`Day ${di + 1} minutes`}
                type="number"
                min={5}
                max={300}
                placeholder="min"
                value={day.est_duration_min ?? ""}
                onChange={(e) => setDay(di, { est_duration_min: e.target.value ? Number(e.target.value) : null })}
              />
            </div>
            <div className="flex">
              <Button size="icon" variant="ghost" aria-label="Move day up" onClick={() => update((d) => ({ ...d, days: move(d.days, di, di - 1) }))}>
                <ArrowUp />
              </Button>
              <Button size="icon" variant="ghost" aria-label="Move day down" onClick={() => update((d) => ({ ...d, days: move(d.days, di, di + 1) }))}>
                <ArrowDown />
              </Button>
              <Button size="icon" variant="ghost" aria-label={`Remove ${day.title}`} onClick={() => update((d) => ({ ...d, days: d.days.filter((_, j) => j !== di) }))}>
                <Trash2 />
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {day.exercises.map((item, ii) => (
              <div key={ii} className="space-y-2 rounded-md border border-border p-3">
                <div className="flex items-center gap-2">
                  <span className="w-6 text-sm font-semibold text-text-muted">{ii + 1}.</span>
                  <span className="flex-1 font-medium">{names[item.exercise_id]?.name ?? "Exercise"}</span>
                  <Button size="icon" variant="ghost" aria-label="Move up" onClick={() => setDay(di, { exercises: move(day.exercises, ii, ii - 1) })}>
                    <ArrowUp />
                  </Button>
                  <Button size="icon" variant="ghost" aria-label="Move down" onClick={() => setDay(di, { exercises: move(day.exercises, ii, ii + 1) })}>
                    <ArrowDown />
                  </Button>
                  <Button size="icon" variant="ghost" aria-label="Remove exercise" onClick={() => setDay(di, { exercises: day.exercises.filter((_, j) => j !== ii) })}>
                    <Trash2 />
                  </Button>
                </div>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
                  <MiniInput label="Sets" type="number" min={1} max={20} value={item.sets} onChange={(v) => setItem(di, ii, { sets: Math.min(20, Math.max(1, Number(v) || 1)) })} />
                  <MiniInput label="Reps" value={item.reps} onChange={(v) => setItem(di, ii, { reps: v })} />
                  <MiniInput label="Load" placeholder="RPE 8" value={item.load ?? ""} onChange={(v) => setItem(di, ii, { load: v || null })} />
                  <MiniInput label="Rest (s)" type="number" min={0} max={900} value={item.rest_sec ?? ""} onChange={(v) => setItem(di, ii, { rest_sec: v === "" ? null : Number(v) })} />
                  <MiniInput label="Tempo" placeholder="3-1-1" value={item.tempo ?? ""} onChange={(v) => setItem(di, ii, { tempo: v || null })} />
                  <label className="space-y-1 text-xs text-text-muted">
                    Superset
                    <Select className="h-9" value={item.superset ?? ""} onChange={(e) => setItem(di, ii, { superset: e.target.value || null })}>
                      <option value="">—</option>
                      {["A", "B", "C", "D"].map((s) => (
                        <option key={s}>{s}</option>
                      ))}
                    </Select>
                  </label>
                </div>
                <Input aria-label="Coaching note" placeholder="Coaching note (optional)" value={item.notes ?? ""} onChange={(e) => setItem(di, ii, { notes: e.target.value || null })} className="h-9" />
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="text-text-muted">Alternatives:</span>
                  {(item.alternative_exercise_ids ?? []).map((a) => (
                    <span key={a} className="inline-flex items-center gap-1 rounded-full bg-surface-muted px-2 py-0.5">
                      {names[a]?.name ?? "Exercise"}
                      <button
                        type="button"
                        aria-label={`Remove alternative ${names[a]?.name ?? ""}`}
                        onClick={() => setItem(di, ii, { alternative_exercise_ids: (item.alternative_exercise_ids ?? []).filter((x) => x !== a) })}
                      >
                        <X className="size-3" />
                      </button>
                    </span>
                  ))}
                  {(item.alternative_exercise_ids ?? []).length < 5 && (
                    <button type="button" className="font-medium text-accent-text hover:underline" onClick={() => setPicker({ day: di, alternativeFor: ii })}>
                      + add
                    </button>
                  )}
                </div>
              </div>
            ))}
            <Button size="sm" variant="secondary" onClick={() => setPicker({ day: di })}>
              <Plus aria-hidden /> Add exercise
            </Button>
          </CardContent>
        </Card>
      ))}
      {doc.days.length < 14 && (
        <Button variant="secondary" onClick={() => update((d) => ({ ...d, days: [...d.days, { title: `Day ${d.days.length + 1}`, notes: null, est_duration_min: null, exercises: [] }] }))}>
          <Plus aria-hidden /> Add day
        </Button>
      )}

      <ExercisePicker
        open={picker !== null}
        onClose={() => setPicker(null)}
        title={picker?.alternativeFor !== undefined ? "Add an approved alternative" : "Add exercise"}
        exclude={
          picker?.alternativeFor !== undefined
            ? [doc.days[picker.day]!.exercises[picker.alternativeFor]!.exercise_id, ...(doc.days[picker.day]!.exercises[picker.alternativeFor]!.alternative_exercise_ids ?? [])]
            : []
        }
        onPick={(e) => {
          if (!picker) return;
          setNames((n) => ({ ...n, [e.id]: { id: e.id, name: e.name, primary_muscle: e.primary_muscle, equipment: e.equipment } }));
          const day = doc.days[picker.day]!;
          if (picker.alternativeFor !== undefined) {
            const item = day.exercises[picker.alternativeFor]!;
            setItem(picker.day, picker.alternativeFor, { alternative_exercise_ids: [...(item.alternative_exercise_ids ?? []), e.id] });
          } else {
            setDay(picker.day, {
              exercises: [
                ...day.exercises,
                { exercise_id: e.id, sets: 3, reps: e.category === "cardio" ? "10 min" : "10", load: null, rest_sec: e.category === "cardio" ? 0 : 90, tempo: null, superset: null, notes: null, alternative_exercise_ids: [] },
              ],
            });
          }
        }}
      />
    </div>
  );
}

function MiniInput({ label, value, onChange, ...rest }: { label: string; value: string | number; onChange: (v: string) => void } & Omit<React.ComponentProps<"input">, "value" | "onChange">) {
  return (
    <label className="space-y-1 text-xs text-text-muted">
      {label}
      <Input className="h-9" value={value} onChange={(e) => onChange(e.target.value)} {...rest} />
    </label>
  );
}

export function ReadOnlyVersion({ version }: { version: WorkoutVersion }) {
  return (
    <div className="space-y-4">
      {(version.split_name || version.notes) && (
        <p className="text-sm text-text-muted">
          {version.weeks} weeks{version.split_name && ` · ${version.split_name}`}
          {version.notes && ` · ${version.notes}`}
        </p>
      )}
      {version.days.map((d) => (
        <Card key={d.id}>
          <CardHeader>
            <CardTitle className="text-base">
              {d.title} {d.est_duration_min && <span className="text-sm font-normal text-text-muted">· ~{d.est_duration_min} min</span>}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ol className="space-y-2 text-sm">
              {d.exercises.map((e) => (
                <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-2">
                  <span>
                    {e.superset && <Badge tone="neutral">{e.superset}</Badge>} <span className="font-medium">{e.exercise.name}</span>
                    {e.alternatives.length > 0 && <span className="text-xs text-text-muted"> · or {e.alternatives.map((a) => a.name).join(", ")}</span>}
                    {e.notes && <span className="block text-xs text-text-muted">{e.notes}</span>}
                  </span>
                  <span className="tabular text-text-muted">
                    {e.sets} × {e.reps}
                    {e.load && ` @ ${e.load}`}
                    {e.rest_sec ? ` · rest ${e.rest_sec}s` : ""}
                  </span>
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

function VersionViewer({ planId, versionId, onClose }: { planId: string; versionId: string; onClose: () => void }) {
  const { data, isPending, error } = useWorkoutVersion(planId, versionId);
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium">Version {data?.version_no} (read only)</p>
        <Button size="sm" variant="ghost" onClick={onClose}>
          Back to editor
        </Button>
      </div>
      {isPending ? <Skeleton className="h-64" /> : error ? <ErrorState error={error} title="Couldn't load the version" /> : <ReadOnlyVersion version={data} />}
    </div>
  );
}

function ArchiveButton({ plan }: { plan: WorkoutPlanDetail }) {
  const archive = useArchivePlan(plan.id);
  const archived = plan.status === "archived";
  return (
    <>
      <Button variant="ghost" size="sm" disabled={archive.isPending} onClick={() => archive.mutate(!archived)}>
        {archived ? "Unarchive" : "Archive"}
      </Button>
      {archive.error && <span className="text-xs text-danger">{errorText(archive.error)}</span>}
    </>
  );
}

function DetailsDialog({ open, onClose, plan }: { open: boolean; onClose: () => void; plan: WorkoutPlanDetail }) {
  const update = useUpdatePlan(plan.id);
  return (
    <Dialog open={open} onClose={onClose} title="Plan details">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          update.mutate(
            {
              name: String(f.get("name")).trim(),
              description: String(f.get("description") ?? "").trim() || null,
              goal: f.get("goal") as WorkoutPlanDetail["goal"],
              level: f.get("level") as WorkoutPlanDetail["level"],
            },
            { onSuccess: onClose },
          );
        }}
      >
        {update.error && <Alert tone="danger">{errorText(update.error)}</Alert>}
        <FormField label="Name" name="name" required defaultValue={plan.name} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Goal">
            {(id) => (
              <Select id={id} name="goal" defaultValue={plan.goal}>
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
              <Select id={id} name="level" defaultValue={plan.level}>
                <option value="beginner">Beginner</option>
                <option value="intermediate">Intermediate</option>
                <option value="advanced">Advanced</option>
              </Select>
            )}
          </Field>
        </div>
        <Field label="Description">{(id) => <Textarea id={id} name="description" defaultValue={plan.description ?? ""} />}</Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={update.isPending}>
            Save
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function PublishDialog({ open, onClose, plan }: { open: boolean; onClose: () => void; plan: WorkoutPlanDetail }) {
  const publish = usePublish(plan.id);
  return (
    <Dialog open={open} onClose={() => { publish.reset(); onClose(); }} title={`Publish v${plan.editable?.version_no ?? ""}`} description="Once published this version can't be changed. Further edits start a new draft.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          publish.mutate(
            { change_note: String(f.get("note") ?? "").trim() || null, move_active_assignments: f.get("move") === "on", ai_reviewed: f.get("ai_reviewed") === "on" },
            { onSuccess: () => { publish.reset(); onClose(); } },
          );
        }}
      >
        {publish.error && <Alert tone="danger">{errorText(publish.error)}</Alert>}
        <FormField label="What changed?" name="note" maxLength={300} placeholder="Added a fourth day, heavier squats" />
        {plan.origin === "ai_assisted" && (
          <label className="flex items-start gap-2 rounded-md border border-border p-3 text-sm">
            <input type="checkbox" name="ai_reviewed" required className="mt-0.5 size-4 accent-lime-strong" />
            <span>
              I&apos;ve reviewed every exercise, set and note in this AI-assisted draft and it suits this member
              <span className="block text-xs text-text-muted">Your approval is recorded. Members see that the plan was prepared with automated help and reviewed by their trainer.</span>
            </span>
          </label>
        )}
        {plan.active_assignments > 0 && (
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" name="move" defaultChecked className="mt-0.5 size-4 accent-lime-strong" />
            <span>
              Move the {plan.active_assignments} member(s) on this plan to the new version
              <span className="block text-xs text-text-muted">Their history on the old version is kept.</span>
            </span>
          </label>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={publish.isPending}>
            <Send aria-hidden /> Publish
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function DuplicateDialog({ open, onClose, plan, basePath }: { open: boolean; onClose: () => void; plan: WorkoutPlanDetail; basePath: string }) {
  const duplicate = useDuplicate(plan.id);
  const router = useRouter();
  return (
    <Dialog open={open} onClose={() => { duplicate.reset(); onClose(); }} title="Duplicate plan" description="Copies the latest version (the draft if there is one) into a new plan you can edit freely.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const name = String(new FormData(e.currentTarget).get("name")).trim();
          duplicate.mutate({ name, kind: "template", member_id: null }, { onSuccess: (p) => router.push(`${basePath}/${p.id}`) });
        }}
      >
        {duplicate.error && <Alert tone="danger">{errorText(duplicate.error)}</Alert>}
        <FormField label="New plan name" name="name" required defaultValue={`${plan.name} (copy)`} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={duplicate.isPending}>
            <Copy aria-hidden /> Duplicate
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
