"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Clock,
  Dumbbell,
  Flame,
  Layers,
  Play,
  Repeat,
  Timer,
  Trophy,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AI_DISCLOSURE } from "@/features/ai/api";
import type { MyWorkout, WorkoutLog } from "@/features/workouts/api";
import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

import { ExerciseTutorialSheet, HowToButton } from "./exercise-tutorial";

type Day = MyWorkout["version"]["days"][number];
type Item = Day["exercises"][number];

const KEY = ["me", "workout"] as const;
const errorText = (e: unknown) =>
  e instanceof ApiError
    ? e.isFeatureLocked
      ? "Workout plans aren't available at your gym yet."
      : e.detail
    : "Something went wrong. Try again.";

function useLogMutation<T>(fn: (input: T) => Promise<WorkoutLog>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (log) =>
      qc.setQueryData(KEY, (old: { workout: MyWorkout | null } | undefined) =>
        old?.workout
          ? {
              workout: {
                ...old.workout,
                active_log: log.status === "in_progress" ? log : null,
              },
            }
          : old,
      ),
  });
}

export function TrainScreen() {
  const qc = useQueryClient();
  const { data, error, isPending, refetch } = useQuery({
    queryKey: KEY,
    queryFn: async () => unwrap(await api.GET("/api/v1/me/workouts/plan")),
  });
  const [dayId, setDayId] = useState<string | null>(null);
  const [rest, setRest] = useState<{ until: number; total: number } | null>(
    null,
  );
  const [finished, setFinished] = useState<WorkoutLog | null>(null);
  const [howTo, setHowTo] = useState<string | null>(null);

  const start = useLogMutation(async (day_id: string) =>
    unwrap(await api.POST("/api/v1/me/workouts/logs", { body: { day_id } })),
  );
  const w = data?.workout;
  const active = w?.active_log ?? null;
  const selected =
    dayId ??
    active?.day_id ??
    w?.suggested_day_id ??
    w?.version.days[0]?.id ??
    null;
  const day = w?.version.days.find((d) => d.id === selected);

  if (isPending) return <Skeleton className="mt-4 h-96 rounded-lg" />;
  if (error)
    return (
      <ErrorState
        error={error}
        title="Couldn't load your workout"
        onRetry={() => void refetch()}
      />
    );
  if (!w) {
    return (
      <div className="pt-4">
        <EmptyState
          icon={Dumbbell}
          title="No workout plan yet"
          description="Your trainer will assign one. Ask at the front desk if you're waiting."
        />
      </div>
    );
  }

  if (finished) {
    const sets = finished.sets.filter((s) => s.completed);
    const volume = sets.reduce(
      (n, s) => n + (s.weight_kg ? Number(s.weight_kg) * (s.reps ?? 0) : 0),
      0,
    );
    return (
      <div className="space-y-6 pt-8 text-center">
        <div className="relative mx-auto flex size-28 items-center justify-center">
          <span
            aria-hidden
            className="absolute inset-0 animate-ping rounded-full bg-lime/20 [animation-iteration-count:2]"
          />
          <span className="relative flex size-28 items-center justify-center rounded-full bg-lime text-obsidian shadow-[0_0_60px_-10px] shadow-lime">
            <Trophy aria-hidden className="size-12" />
          </span>
        </div>
        <div>
          <h1 className="font-display text-4xl font-extrabold tracking-tight">
            Workout done!
          </h1>
          <p className="mt-1 text-text-muted">{finished.day_title}</p>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Stat icon={Layers} label="Sets logged" value={String(sets.length)} />
          <Stat
            icon={Flame}
            label="Volume"
            value={volume ? `${Math.round(volume).toLocaleString()} kg` : "—"}
          />
        </div>
        <Button
          size="lg"
          className="w-full"
          onClick={() => {
            setFinished(null);
            setDayId(null);
            void qc.invalidateQueries({ queryKey: KEY });
          }}
        >
          Back to my plan
        </Button>
      </div>
    );
  }

  const totalSets = day?.exercises.reduce((n, e) => n + e.sets, 0) ?? 0;
  const minutes =
    day?.est_duration_min ??
    (day
      ? Math.round(
          day.exercises.reduce(
            (n, e) => n + e.sets * (45 + (e.rest_sec ?? 60)),
            0,
          ) / 60,
        )
      : 0);

  return (
    <div className="space-y-5 pb-24 pt-2">
      {/* Hero */}
      <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-graphite-2 via-graphite to-obsidian p-5 ring-1 ring-border">
        <span
          aria-hidden
          className="pointer-events-none absolute -right-16 -top-16 size-48 rounded-full bg-lime/15 blur-3xl"
        />
        <span
          aria-hidden
          className="pointer-events-none absolute -bottom-10 right-6 size-24 rounded-full bg-lime/10 blur-2xl"
        />
        <p className="relative text-xs font-semibold uppercase tracking-widest text-lime">
          {active ? "In progress" : w.plan_name}
        </p>
        <h1 className="relative mt-1 font-display text-3xl font-extrabold leading-tight tracking-tight">
          {day?.title ?? "Your plan"}
        </h1>
        {day && (
          <div className="relative mt-4 grid grid-cols-3 gap-2">
            <HeroStat
              icon={Dumbbell}
              value={String(day.exercises.length)}
              label="exercises"
            />
            <HeroStat icon={Layers} value={String(totalSets)} label="sets" />
            <HeroStat icon={Clock} value={`~${minutes}`} label="min" />
          </div>
        )}
        <p className="relative mt-4 flex items-center gap-1.5 text-xs text-text-muted">
          <Flame aria-hidden className="size-3.5 text-lime" />{" "}
          {w.workouts_last_30_days} workout
          {w.workouts_last_30_days === 1 ? "" : "s"} in the last 30 days
        </p>
        {w.plan_origin === "ai_assisted" && (
          <p className="relative mt-1 text-[11px] text-text-muted">
            {AI_DISCLOSURE}
          </p>
        )}
      </section>

      {!active && (
        <div
          role="tablist"
          aria-label="Plan days"
          className="-mx-4 flex snap-x gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none]"
        >
          {w.version.days.map((d, i) => {
            const last = w.last_completed[d.id];
            const sel = d.id === selected;
            return (
              <button
                key={d.id}
                role="tab"
                type="button"
                aria-selected={sel}
                onClick={() => setDayId(d.id)}
                className={cn(
                  "relative min-w-[8.5rem] shrink-0 snap-start rounded-2xl border p-3 text-left transition active:scale-[0.98]",
                  sel
                    ? "border-lime bg-lime text-obsidian shadow-lg shadow-lime/20"
                    : "border-border bg-graphite",
                )}
              >
                <span
                  className={cn(
                    "text-[11px] font-semibold uppercase tracking-wider",
                    sel ? "text-obsidian/70" : "text-text-muted",
                  )}
                >
                  Day {i + 1}
                  {d.id === w.suggested_day_id && (
                    <span
                      className={cn(
                        "ml-1",
                        sel ? "text-obsidian" : "text-lime",
                      )}
                    >
                      · next
                    </span>
                  )}
                </span>
                <span className="mt-0.5 block truncate font-semibold">
                  {d.title}
                </span>
                <span
                  className={cn(
                    "mt-1 flex items-center gap-1 text-[11px]",
                    sel ? "text-obsidian/70" : "text-text-muted",
                  )}
                >
                  {last ? (
                    <>
                      <Check aria-hidden className="size-3" />{" "}
                      {formatDate(last)}
                    </>
                  ) : (
                    "Not done yet"
                  )}
                </span>
              </button>
            );
          })}
        </div>
      )}

      {start.error && <Alert tone="danger">{errorText(start.error)}</Alert>}

      {day &&
        (active && active.day_id === day.id ? (
          <ActiveWorkout
            workout={w}
            day={day}
            log={active}
            onHowTo={setHowTo}
            onRest={(sec) =>
              sec > 0 && setRest({ until: Date.now() + sec * 1000, total: sec })
            }
            onFinished={setFinished}
          />
        ) : (
          <>
            {active && (
              <Alert tone="info">
                You have an unfinished{" "}
                {w.version.days.find((d) => d.id === active.day_id)?.title}{" "}
                workout. Starting this one closes it.
              </Alert>
            )}
            {day.notes && (
              <p className="rounded-2xl bg-graphite p-3 text-sm text-text-muted">
                {day.notes}
              </p>
            )}
            <DayPreview day={day} workout={w} onHowTo={setHowTo} />
            <div className="sticky bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-10 pt-2">
              <Button
                size="lg"
                className="h-14 w-full rounded-2xl text-base font-bold shadow-xl shadow-lime/20"
                disabled={start.isPending}
                onClick={() => start.mutate(day.id)}
              >
                <Play aria-hidden className="fill-current" />{" "}
                {start.isPending ? "Starting…" : "Start workout"}
              </Button>
            </div>
          </>
        ))}

      {rest && (
        <RestTimer
          rest={rest}
          onDone={() => setRest(null)}
          onAdd={(s) =>
            setRest((r) =>
              r ? { until: r.until + s * 1000, total: r.total + s } : r,
            )
          }
        />
      )}

      <ExerciseTutorialSheet
        exerciseId={howTo}
        onClose={() => setHowTo(null)}
      />
    </div>
  );
}

