"use client";

import { Check, ChevronLeft, ChevronRight, Plus, Salad, Trash2, X } from "lucide-react";
import { useState } from "react";

import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { AI_DISCLOSURE } from "@/features/ai/api";
import { errorText, macroLine, round, useLogMeal, useMyDay, type Macros, type NutritionDay } from "@/features/nutrition/api";
import { FoodPicker } from "@/features/nutrition/food-picker";
import { cn } from "@/lib/utils";

import { DietChange } from "./onboarding";

type Meal = NonNullable<NutritionDay["version"]>["meals"][number];
type Logged = NutritionDay["logged"][number];

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const shift = (day: string, n: number) => {
  const d = new Date(`${day}T00:00:00`);
  d.setDate(d.getDate() + n);
  return iso(d);
};
const locked = "Nutrition plans aren't available at your gym yet.";

export function NutritionDayScreen() {
  const today = iso(new Date());
  const [day, setDay] = useState(today);
  const { data, error, isPending, refetch } = useMyDay(day);
  const log = useLogMeal(day);
  const oldest = shift(today, -7);

  const header = (
    <div className="flex items-center justify-between">
      <Button size="icon" variant="ghost" aria-label="Previous day" disabled={day <= oldest} onClick={() => setDay(shift(day, -1))}>
        <ChevronLeft />
      </Button>
      <p className="font-semibold">{day === today ? "Today" : new Date(`${day}T00:00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "short" })}</p>
      <Button size="icon" variant="ghost" aria-label="Next day" disabled={day >= today} onClick={() => setDay(shift(day, 1))}>
        <ChevronRight />
      </Button>
    </div>
  );

  if (isPending) return <Skeleton className="mt-4 h-96 rounded-lg" />;
  if (error) return <ErrorState error={error} title={errorText(error, locked)} onRetry={() => void refetch()} />;
  if (!data.version) {
    return (
      <div className="space-y-4 pt-2">
        {header}
        <EmptyState icon={Salad} title="No meal plan yet" description="Your trainer will assign one. Ask at the front desk if you're waiting." />
        <DietChange />
      </div>
    );
  }

  const logged = new Map(data.logged.map((l) => [l.meal_id, l]));
  const target = data.targets ? { kcal: data.targets.kcal, protein_g: data.targets.protein_g, carbs_g: data.targets.carbs_g, fat_g: data.targets.fat_g } : data.version.kcal_target ? { kcal: data.version.kcal_target, protein_g: data.version.protein_target_g ?? 0, carbs_g: 0, fat_g: 0 } : null;

  return (
    <div className="space-y-5 pb-24 pt-2">
      <div>
        <p className="text-sm text-text-muted">{data.plan_name}</p>
        <h1 className="font-display text-2xl font-extrabold">Meals</h1>
        {data.plan_origin === "ai_assisted" && <p className="text-xs text-text-muted">{AI_DISCLOSURE}</p>}
      </div>
      <DietChange />
      {header}
      <Totals eaten={data.eaten} target={target} planned={data.planned} />
      {log.error && <Alert tone="danger">{errorText(log.error, locked)}</Alert>}
      {data.version.notes && <p className="text-sm text-text-muted">{data.version.notes}</p>}
      <ul className="space-y-3">
        {data.version.meals.map((m) => (
          <MealRow key={m.id} meal={m} entry={logged.get(m.id)} busy={log.isPending} onLog={(body) => log.mutate({ mealId: m.id, body })} />
        ))}
      </ul>
    </div>
  );
}

/** Text bars, one per macro: eaten vs target, value and label always visible (no color-only meaning). */
function Totals({ eaten, target, planned }: { eaten: Macros; target: { kcal: number; protein_g: number; carbs_g: number; fat_g: number } | null; planned: Macros | null }) {
  const rows: [string, keyof Macros, string][] = [
    ["Calories", "kcal", "kcal"],
    ["Protein", "protein_g", "g"],
    ["Carbs", "carbs_g", "g"],
    ["Fat", "fat_g", "g"],
  ];
  return (
    <div className="space-y-2.5 rounded-lg border border-border bg-surface p-4">
      {rows.map(([label, k, unit]) => {
        const goal = target?.[k as keyof typeof target] || planned?.[k] || 0;
        const pct = goal ? Math.min(100, (eaten[k] / goal) * 100) : 0;
        return (
          <div key={k} className="space-y-1">
            <div className="flex items-baseline justify-between text-sm">
              <span className="text-text-muted">{label}</span>
              <span className="tabular">
                <strong>{round(eaten[k])}</strong>
                {goal ? <span className="text-text-muted"> / {round(goal)} {unit}</span> : ` ${unit}`}
              </span>
            </div>
            {goal > 0 && (
              <div className="h-1.5 overflow-hidden rounded-full bg-surface-muted" aria-hidden>
                <div className="h-full rounded-full bg-lime-strong" style={{ width: `${pct}%` }} />
              </div>
            )}
          </div>
        );
      })}
      {!target && <p className="text-xs text-text-muted">Bars show your planned day; your coach hasn&apos;t set targets yet.</p>}
    </div>
  );
}

function MealRow({ meal, entry, busy, onLog }: { meal: Meal; entry: Logged | undefined; busy: boolean; onLog: (body: Parameters<ReturnType<typeof useLogMeal>["mutate"]>[0]["body"]) => void }) {
  const [open, setOpen] = useState(false);
  const [portion, setPortion] = useState(1);
  const [custom, setCustom] = useState<{ food_id: string; name: string; grams: string }[]>([]);
  const [picking, setPicking] = useState(false);
  const planned = meal.options[0];
  const chosenLabel = entry
    ? entry.choice === "skipped"
      ? "Skipped"
      : entry.choice === "custom"
        ? `Something else: ${entry.custom_items.map((i) => i.food_name).join(", ")}`
        : (meal.options.find((o) => o.id === entry.option_id)?.label ?? planned?.label ?? "")
    : null;

  return (
    <li className={cn("rounded-lg border bg-surface p-4", entry ? "border-lime-strong/40" : "border-border")}>
      <button type="button" className="flex w-full items-start justify-between gap-3 text-left" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <div className="min-w-0">
          <p className="font-semibold">
            {meal.name} {meal.time_of_day && <span className="text-sm font-normal text-text-muted">· {meal.time_of_day}</span>}
          </p>
          <p className="truncate text-sm text-text-muted">{chosenLabel ?? planned?.items.map((i) => `${i.food_name} ${Number(i.grams)} g`).join(" · ")}</p>
        </div>
        {entry ? (
          <Badge tone={entry.choice === "skipped" ? "neutral" : "success"}>
            {entry.choice === "skipped" ? "Skipped" : <><Check aria-hidden className="size-3" /> {round(entry.macros.kcal)} kcal</>}
          </Badge>
        ) : (
          <Badge tone="neutral">{planned ? `${round(planned.macros.kcal)} kcal` : "—"}</Badge>
        )}
      </button>

      {open && (
        <div className="mt-3 space-y-3 border-t border-border pt-3">
          <div className="flex items-center gap-2 text-sm">
            <span className="text-text-muted">Portion</span>
            {[0.5, 0.75, 1, 1.25, 1.5].map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPortion(p)}
                className={cn("rounded-full border px-2.5 py-0.5 tabular", portion === p ? "border-obsidian bg-obsidian text-cloud" : "border-border")}
              >
                {p}×
              </button>
            ))}
          </div>
          {meal.options.map((o, i) => (
            <div key={o.id} className="flex items-start justify-between gap-3 rounded-md bg-surface-muted p-3">
              <div className="min-w-0 text-sm">
                <p className="font-medium">
                  {i === 0 ? "Plan" : "Alternative"}: {o.label}
                </p>
                <p className="text-text-muted">{o.items.map((it) => `${it.food_name} ${Number(it.grams)} g`).join(" · ")}</p>
                <p className="text-xs text-text-muted">{macroLine(o.macros)}</p>
              </div>
              <Button
                size="sm"
                disabled={busy}
                onClick={() => {
                  onLog(i === 0 ? { choice: "planned", portion: String(portion), custom_items: [] } : { choice: "alternative", option_id: o.id, portion: String(portion), custom_items: [] });
                  setOpen(false);
                }}
              >
                Ate this
              </Button>
            </div>
          ))}

          <div className="space-y-2 rounded-md border border-dashed border-border p-3 text-sm">
            <p className="font-medium">Ate something else</p>
            {custom.map((c, i) => (
              <div key={i} className="flex items-center gap-2">
                <span className="flex-1 truncate">{c.name}</span>
                <Input aria-label="Grams" type="number" min={1} max={2000} className="h-8 w-20" value={c.grams} onChange={(e) => setCustom((cur) => cur.map((x, j) => (j === i ? { ...x, grams: e.target.value } : x)))} />
                <span className="text-xs text-text-muted">g</span>
                <Button size="icon" variant="ghost" aria-label="Remove" onClick={() => setCustom((cur) => cur.filter((_, j) => j !== i))}>
                  <X />
                </Button>
              </div>
            ))}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="ghost" className="-ml-2" onClick={() => setPicking(true)}>
                <Plus aria-hidden /> Add food
              </Button>
              {custom.length > 0 && (
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={busy}
                  onClick={() => {
                    onLog({ choice: "custom", portion: "1", custom_items: custom.map((c) => ({ food_id: c.food_id, grams: c.grams || "1" })) });
                    setCustom([]);
                    setOpen(false);
                  }}
                >
                  Save
                </Button>
              )}
            </div>
          </div>

          <div className="flex justify-between">
            <Button
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => {
                onLog({ choice: "skipped", portion: "1", custom_items: [] });
                setOpen(false);
              }}
            >
              Skipped this meal
            </Button>
            {entry && (
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => onLog(null)}>
                <Trash2 aria-hidden /> Clear
              </Button>
            )}
          </div>
          <FoodPicker self open={picking} onClose={() => setPicking(false)} onPick={(f) => setCustom((cur) => [...cur, { food_id: f.id, name: f.name, grams: String(Number(f.serving_grams)) }])} />
        </div>
      )}
    </li>
  );
}
