"use client";

import { ArrowDown, ArrowLeft, ArrowUp, Copy, Eye, Pencil, Plus, Send, Sparkles, Trash2, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormField } from "@/components/forms/form-field";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { AssignPlanDialog } from "@/features/workouts/assign-dialog";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate, formatDateTime } from "@/lib/format";

import {
  DIET_LABEL,
  errorText,
  macroLine,
  macrosFor,
  sumMacros,
  toDoc,
  useArchiveNutrition,
  useDiscardNutritionDraft,
  useDuplicateNutrition,
  useNutritionPlan,
  useNutritionVersion,
  usePublishNutrition,
  useSaveNutritionDraft,
  useUpdateNutritionPlan,
  ZERO,
  type Diet,
  type Macros,
  type NutritionDoc,
  type NutritionPlanDetail,
  type NutritionVersion,
} from "./api";
import { SwapsDialog } from "@/features/ai/swaps-dialog";

import { FoodPicker } from "./food-picker";
import { DietSelect, PLAN_STATUS_TONE } from "./plans-list";

type MealDoc = NutritionDoc["meals"][number];
type OptionDoc = MealDoc["options"][number];
type FoodInfo = { name: string; per100: Macros };

function move<T>(list: T[], from: number, to: number): T[] {
  if (to < 0 || to >= list.length) return list;
  const copy = [...list];
  const [item] = copy.splice(from, 1);
  copy.splice(to, 0, item!);
  return copy;
}

/** Per-100 g values recovered from the version's snapshot so the editor can total live. */
function foodsOf(v: NutritionVersion | null | undefined): Record<string, FoodInfo> {
  const out: Record<string, FoodInfo> = {};
  for (const m of v?.meals ?? [])
    for (const o of m.options)
      for (const i of o.items) {
        const g = Number(i.grams) || 100;
        const k = 100 / g;
        out[i.food_id] = {
          name: i.food_name,
          per100: { kcal: i.macros.kcal * k, protein_g: i.macros.protein_g * k, carbs_g: i.macros.carbs_g * k, fat_g: i.macros.fat_g * k, fiber_g: i.macros.fiber_g * k },
        };
      }
  return out;
}