function HeroStat({
  icon: Icon,
  value,
  label,
}: {
  icon: typeof Dumbbell;
  value: string;
  label: string;
}) {
  return (
    <div className="rounded-2xl bg-black/25 px-3 py-2.5 backdrop-blur">
      <Icon aria-hidden className="size-4 text-lime" />
      <p className="mt-1 font-display text-xl font-extrabold tabular leading-none">
        {value}
      </p>
      <p className="text-[11px] text-text-muted">{label}</p>
    </div>
  );
}

function Stat({
  icon: Icon,
  label,
  value,
}: {
  icon: typeof Dumbbell;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-2xl bg-graphite p-4 text-left ring-1 ring-border">
      <Icon aria-hidden className="size-5 text-lime" />
      <p className="mt-2 font-display text-2xl font-extrabold tabular">
        {value}
      </p>
      <p className="text-xs text-text-muted">{label}</p>
    </div>
  );
}

function lastTime(w: MyWorkout, exerciseId: string): string | null {
  const p = w.last_performance.find((x) => x.exercise_id === exerciseId);
  if (!p || !p.sets.length) return null;
  return `Last (${formatDate(p.performed_on)}): ${p.sets
    .map((s) =>
      s.weight_kg
        ? `${Number(s.weight_kg)}kg×${s.reps ?? "?"}`
        : `${s.reps ?? s.duration_sec ?? "?"}`,
    )
    .join(", ")}`;
}

