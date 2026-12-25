"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Dumbbell,
  Flame,
  HeartPulse,
  Loader2,
  RotateCcw,
  Salad,
  Sparkles,
  TrendingUp,
  Trophy,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";
import { useSnooze } from "@/lib/pwa/local-flag";
import { cn } from "@/lib/utils";

type S = components["schemas"];
type Status = S["OnboardingStatusOut"];
type Answers = S["MemberOnboardingIn"];
type PlanState = S["OnboardingPlanOut"];
type Flag = NonNullable<Answers["medical_flags"]>[number];

const KEY = ["me", "onboarding"];
const BUSY = new Set(["queued", "running"]);

export function useMyOnboarding() {
  return useQuery({
    queryKey: KEY,
    queryFn: async () => unwrap(await api.GET("/api/v1/me/onboarding")),
    // Poll while plans are being generated.
    refetchInterval: (q) => {
      const d = q.state.data;
      return d && (BUSY.has(d.workout.status) || BUSY.has(d.nutrition.status))
        ? 3000
        : false;
    },
  });
}

function useOnboardingMutation(
  path: "/api/v1/me/onboarding" | "/api/v1/me/onboarding/retry",
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body?: Answers) =>
      path === "/api/v1/me/onboarding"
        ? unwrap(await api.POST("/api/v1/me/onboarding", { body: body! }))
        : unwrap(await api.POST("/api/v1/me/onboarding/retry")),
    onSuccess: (data) => qc.setQueryData(KEY, data),
  });
}

/** Refresh the member's plan screens once a generated plan lands. */
function useRefreshWhenReady(data: Status | undefined) {
  const qc = useQueryClient();
  const prev = useRef<string | null>(null);
  useEffect(() => {
    if (!data) return;
    const sig = `${data.workout.status}:${data.nutrition.status}`;
    if (prev.current && prev.current !== sig)
      void qc.invalidateQueries({ queryKey: ["me"], refetchType: "active" });
    prev.current = sig;
  }, [data, qc]);
}

// --- home entry point --------------------------------------------------------------------

/**
 * First open: the questionnaire takes over the home screen. Afterwards, a card shows the
 * plans' progress until they are ready.
 */
export function OnboardingGate({ children }: { children: ReactNode }) {
  const { data } = useMyOnboarding();
  const [skipped, skip] = useSnooze("onboarding", 7);
  const [open, setOpen] = useState(false);
  const [skippedPlans, setSkippedPlans] = useState<Record<string, string>>({});
  useRefreshWhenReady(data);

  if (data?.needs_onboarding && (!skipped || open)) {
    return (
      <OnboardingWizard
        status={data}
        onSkip={() => {
          skip();
          setOpen(false);
        }}
        onDone={(s) => setSkippedPlans(s)}
      />
    );
  }
  return (
    <div className="space-y-5">
      {data?.needs_onboarding && skipped && (
        <StartCard onStart={() => setOpen(true)} />
      )}
      {data && !data.needs_onboarding && (
        <PlanProgressCard status={data} skipped={skippedPlans} />
      )}
      {children}
    </div>
  );
}

function StartCard({ onStart }: { onStart: () => void }) {
  return (
    <section className="flex items-center gap-4 rounded-2xl bg-graphite p-4 ring-1 ring-border">
      <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-lime/15 text-lime">
        <Sparkles aria-hidden className="size-5" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-semibold">Get your personal plan</p>
        <p className="text-sm text-text-muted">
          A workout and meal plan built from your goals.
        </p>
      </div>
      <Button size="sm" variant="accent" onClick={onStart}>
        Start
      </Button>
    </section>
  );
}