export function NutritionPlanBuilder({ planId, basePath }: { planId: string; basePath: string }) {
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const { data: plan, error, isPending, refetch } = useNutritionPlan(planId);
  const [viewing, setViewing] = useState<string | null>(null);
  const [dialog, setDialog] = useState<null | "details" | "publish" | "duplicate" | "assign">(null);

  if (isPending) return <Skeleton className="h-[32rem]" />;
  if (error) return <ErrorState error={error} title="Couldn't load this plan" onRetry={() => void refetch()} />;

  const draft = plan.editable?.status === "draft" ? plan.editable : null;
  const archived = plan.status === "archived";

  return (
    <div className="space-y-6">
      <Link href={basePath} className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Nutrition plans
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold">{plan.name}</h1>
            <Badge tone={PLAN_STATUS_TONE[plan.status]}>{plan.status}</Badge>
            {plan.origin === "ai_assisted" && <Badge tone="info">AI-assisted</Badge>}
          </div>
          <p className="text-sm text-text-muted">
            {plan.diet ? DIET_LABEL[plan.diet] : "Any diet"} · {plan.kind === "member" ? `personal plan for ${plan.member_name}` : "template"} · {plan.active_assignments} member(s) on it
          </p>
          {plan.description && <p className="max-w-2xl text-sm">{plan.description}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          {can("nutrition.manage") && !archived && (
            <Button variant="ghost" size="sm" onClick={() => setDialog("details")}>
              <Pencil aria-hidden /> Details
            </Button>
          )}
          {can("nutrition.manage") && (
            <Button variant="secondary" size="sm" onClick={() => setDialog("duplicate")}>
              <Copy aria-hidden /> Duplicate
            </Button>
          )}
          {can("nutrition.manage") && <ArchiveButton plan={plan} />}
          {can("nutrition.assign") && plan.current_version_id && !archived && (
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
              canEdit={can("nutrition.manage") && !archived}
              canPublish={can("nutrition.publish") && !archived && Boolean(draft)}
              canAi={can("ai.generate")}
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
      <AssignPlanDialog open={dialog === "assign"} onClose={() => setDialog(null)} plan={plan} target="nutrition" />
    </div>
  );
}

function Editor({ plan, canEdit, canPublish, canAi, onPublish }: { plan: NutritionPlanDetail; canEdit: boolean; canPublish: boolean; canAi: boolean; onPublish: () => void }) {
  const source = plan.editable;
  const isDraft = source?.status === "draft";
  const [editing, setEditing] = useState(isDraft);
  const [doc, setDoc] = useState<NutritionDoc>(() => toDoc(source));
  const [foods, setFoods] = useState<Record<string, FoodInfo>>(() => foodsOf(source));
  const [dirty, setDirty] = useState(false);
  const [picker, setPicker] = useState<null | { meal: number; option: number }>(null);
  const [swaps, setSwaps] = useState<number | null>(null);
  const swapMeal = swaps !== null ? doc.meals[swaps] : undefined;
  const save = useSaveNutritionDraft(plan.id);
  const discard = useDiscardNutritionDraft(plan.id);

  const update = (fn: (d: NutritionDoc) => NutritionDoc) => {
    setDoc((d) => fn(d));
    setDirty(true);
  };
  const setMeal = (i: number, patch: Partial<MealDoc>) => update((d) => ({ ...d, meals: d.meals.map((x, j) => (j === i ? { ...x, ...patch } : x)) }));
  const setOption = (mi: number, oi: number, patch: Partial<OptionDoc>) =>
    setMeal(mi, { options: doc.meals[mi]!.options.map((x, j) => (j === oi ? { ...x, ...patch } : x)) });

  const optionMacros = (o: OptionDoc) => sumMacros(o.items.map((it) => (foods[it.food_id] ? macrosFor(foods[it.food_id]!.per100, Number(it.grams) || 0) : ZERO)));
  const dayMacros = sumMacros(doc.meals.filter((m) => m.options[0]).map((m) => optionMacros(m.options[0]!)));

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
        <ReadOnlyNutrition version={source!} />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="sticky top-14 z-10 flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface/95 p-3 backdrop-blur">
        <p className="text-sm">
          {isDraft ? `Editing draft v${source?.version_no}` : "New draft"}
          {dirty && <span className="text-warning"> · unsaved changes</span>}
          <span className="block text-xs text-text-muted">Planned day: {macroLine(dayMacros)}</span>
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
          <FormField
            label="Calorie target (kcal)"
            type="number"
            min={800}
            max={6000}
            value={doc.kcal_target ?? ""}
            onChange={(e) => update((d) => ({ ...d, kcal_target: e.target.value ? Number(e.target.value) : null }))}
          />
          <FormField
            label="Protein target (g)"
            type="number"
            min={0}
            max={500}
            value={doc.protein_target_g ?? ""}
            onChange={(e) => update((d) => ({ ...d, protein_target_g: e.target.value ? Number(e.target.value) : null }))}
          />
          <FormField label="Notes for the member" value={doc.notes ?? ""} onChange={(e) => update((d) => ({ ...d, notes: e.target.value || null }))} />
        </CardContent>
      </Card>

      {doc.meals.map((meal, mi) => (
        <Card key={mi}>
          <CardHeader className="flex-row items-start gap-2">
            <div className="grid flex-1 gap-3 sm:grid-cols-[1fr_8rem]">
              <Input aria-label={`Meal ${mi + 1} name`} value={meal.name} onChange={(e) => setMeal(mi, { name: e.target.value })} className="font-semibold" />
              <Input aria-label={`Meal ${mi + 1} time`} type="time" value={meal.time_of_day ?? ""} onChange={(e) => setMeal(mi, { time_of_day: e.target.value || null })} />
            </div>
            <div className="flex">
              <Button size="icon" variant="ghost" aria-label="Move meal up" onClick={() => update((d) => ({ ...d, meals: move(d.meals, mi, mi - 1) }))}>
                <ArrowUp />
              </Button>
              <Button size="icon" variant="ghost" aria-label="Move meal down" onClick={() => update((d) => ({ ...d, meals: move(d.meals, mi, mi + 1) }))}>
                <ArrowDown />
              </Button>
              <Button size="icon" variant="ghost" aria-label={`Remove ${meal.name}`} onClick={() => update((d) => ({ ...d, meals: d.meals.filter((_, j) => j !== mi) }))}>
                <Trash2 />
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {meal.options.map((opt, oi) => (
              <div key={oi} className="space-y-2 rounded-md border border-border p-3">
                <div className="flex items-center gap-2">
                  <Badge tone={oi === 0 ? "success" : "neutral"}>{oi === 0 ? "Plan" : `Alternative ${oi}`}</Badge>
                  <Input aria-label="Option label" value={opt.label} onChange={(e) => setOption(mi, oi, { label: e.target.value })} className="h-9 flex-1" />
                  {oi > 0 && (
                    <Button size="icon" variant="ghost" aria-label="Make this the plan" title="Make this the planned option" onClick={() => setMeal(mi, { options: move(meal.options, oi, 0) })}>
                      <ArrowUp />
                    </Button>
                  )}
                  {meal.options.length > 1 && (
                    <Button size="icon" variant="ghost" aria-label="Remove option" onClick={() => setMeal(mi, { options: meal.options.filter((_, j) => j !== oi) })}>
                      <Trash2 />
                    </Button>
                  )}
                </div>
                <ul className="space-y-1.5">
                  {opt.items.map((it, ii) => (
                    <li key={ii} className="flex items-center gap-2 text-sm">
                      <span className="flex-1 truncate">{foods[it.food_id]?.name ?? "Food"}</span>
                      <Input
                        aria-label="Grams"
                        type="number"
                        min={1}
                        max={2000}
                        className="h-8 w-24"
                        value={String(it.grams)}
                        onChange={(e) => setOption(mi, oi, { items: opt.items.map((x, j) => (j === ii ? { ...x, grams: e.target.value } : x)) })}
                      />
                      <span className="w-6 text-xs text-text-muted">g</span>
                      <span className="tabular w-16 text-right text-xs text-text-muted">
                        {foods[it.food_id] ? Math.round(macrosFor(foods[it.food_id]!.per100, Number(it.grams) || 0).kcal) : 0} kcal
                      </span>
                      <Button size="icon" variant="ghost" aria-label="Remove food" onClick={() => setOption(mi, oi, { items: opt.items.filter((_, j) => j !== ii) })}>
                        <Trash2 />
                      </Button>
                    </li>
                  ))}
                </ul>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Button size="sm" variant="ghost" className="-ml-2" onClick={() => setPicker({ meal: mi, option: oi })}>
                    <Plus aria-hidden /> Add food
                  </Button>
                  <span className="text-xs text-text-muted">{macroLine(optionMacros(opt))}</span>
                </div>
              </div>
            ))}
            {meal.options.length < 5 && (
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => setMeal(mi, { options: [...meal.options, { label: `Alternative ${meal.options.length}`, items: [] }] })}>
                  <Plus aria-hidden /> Add approved alternative
                </Button>
                {canAi && (meal.options[0]?.items.length ?? 0) > 0 && (
                  <Button size="sm" variant="ghost" onClick={() => setSwaps(mi)}>
                    <Sparkles aria-hidden /> Suggest swaps
                  </Button>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      ))}
      {doc.meals.length < 10 && (
        <Button
          variant="secondary"
          onClick={() => update((d) => ({ ...d, meals: [...d.meals, { name: `Meal ${d.meals.length + 1}`, time_of_day: null, notes: null, options: [{ label: "Planned", items: [] }] }] }))}
        >
          <Plus aria-hidden /> Add meal
        </Button>
      )}

      {swapMeal && swapMeal.options[0] && (
        <SwapsDialog
          key={swaps}
          open
          onClose={() => setSwaps(null)}
          room={5 - swapMeal.options.length}
          base={{
            member_id: plan.member_id,
            diet: plan.diet,
            meal_name: swapMeal.name,
            items: swapMeal.options[0].items.map((i) => ({ food_id: i.food_id, grams: String(i.grams) })),
          }}
          onAdd={(o) => {
            const mi = swaps!;
            setFoods((cur) => {
              const next = { ...cur };
              for (const it of o.items) {
                const k = 100 / (Number(it.grams) || 100);
                next[it.food_id] = { name: it.food_name, per100: { kcal: it.kcal * k, protein_g: it.protein_g * k, carbs_g: it.carbs_g * k, fat_g: it.fat_g * k, fiber_g: it.fiber_g * k } };
              }
              return next;
            });
            update((d) => ({
              ...d,
              meals: d.meals.map((m, j) =>
                j === mi && m.options.length < 5 ? { ...m, options: [...m.options, { label: o.label.slice(0, 80), items: o.items.map((it) => ({ food_id: it.food_id, grams: String(it.grams) })) }] } : m,
              ),
            }));
          }}
        />
      )}

      <FoodPicker
        open={picker !== null}
        onClose={() => setPicker(null)}
        onPick={(f) => {
          if (!picker) return;
          setFoods((cur) => ({ ...cur, [f.id]: { name: f.name, per100: macrosFor(f, 100) } }));
          const opt = doc.meals[picker.meal]!.options[picker.option]!;
          setOption(picker.meal, picker.option, { items: [...opt.items, { food_id: f.id, grams: String(Number(f.serving_grams)) }] });
        }}
      />
    </div>
  );
}

export function ReadOnlyNutrition({ version }: { version: NutritionVersion }) {
  return (
    <div className="space-y-4">
      <p className="text-sm text-text-muted">
        Planned day: {macroLine(version.day_macros)}
        {version.kcal_target && ` · target ${version.kcal_target} kcal`}
        {version.protein_target_g && ` / ${version.protein_target_g} g protein`}
        {version.notes && ` · ${version.notes}`}
      </p>
      {version.meals.map((m) => (
        <Card key={m.id}>
          <CardHeader>
            <CardTitle className="text-base">
              {m.name} {m.time_of_day && <span className="text-sm font-normal text-text-muted">· {m.time_of_day}</span>}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {m.options.map((o, i) => (
              <div key={o.id} className="text-sm">
                <p className="flex flex-wrap items-baseline justify-between gap-2">
                  <span>
                    <Badge tone={i === 0 ? "success" : "neutral"}>{i === 0 ? "Plan" : "Alternative"}</Badge> <span className="font-medium">{o.label}</span>
                  </span>
                  <span className="tabular text-xs text-text-muted">{macroLine(o.macros)}</span>
                </p>
                <p className="text-text-muted">{o.items.map((it) => `${it.food_name} ${Number(it.grams)} g`).join(" · ")}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

function VersionViewer({ planId, versionId, onClose }: { planId: string; versionId: string; onClose: () => void }) {
  const { data, isPending, error } = useNutritionVersion(planId, versionId);
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium">Version {data?.version_no} (read only)</p>
        <Button size="sm" variant="ghost" onClick={onClose}>
          Back to editor
        </Button>
      </div>
      {isPending ? <Skeleton className="h-64" /> : error ? <ErrorState error={error} title="Couldn't load the version" /> : <ReadOnlyNutrition version={data} />}
    </div>
  );
}

function ArchiveButton({ plan }: { plan: NutritionPlanDetail }) {
  const archive = useArchiveNutrition(plan.id);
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

function DetailsDialog({ open, onClose, plan }: { open: boolean; onClose: () => void; plan: NutritionPlanDetail }) {
  const update = useUpdateNutritionPlan(plan.id);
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
              diet: (String(f.get("diet")) || null) as Diet | null,
            },
            { onSuccess: onClose },
          );
        }}
      >
        {update.error && <Alert tone="danger">{errorText(update.error)}</Alert>}
        <FormField label="Name" name="name" required defaultValue={plan.name} />
        <DietSelect name="diet" defaultValue={plan.diet} />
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

function PublishDialog({ open, onClose, plan }: { open: boolean; onClose: () => void; plan: NutritionPlanDetail }) {
  const publish = usePublishNutrition(plan.id);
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
        <FormField label="What changed?" name="note" maxLength={300} placeholder="Swapped dinner rice for millet" />
        {plan.origin === "ai_assisted" && (
          <label className="flex items-start gap-2 rounded-md border border-border p-3 text-sm">
            <input type="checkbox" name="ai_reviewed" required className="mt-0.5 size-4 accent-lime-strong" />
            <span>
              I&apos;ve reviewed every meal, portion and alternative in this AI-assisted draft and it suits this member
              <span className="block text-xs text-text-muted">Your approval is recorded. Members see that the plan was prepared with automated help and reviewed by their trainer.</span>
            </span>
          </label>
        )}
        {plan.active_assignments > 0 && (
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" name="move" defaultChecked className="mt-0.5 size-4 accent-lime-strong" />
            <span>
              Move the {plan.active_assignments} member(s) on this plan to the new version
              <span className="block text-xs text-text-muted">Their logs on the old version are kept.</span>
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

function DuplicateDialog({ open, onClose, plan, basePath }: { open: boolean; onClose: () => void; plan: NutritionPlanDetail; basePath: string }) {
  const duplicate = useDuplicateNutrition(plan.id);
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