function TargetChips({ item }: { item: Item }) {
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      <span className="inline-flex items-center gap-1 rounded-full bg-graphite-2 px-2.5 py-1 text-xs font-semibold tabular">
        <Repeat aria-hidden className="size-3 text-lime" /> {item.sets} ×{" "}
        {item.reps}
      </span>
      {item.load && (
        <span className="rounded-full bg-graphite-2 px-2.5 py-1 text-xs font-semibold">
          {item.load}
        </span>
      )}
      {item.rest_sec ? (
        <span className="inline-flex items-center gap-1 rounded-full bg-graphite-2 px-2.5 py-1 text-xs text-text-muted tabular">
          <Timer aria-hidden className="size-3" /> {item.rest_sec}s rest
        </span>
      ) : null}
      {item.tempo && (
        <span className="rounded-full bg-graphite-2 px-2.5 py-1 text-xs text-text-muted">
          Tempo {item.tempo}
        </span>
      )}
    </div>
  );
}

function DayPreview({
  day,
  workout,
  onHowTo,
}: {
  day: Day;
  workout: MyWorkout;
  onHowTo: (id: string) => void;
}) {
  return (
    <ol className="space-y-3">
      {day.exercises.map((e, i) => (
        <li
          key={e.id}
          className="flex gap-3 rounded-2xl bg-graphite p-4 ring-1 ring-border"
        >
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-graphite-2 font-display text-lg font-extrabold text-lime">
            {i + 1}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-start gap-2">
              <div className="min-w-0 flex-1">
                <p className="font-semibold leading-snug">{e.exercise.name}</p>
                <p className="text-xs capitalize text-text-muted">
                  {[e.exercise.primary_muscle, ...e.exercise.equipment]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </div>
              <HowToButton
                label={e.exercise.name}
                onClick={() => onHowTo(e.exercise.id)}
              />
            </div>
            <TargetChips item={e} />
            {e.notes && (
              <p className="mt-2 text-xs text-text-muted">“{e.notes}”</p>
            )}
            {lastTime(workout, e.exercise.id) && (
              <p className="mt-2 text-xs text-lime/80">
                {lastTime(workout, e.exercise.id)}
              </p>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}

function ActiveWorkout({
  workout,
  day,
  log,
  onRest,
  onFinished,
  onHowTo,
}: {
  workout: MyWorkout;
  day: Day;
  log: WorkoutLog;
  onRest: (sec: number) => void;
  onFinished: (log: WorkoutLog) => void;
  onHowTo: (id: string) => void;
}) {
  const [effort, setEffort] = useState(7);
  const complete = useLogMutation(async () =>
    unwrap(
      await api.POST("/api/v1/me/workouts/logs/{log_id}/complete", {
        params: { path: { log_id: log.id } },
        body: { perceived_effort: effort, notes: null },
      }),
    ),
  );
  const abandon = useLogMutation(async () =>
    unwrap(
      await api.POST("/api/v1/me/workouts/logs/{log_id}/abandon", {
        params: { path: { log_id: log.id } },
      }),
    ),
  );
  const done = log.sets.filter((s) => s.completed).length;
  const total = day.exercises.reduce((n, e) => n + e.sets, 0);

  return (
    <div className="space-y-4">
      <div className="sticky top-[calc(3.5rem+env(safe-area-inset-top))] z-10 -mx-4 bg-bg/90 px-4 py-2 backdrop-blur">
        <div className="flex items-center justify-between text-xs">
          <span className="font-semibold">
            {done} / {total} sets
          </span>
          <span className="tabular text-lime">
            {Math.round((done / Math.max(1, total)) * 100)}%
          </span>
        </div>
        <div
          className="mt-1.5 h-2 overflow-hidden rounded-full bg-graphite-2"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={total}
          aria-valuenow={done}
          aria-label="Sets done"
        >
          <div
            className="h-full rounded-full bg-gradient-to-r from-lime/70 to-lime transition-all duration-500"
            style={{
              width: `${Math.min(100, (done / Math.max(1, total)) * 100)}%`,
            }}
          />
        </div>
      </div>
      {day.exercises.map((item, i) => (
        <ExerciseCard
          key={item.id}
          index={i + 1}
          workout={workout}
          item={item}
          log={log}
          onRest={onRest}
          onHowTo={onHowTo}
        />
      ))}
      {(complete.error || abandon.error) && (
        <Alert tone="danger">
          {errorText(complete.error ?? abandon.error)}
        </Alert>
      )}
      <section className="space-y-3 rounded-2xl bg-graphite p-4 ring-1 ring-border">
        <label className="block text-sm font-medium">
          How hard was it?{" "}
          <span className="tabular text-lime">{effort}/10</span>
          <input
            type="range"
            min={1}
            max={10}
            value={effort}
            onChange={(e) => setEffort(Number(e.target.value))}
            className="mt-2 w-full accent-lime"
          />
        </label>
        <Button
          size="lg"
          className="h-14 w-full rounded-2xl text-base font-bold"
          disabled={complete.isPending || done === 0}
          onClick={() => complete.mutate(undefined, { onSuccess: onFinished })}
        >
          <Check aria-hidden /> Finish workout
        </Button>
        <button
          type="button"
          className="w-full text-center text-xs text-text-muted"
          disabled={abandon.isPending}
          onClick={() => abandon.mutate(undefined)}
        >
          Stop without saving as done
        </button>
      </section>
    </div>
  );
}

function ExerciseCard({
  index,
  workout,
  item,
  log,
  onRest,
  onHowTo,
}: {
  index: number;
  workout: MyWorkout;
  item: Item;
  log: WorkoutLog;
  onRest: (sec: number) => void;
  onHowTo: (id: string) => void;
}) {
  const logged = log.sets.filter((s) => s.day_exercise_id === item.id);
  const [exerciseId, setExerciseId] = useState(
    logged[0]?.exercise_id ?? item.exercise.id,
  );
  const rows = Math.max(item.sets, ...logged.map((s) => s.set_no));
  const options = [item.exercise, ...item.alternatives];
  const current = options.find((o) => o.id === exerciseId) ?? item.exercise;
  const doneHere = logged.filter((s) => s.completed).length;
  const complete = doneHere >= item.sets;
  return (
    <section
      className={cn(
        "space-y-3 rounded-2xl bg-graphite p-4 ring-1 transition",
        complete ? "ring-lime/50" : "ring-border",
      )}
      aria-label={current.name}
    >
      <div className="flex items-start gap-3">
        <span
          className={cn(
            "flex size-10 shrink-0 items-center justify-center rounded-xl font-display text-lg font-extrabold",
            complete ? "bg-lime text-obsidian" : "bg-graphite-2 text-lime",
          )}
        >
          {complete ? <Check aria-hidden className="size-5" /> : index}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-lg font-semibold leading-snug">{current.name}</p>
          <p className="text-xs capitalize text-text-muted">
            {[current.primary_muscle, ...current.equipment]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        <HowToButton label={current.name} onClick={() => onHowTo(current.id)} />
      </div>
      <TargetChips item={item} />
      {item.notes && <p className="text-xs text-text-muted">“{item.notes}”</p>}
      {lastTime(workout, current.id) && (
        <p className="text-xs text-lime/80">{lastTime(workout, current.id)}</p>
      )}
      {item.alternatives.length > 0 && (
        <label className="flex items-center gap-2 text-xs text-text-muted">
          Swap for
          <select
            className="rounded-md border border-border bg-surface px-2 py-1 text-text"
            value={exerciseId}
            onChange={(e) => setExerciseId(e.target.value)}
            disabled={logged.length > 0}
          >
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <ul className="space-y-2">
        {Array.from({ length: rows }, (_, i) => i + 1).map((n) => (
          <SetRow
            key={n}
            logId={log.id}
            item={item}
            exerciseId={exerciseId}
            setNo={n}
            existing={logged.find((s) => s.set_no === n)}
            onLogged={() => onRest(item.rest_sec ?? 0)}
          />
        ))}
      </ul>
    </section>
  );
}

function SetRow({
  logId,
  item,
  exerciseId,
  setNo,
  existing,
  onLogged,
}: {
  logId: string;
  item: Item;
  exerciseId: string;
  setNo: number;
  existing: WorkoutLog["sets"][number] | undefined;
  onLogged: () => void;
}) {
  const repsGuess = useMemo(
    () => item.reps.match(/\d+/)?.[0] ?? "",
    [item.reps],
  );
  const [reps, setReps] = useState(existing?.reps?.toString() ?? repsGuess);
  const [kg, setKg] = useState(
    existing?.weight_kg != null ? String(Number(existing.weight_kg)) : "",
  );
  const save = useLogMutation(async () =>
    unwrap(
      await api.PUT("/api/v1/me/workouts/logs/{log_id}/sets", {
        params: { path: { log_id: logId } },
        body: {
          day_exercise_id: item.id,
          exercise_id: exerciseId,
          set_no: setNo,
          reps: reps === "" ? null : Number(reps),
          weight_kg: kg === "" ? null : kg,
          completed: true,
        },
      }),
    ),
  );
  const remove = useLogMutation(async () =>
    unwrap(
      await api.DELETE(
        "/api/v1/me/workouts/logs/{log_id}/sets/{day_exercise_id}/{set_no}",
        {
          params: {
            path: { log_id: logId, day_exercise_id: item.id, set_no: setNo },
          },
        },
      ),
    ),
  );
  const isDone = Boolean(existing?.completed);
  return (
    <li
      className={cn(
        "flex items-center gap-2 rounded-xl p-1 transition",
        isDone && "bg-lime/10",
      )}
    >
      <span
        className={cn(
          "flex size-8 shrink-0 items-center justify-center rounded-full text-xs font-bold tabular",
          isDone ? "bg-lime text-obsidian" : "bg-graphite-2 text-text-muted",
        )}
        aria-label={`Set ${setNo}`}
      >
        {setNo}
      </span>
      <label className="flex-1">
        <span className="sr-only">Reps for set {setNo}</span>
        <input
          inputMode="numeric"
          value={reps}
          onChange={(e) => setReps(e.target.value.replace(/\D/g, ""))}
          placeholder="reps"
          className="h-11 w-full rounded-xl border border-border bg-obsidian px-2 text-center text-base tabular focus:border-lime focus:outline-none"
        />
      </label>
      <label className="flex-1">
        <span className="sr-only">Kilograms for set {setNo}</span>
        <input
          inputMode="decimal"
          value={kg}
          onChange={(e) => setKg(e.target.value.replace(/[^\d.]/g, ""))}
          placeholder="kg"
          className="h-11 w-full rounded-xl border border-border bg-obsidian px-2 text-center text-base tabular focus:border-lime focus:outline-none"
        />
      </label>
      {isDone ? (
        <button
          type="button"
          aria-label={`Undo set ${setNo}`}
          disabled={remove.isPending}
          onClick={() => remove.mutate(undefined)}
          className="flex size-11 items-center justify-center rounded-xl bg-lime text-obsidian"
        >
          <Check className="size-5" />
        </button>
      ) : (
        <button
          type="button"
          aria-label={`Log set ${setNo}`}
          disabled={save.isPending}
          onClick={() => save.mutate(undefined, { onSuccess: onLogged })}
          className="flex size-11 items-center justify-center rounded-xl border border-lime/60 text-lime active:scale-95"
        >
          <Check className="size-5" />
        </button>
      )}
      {(save.error || remove.error) && (
        <span className="sr-only" role="alert">
          {errorText(save.error ?? remove.error)}
        </span>
      )}
    </li>
  );
}

function RestTimer({
  rest,
  onDone,
  onAdd,
}: {
  rest: { until: number; total: number };
  onDone: () => void;
  onAdd: (sec: number) => void;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(t);
  }, []);
  const left = Math.max(0, Math.ceil((rest.until - now) / 1000));
  useEffect(() => {
    if (left === 0) {
      if (typeof navigator !== "undefined" && "vibrate" in navigator)
        navigator.vibrate?.(300);
      const t = setTimeout(onDone, 1500);
      return () => clearTimeout(t);
    }
  }, [left, onDone]);
  return (
    <div
      role="timer"
      aria-live="polite"
      className="fixed inset-x-4 bottom-[calc(5.5rem+env(safe-area-inset-bottom))] z-30 mx-auto flex max-w-md items-center gap-3 rounded-2xl border border-lime/40 bg-obsidian/95 p-3 shadow-2xl shadow-lime/10 backdrop-blur"
    >
      <Timer aria-hidden className="size-5 text-lime" />
      <div className="flex-1">
        <p className="font-display text-2xl font-extrabold tabular text-lime">
          {left === 0
            ? "Go!"
            : `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`}
        </p>
        <div className="h-1 overflow-hidden rounded-full bg-graphite-2">
          <div
            className="h-full bg-lime"
            style={{ width: `${(left / rest.total) * 100}%` }}
          />
        </div>
      </div>
      <Button size="sm" variant="secondary" onClick={() => onAdd(15)}>
        +15s
      </Button>
      <button
        type="button"
        aria-label="Skip rest"
        onClick={onDone}
        className="text-text-muted"
      >
        <X className="size-5" />
      </button>
    </div>
  );
}