function PlanProgressCard({
  status,
  skipped,
}: {
  status: Status;
  skipped: Record<string, string>;
}) {
  const retry = useOnboardingMutation("/api/v1/me/onboarding/retry");
  const rows = (
    [
      ["workout", "Workout plan", Dumbbell, "/m/train", status.workout],
      ["nutrition", "Meal plan", Salad, "/m/train/meals", status.nutrition],
    ] as const
  ).filter(([, , , , p]) => p.status !== "none" && p.status !== "unavailable");
  if (!rows.length) return null;
  const busy = rows.some(([, , , , p]) => BUSY.has(p.status));
  const failed = rows.some(([, , , , p]) => p.status === "failed");
  const waiting = rows.some(
    ([, , , , p]) => p.status === "succeeded" && !p.delivered,
  );
  // Once everything is delivered there's nothing left to say: the plans show in Train.
  if (!busy && !failed && !waiting) return null;

  return (
    <section
      aria-label="Your personal plans"
      className="space-y-3 rounded-2xl bg-graphite p-4 ring-1 ring-border"
    >
      <div className="flex items-center gap-2">
        <Sparkles aria-hidden className="size-4 text-lime" />
        <h2 className="font-semibold">Your personal plans</h2>
      </div>
      <ul className="space-y-2">
        {rows.map(([kind, label, Icon, href, p]) => (
          <li key={kind} className="flex items-start gap-3 text-sm">
            <Icon
              aria-hidden
              className="mt-0.5 size-4 shrink-0 text-text-muted"
            />
            <div className="min-w-0 flex-1">
              <p className="font-medium">{p.plan_name ?? label}</p>
              <PlanLine p={p} href={href} review={status.review_required} />
            </div>
          </li>
        ))}
      </ul>
      {Object.values(skipped).map((msg) => (
        <p key={msg} className="text-xs text-text-muted">
          {msg}
        </p>
      ))}
      {retry.error && (
        <Alert tone="danger">
          {retry.error instanceof ApiError
            ? retry.error.detail
            : "Couldn't retry."}
        </Alert>
      )}
      {failed && (
        <Button
          size="sm"
          variant="secondary"
          disabled={retry.isPending}
          onClick={() => retry.mutate(undefined)}
        >
          <RotateCcw aria-hidden /> Try again
        </Button>
      )}
    </section>
  );
}

function PlanLine({
  p,
  href,
  review,
}: {
  p: PlanState;
  href: string;
  review: boolean;
}) {
  if (BUSY.has(p.status))
    return (
      <p className="flex items-center gap-1.5 text-text-muted">
        <Loader2 aria-hidden className="size-3.5 animate-spin" /> Building from
        your answers…
      </p>
    );
  if (p.status === "failed")
    return <p className="text-danger">{p.error ?? "Something went wrong."}</p>;
  if (p.status === "succeeded" && !p.delivered)
    return (
      <p className="text-text-muted">
        {review
          ? "Ready. Your trainer is reviewing it before it appears here."
          : "Ready. Your trainer will assign it to you."}
      </p>
    );
  return (
    <Link href={href} className="text-lime hover:underline">
      Ready. Open it
    </Link>
  );
}

// --- questionnaire -----------------------------------------------------------------------

const GOALS = [
  {
    value: "lose_fat",
    label: "Lose fat",
    hint: "Burn fat and get leaner",
    icon: Flame,
  },
  {
    value: "build_muscle",
    label: "Build muscle",
    hint: "Add size and shape",
    icon: Dumbbell,
  },
  {
    value: "get_stronger",
    label: "Get stronger",
    hint: "Lift heavier",
    icon: Trophy,
  },
  {
    value: "improve_endurance",
    label: "Improve stamina",
    hint: "Last longer, breathe easier",
    icon: HeartPulse,
  },
  {
    value: "stay_fit",
    label: "Stay fit",
    hint: "Feel good and stay healthy",
    icon: TrendingUp,
  },
] as const;

const FLAGS: [Flag, string][] = [
  ["diabetes", "Diabetes"],
  ["hypertension", "High blood pressure"],
  ["heart_condition", "Heart condition"],
  ["thyroid", "Thyroid"],
  ["pcos", "PCOS"],
  ["kidney_disease", "Kidney disease"],
  ["pregnancy", "Pregnant"],
  ["lactation", "Breastfeeding"],
  ["injury", "Injury"],
  ["other", "Other"],
];

const STEPS = ["Goal", "Training", "About you", "Food", "Health"] as const;

function tags(s: string): string[] {
  return s
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);
}

function OnboardingWizard({
  status,
  onSkip,
  onDone,
}: {
  status: Status;
  onSkip: () => void;
  onDone: (skipped: Record<string, string>) => void;
}) {
  const pre = status.prefill;
  const submit = useOnboardingMutation("/api/v1/me/onboarding");
  const [step, setStep] = useState(0);
  const [a, setA] = useState({
    goal: "" as Answers["goal"] | "",
    level: "beginner" as Answers["level"],
    days_per_week: 3,
    session_minutes: 60,
    training_place: "gym" as NonNullable<Answers["training_place"]>,
    date_of_birth: pre.date_of_birth ?? "",
    sex: (pre.sex ?? "") as NonNullable<Answers["sex"]> | "",
    height_cm: pre.height_cm ? String(pre.height_cm) : "",
    weight_kg: pre.weight_kg ? String(pre.weight_kg) : "",
    activity_level: (pre.activity_level ?? "light") as NonNullable<
      Answers["activity_level"]
    >,
    dietary_preference: (pre.dietary_preference ?? "non_veg") as NonNullable<
      Answers["dietary_preference"]
    >,
    allergies: pre.allergies.join(", "),
    food_restrictions: pre.food_restrictions.join(", "),
    meals_per_day: 4,
    cuisine: "",
    medical_flags: [] as Flag[],
    health_data_consent: false,
    notes: "",
  });
  const set = <K extends keyof typeof a>(k: K, v: (typeof a)[K]) =>
    setA((p) => ({ ...p, [k]: v }));
  const wantsMeals = status.kinds.includes("nutrition");
  const wantsWorkout = status.kinds.includes("workout");

  const stepError = (): string | null => {
    if (step === 0 && !a.goal) return "Choose a goal";
    if (step === 2) {
      if (!pre.date_of_birth && !a.date_of_birth)
        return "Enter your date of birth";
      if (!pre.sex && !a.sex) return "Choose your sex";
      const h = Number(a.height_cm);
      const w = Number(a.weight_kg);
      if (!(h >= 100 && h <= 250)) return "Enter your height in cm (100–250)";
      if (!(w >= 20 && w <= 350)) return "Enter your weight in kg (20–350)";
    }
    if (step === 4 && a.medical_flags.length > 0 && !a.health_data_consent)
      return "Tick the consent box so we can use your health details, or clear them";
    return null;
  };
  const [shownError, setShownError] = useState<string | null>(null);

  const next = () => {
    const e = stepError();
    setShownError(e);
    if (e) return;
    if (step < STEPS.length - 1) {
      // Skip the food step when the gym's plan has no meal plans.
      setStep(step === 2 && !wantsMeals ? 4 : step + 1);
      return;
    }
    submit.mutate(
      {
        goal: a.goal as Answers["goal"],
        level: a.level,
        days_per_week: a.days_per_week,
        session_minutes: a.session_minutes,
        training_place: a.training_place,
        date_of_birth: pre.date_of_birth ? null : a.date_of_birth || null,
        sex: pre.sex ? null : a.sex || null,
        height_cm: a.height_cm,
        weight_kg: a.weight_kg,
        activity_level: a.activity_level,
        dietary_preference: a.dietary_preference,
        allergies: tags(a.allergies),
        food_restrictions: tags(a.food_restrictions),
        meals_per_day: a.meals_per_day,
        cuisine: a.cuisine.trim() || null,
        medical_flags: a.medical_flags,
        health_data_consent: a.health_data_consent,
        notes: a.notes.trim() || null,
      },
      { onSuccess: (d) => onDone(d.skipped ?? {}) },
    );
  };
  const back = () => {
    setShownError(null);
    setStep(step === 4 && !wantsMeals ? 2 : step - 1);
  };

  return (
    <div className="space-y-6 pt-2">
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <p className="text-xs font-medium uppercase tracking-wide text-lime">
            Step {step + 1} of {STEPS.length} · {STEPS[step]}
          </p>
          <button
            type="button"
            onClick={onSkip}
            className="text-sm text-text-muted hover:text-text"
          >
            Not now
          </button>
        </div>
        <div className="flex gap-1.5" aria-hidden>
          {STEPS.map((s, i) => (
            <span
              key={s}
              className={cn(
                "h-1 flex-1 rounded-full",
                i <= step ? "bg-lime" : "bg-surface-muted",
              )}
            />
          ))}
        </div>
      </div>

      {step === 0 && (
        <Step
          title="What's your main goal?"
          lead={`We'll build your ${[wantsWorkout && "workout", wantsMeals && "meal plan"].filter(Boolean).join(" and ")} around it.`}
        >
          <div className="grid gap-2" role="radiogroup" aria-label="Main goal">
            {GOALS.map((g) => (
              <button
                key={g.value}
                type="button"
                role="radio"
                aria-checked={a.goal === g.value}
                onClick={() => set("goal", g.value)}
                className={cn(
                  "flex items-center gap-3 rounded-xl p-3 text-left ring-1 transition-colors",
                  a.goal === g.value
                    ? "bg-lime/10 ring-lime"
                    : "bg-graphite ring-border hover:ring-text-muted",
                )}
              >
                <span
                  className={cn(
                    "flex size-10 items-center justify-center rounded-full",
                    a.goal === g.value
                      ? "bg-lime text-obsidian"
                      : "bg-surface-muted text-text",
                  )}
                >
                  <g.icon aria-hidden className="size-5" />
                </span>
                <span>
                  <span className="block font-semibold">{g.label}</span>
                  <span className="block text-sm text-text-muted">
                    {g.hint}
                  </span>
                </span>
              </button>
            ))}
          </div>
        </Step>
      )}

      {step === 1 && (
        <Step
          title="How do you train?"
          lead="So the plan fits your week and your experience."
        >
          <Field label="Experience">
            {(id) => (
              <Select
                id={id}
                value={a.level}
                onChange={(e) => set("level", e.target.value as typeof a.level)}
              >
                <option value="beginner">
                  Beginner: new or getting back into it
                </option>
                <option value="intermediate">
                  Intermediate: training regularly for 6+ months
                </option>
                <option value="advanced">
                  Advanced: training seriously for years
                </option>
              </Select>
            )}
          </Field>
          <Chips
            label="Days a week"
            value={a.days_per_week}
            options={[2, 3, 4, 5, 6].map((n) => [n, String(n)])}
            onChange={(v) => set("days_per_week", v)}
          />
          <Chips
            label="Minutes per session"
            value={a.session_minutes}
            options={[30, 45, 60, 75, 90].map((n) => [n, String(n)])}
            onChange={(v) => set("session_minutes", v)}
          />
          <Field label="Where do you train?">
            {(id) => (
              <Select
                id={id}
                value={a.training_place}
                onChange={(e) =>
                  set(
                    "training_place",
                    e.target.value as typeof a.training_place,
                  )
                }
              >
                <option value="gym">At the gym (full equipment)</option>
                <option value="home">At home with dumbbells</option>
                <option value="bodyweight">Anywhere, no equipment</option>
              </Select>
            )}
          </Field>
        </Step>
      )}

      {step === 2 && (
        <Step
          title="About you"
          lead="Used to work out your calories and protein. Only your gym sees these."
        >
          {!pre.date_of_birth && (
            <Field label="Date of birth">
              {(id) => (
                <Input
                  id={id}
                  type="date"
                  value={a.date_of_birth}
                  onChange={(e) => set("date_of_birth", e.target.value)}
                />
              )}
            </Field>
          )}
          {!pre.sex && (
            <Chips
              label="Sex"
              value={a.sex}
              options={[
                ["female", "Female"],
                ["male", "Male"],
                ["other", "Other"],
              ]}
              onChange={(v) => set("sex", v)}
            />
          )}
          <div className="grid grid-cols-2 gap-3">
            <Field label="Height (cm)">
              {(id) => (
                <Input
                  id={id}
                  inputMode="decimal"
                  value={a.height_cm}
                  onChange={(e) => set("height_cm", e.target.value)}
                  placeholder="170"
                />
              )}
            </Field>
            <Field label="Weight (kg)">
              {(id) => (
                <Input
                  id={id}
                  inputMode="decimal"
                  value={a.weight_kg}
                  onChange={(e) => set("weight_kg", e.target.value)}
                  placeholder="70"
                />
              )}
            </Field>
          </div>
          <Field label="Daily activity outside the gym">
            {(id) => (
              <Select
                id={id}
                value={a.activity_level}
                onChange={(e) =>
                  set(
                    "activity_level",
                    e.target.value as typeof a.activity_level,
                  )
                }
              >
                <option value="sedentary">Mostly sitting (desk job)</option>
                <option value="light">Lightly active (some walking)</option>
                <option value="moderate">
                  Moderately active (on my feet a lot)
                </option>
                <option value="active">Active (physical job)</option>
                <option value="very_active">
                  Very active (hard physical work)
                </option>
              </Select>
            )}
          </Field>
        </Step>
      )}

      {step === 3 && (
        <Step
          title="How do you eat?"
          lead="Your meal plan only uses foods that fit."
        >
          <Field label="Diet">
            {(id) => (
              <Select
                id={id}
                value={a.dietary_preference}
                onChange={(e) =>
                  set(
                    "dietary_preference",
                    e.target.value as typeof a.dietary_preference,
                  )
                }
              >
                <option value="non_veg">Non-vegetarian</option>
                <option value="eggetarian">Eggetarian</option>
                <option value="veg">Vegetarian</option>
                <option value="vegan">Vegan</option>
                <option value="jain">Jain</option>
              </Select>
            )}
          </Field>
          <Chips
            label="Meals a day"
            value={a.meals_per_day}
            options={[3, 4, 5, 6].map((n) => [n, String(n)])}
            onChange={(v) => set("meals_per_day", v)}
          />
          <Field
            label="Allergies"
            hint="Separate with commas, e.g. peanuts, shellfish"
          >
            {(id, d) => (
              <Input
                id={id}
                aria-describedby={d}
                value={a.allergies}
                onChange={(e) => set("allergies", e.target.value)}
              />
            )}
          </Field>
          <Field
            label="Foods you don't eat"
            hint="Separate with commas, e.g. mushroom, beef"
          >
            {(id, d) => (
              <Input
                id={id}
                aria-describedby={d}
                value={a.food_restrictions}
                onChange={(e) => set("food_restrictions", e.target.value)}
              />
            )}
          </Field>
          <Field label="Cuisine you prefer (optional)">
            {(id) => (
              <Input
                id={id}
                value={a.cuisine}
                onChange={(e) => set("cuisine", e.target.value)}
                placeholder="South Indian, North Indian…"
              />
            )}
          </Field>
        </Step>
      )}

      {step === 4 && (
        <Step
          title="Anything we should know?"
          lead="Plans are adjusted to stay safe for you. All optional."
        >
          <div className="space-y-2">
            <p className="text-sm font-medium">Health conditions</p>
            <div className="flex flex-wrap gap-2">
              {FLAGS.map(([v, label]) => {
                const on = a.medical_flags.includes(v);
                return (
                  <button
                    key={v}
                    type="button"
                    aria-pressed={on}
                    onClick={() =>
                      set(
                        "medical_flags",
                        on
                          ? a.medical_flags.filter((f) => f !== v)
                          : [...a.medical_flags, v],
                      )
                    }
                    className={cn(
                      "rounded-full px-3 py-1.5 text-sm ring-1",
                      on
                        ? "bg-lime text-obsidian ring-lime"
                        : "bg-graphite ring-border",
                    )}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          </div>
          {a.medical_flags.length > 0 && (
            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-0.5 size-4 accent-lime"
                checked={a.health_data_consent}
                onChange={(e) => set("health_data_consent", e.target.checked)}
              />
              I agree that my gym stores these health details to adjust my
              coaching.
            </label>
          )}
          <Field
            label="Injuries or notes for your coach"
            hint="e.g. knee pain on squats, prefer morning workouts"
          >
            {(id, d) => (
              <Textarea
                id={id}
                aria-describedby={d}
                maxLength={500}
                value={a.notes}
                onChange={(e) => set("notes", e.target.value)}
              />
            )}
          </Field>
        </Step>
      )}

      {(shownError || submit.error) && (
        <Alert tone="danger">
          {shownError ??
            (submit.error instanceof ApiError
              ? submit.error.detail
              : "Couldn't save your answers. Try again.")}
        </Alert>
      )}

      <div className="flex gap-3">
        {step > 0 && (
          <Button
            variant="secondary"
            size="lg"
            onClick={back}
            disabled={submit.isPending}
          >
            <ArrowLeft aria-hidden /> Back
          </Button>
        )}
        <Button
          variant="accent"
          size="lg"
          className="flex-1"
          onClick={next}
          disabled={submit.isPending}
        >
          {submit.isPending ? (
            <>
              <Loader2 aria-hidden className="animate-spin" /> Saving…
            </>
          ) : step === STEPS.length - 1 ? (
            <>
              <CheckCircle2 aria-hidden /> Build my plan
            </>
          ) : (
            <>
              Next <ArrowRight aria-hidden />
            </>
          )}
        </Button>
      </div>
    </div>
  );
}

function Step({
  title,
  lead,
  children,
}: {
  title: string;
  lead: string;
  children: ReactNode;
}) {
  return (
    <section className="space-y-4">
      <div>
        <h1 className="font-display text-2xl font-extrabold tracking-tight">
          {title}
        </h1>
        <p className="mt-1 text-sm text-text-muted">{lead}</p>
      </div>
      {children}
    </section>
  );
}

function Chips<T extends string | number>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T | "";
  options: [T, string][];
  onChange: (v: T) => void;
}) {
  return (
    <div className="space-y-1.5">
      <p className="text-sm font-medium">{label}</p>
      <div className="flex gap-2" role="radiogroup" aria-label={label}>
        {options.map(([v, text]) => (
          <button
            key={String(v)}
            type="button"
            role="radio"
            aria-checked={value === v}
            onClick={() => onChange(v)}
            className={cn(
              "h-11 flex-1 rounded-md text-sm font-medium ring-1 transition-colors",
              value === v
                ? "bg-lime text-obsidian ring-lime"
                : "bg-graphite ring-border hover:ring-text-muted",
            )}
          >
            {text}
          </button>
        ))}
      </div>
    </div>
  );
}

// --- changing diet later (Meals screen) --------------------------------------------------

const DIETS: [NonNullable<Answers["dietary_preference"]>, string][] = [
  ["non_veg", "Non-vegetarian"],
  ["eggetarian", "Eggetarian"],
  ["veg", "Vegetarian"],
  ["vegan", "Vegan"],
  ["jain", "Jain"],
];

/**
 * "Change my diet" on the Meals screen: new food answers rebuild the member's own meal plan.
 * Shows why it's unavailable (trainer's plan, weekly limit…) and the rebuild's progress.
 */
export function DietChange() {
  const { data } = useMyOnboarding();
  const [open, setOpen] = useState(false);
  useRefreshWhenReady(data);
  if (!data || data.diet.blocked_by === "unavailable") return null;
  const n = data.nutrition;
  const building = BUSY.has(n.status);

  return (
    <div className="space-y-2">
      {building && (
        <p className="flex items-center gap-2 rounded-md bg-lime/10 px-3 py-2 text-sm text-lime">
          <Loader2 aria-hidden className="size-4 animate-spin" /> Building your
          new meal plan…
        </p>
      )}
      {n.status === "failed" && n.error && (
        <Alert tone="danger">{n.error}</Alert>
      )}
      {n.status === "succeeded" && !n.delivered && data.review_required && (
        <p className="text-sm text-text-muted">
          Your new meal plan is ready. Your trainer is reviewing it.
        </p>
      )}
      {!building && (
        <div className="flex items-center justify-between gap-3">
          {data.diet.allowed ? (
            <span className="text-xs text-text-muted">
              Diet changed? Get a new plan built for you.
            </span>
          ) : (
            <span className="text-xs text-text-muted">{data.diet.reason}</span>
          )}
          {data.diet.allowed && (
            <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
              <Salad aria-hidden /> Change my diet
            </Button>
          )}
        </div>
      )}
      <DietDialog
        open={open}
        onClose={() => setOpen(false)}
        current={data.diet.current}
        review={data.review_required}
      />
    </div>
  );
}

function DietDialog({
  open,
  onClose,
  current,
  review,
}: {
  open: boolean;
  onClose: () => void;
  current: S["DietPrefs"];
  review: boolean;
}) {
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: async (body: S["DietChangeIn"]) =>
      unwrap(await api.POST("/api/v1/me/onboarding/diet", { body })),
    onSuccess: (data) => {
      qc.setQueryData(KEY, data);
      onClose();
    },
  });
  const [f, setF] = useState(() => ({
    dietary_preference: (current.dietary_preference ??
      "non_veg") as NonNullable<Answers["dietary_preference"]>,
    allergies: current.allergies.join(", "),
    food_restrictions: current.food_restrictions.join(", "),
    meals_per_day: current.meals_per_day,
    cuisine: current.cuisine ?? "",
    notes: "",
  }));
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) =>
    setF((p) => ({ ...p, [k]: v }));

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Change my diet"
      description={
        review
          ? "We'll build a new meal plan from your answers. Your trainer reviews it before it replaces your current one."
          : "We'll build a new meal plan from your answers. It replaces your current plan when it's ready."
      }
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate({
            dietary_preference: f.dietary_preference,
            allergies: tags(f.allergies),
            food_restrictions: tags(f.food_restrictions),
            meals_per_day: f.meals_per_day,
            cuisine: f.cuisine.trim() || null,
            notes: f.notes.trim() || null,
          });
        }}
      >
        <Field label="Diet">
          {(id) => (
            <Select
              id={id}
              value={f.dietary_preference}
              onChange={(e) =>
                set(
                  "dietary_preference",
                  e.target.value as typeof f.dietary_preference,
                )
              }
            >
              {DIETS.map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Chips
          label="Meals a day"
          value={f.meals_per_day}
          options={[3, 4, 5, 6].map((n) => [n, String(n)])}
          onChange={(v) => set("meals_per_day", v)}
        />
        <Field label="Allergies" hint="Separate with commas">
          {(id, d) => (
            <Input
              id={id}
              aria-describedby={d}
              value={f.allergies}
              onChange={(e) => set("allergies", e.target.value)}
            />
          )}
        </Field>
        <Field label="Foods you don't eat" hint="Separate with commas">
          {(id, d) => (
            <Input
              id={id}
              aria-describedby={d}
              value={f.food_restrictions}
              onChange={(e) => set("food_restrictions", e.target.value)}
            />
          )}
        </Field>
        <Field label="Cuisine you prefer (optional)">
          {(id) => (
            <Input
              id={id}
              value={f.cuisine}
              onChange={(e) => set("cuisine", e.target.value)}
            />
          )}
        </Field>
        <Field
          label="Anything else? (optional)"
          hint="e.g. lighter dinners, no sugar"
        >
          {(id, d) => (
            <Textarea
              id={id}
              aria-describedby={d}
              maxLength={500}
              value={f.notes}
              onChange={(e) => set("notes", e.target.value)}
            />
          )}
        </Field>
        {save.error && (
          <Alert tone="danger">
            {save.error instanceof ApiError
              ? save.error.detail
              : "Couldn't save. Try again."}
          </Alert>
        )}
        <div className="flex justify-end gap-2">
          <Button
            type="button"
            variant="secondary"
            onClick={onClose}
            disabled={save.isPending}
          >
            Cancel
          </Button>
          <Button type="submit" variant="accent" disabled={save.isPending}>
            {save.isPending ? (
              <Loader2 aria-hidden className="animate-spin" />
            ) : (
              <Sparkles aria-hidden />
            )}{" "}
            Build new plan
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
