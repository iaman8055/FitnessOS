"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Dumbbell, Play, Timer, Trophy, X } from "lucide-react";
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

type Day = MyWorkout["version"]["days"][number];
type Item = Day["exercises"][number];

const KEY = ["me", "workout"] as const;
const errorText = (e: unknown) =>
  e instanceof ApiError ? (e.isFeatureLocked ? "Workout plans aren't available at your gym yet." : e.detail) : "Something went wrong. Try again.";

function useLogMutation<T>(fn: (input: T) => Promise<WorkoutLog>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (log) =>
      qc.setQueryData(KEY, (old: { workout: MyWorkout | null } | undefined) =>
        old?.workout ? { workout: { ...old.workout, active_log: log.status === "in_progress" ? log : null } } : old,
      ),
  });
}

export function TrainScreen() {
  const qc = useQueryClient();
  const { data, error, isPending, refetch } = useQuery({ queryKey: KEY, queryFn: async () => unwrap(await api.GET("/api/v1/me/workouts/plan")) });
  const [dayId, setDayId] = useState<string | null>(null);
  const [rest, setRest] = useState<{ until: number; total: number } | null>(null);
  const [finished, setFinished] = useState<WorkoutLog | null>(null);

  const start = useLogMutation(async (day_id: string) => unwrap(await api.POST("/api/v1/me/workouts/logs", { body: { day_id } })));
  const w = data?.workout;
  const active = w?.active_log ?? null;
  const selected = dayId ?? active?.day_id ?? w?.suggested_day_id ?? w?.version.days[0]?.id ?? null;
  const day = w?.version.days.find((d) => d.id === selected);

  if (isPending) return <Skeleton className="mt-4 h-96 rounded-lg" />;
  if (error) return <ErrorState error={error} title="Couldn't load your workout" onRetry={() => void refetch()} />;
  if (!w) {
    return (
      <div className="pt-4">
        <EmptyState icon={Dumbbell} title="No workout plan yet" description="Your trainer will assign one. Ask at the front desk if you're waiting." />
      </div>
    );
  }

  if (finished) {
    return (
      <div className="space-y-4 pt-6 text-center">
        <Trophy aria-hidden className="mx-auto size-12 text-lime" />
        <h1 className="font-display text-3xl font-extrabold">Workout done</h1>
        <p className="text-text-muted">
          {finished.day_title} · {finished.sets.filter((s) => s.completed).length} sets logged
        </p>
        <Button size="lg" className="w-full" onClick={() => { setFinished(null); setDayId(null); void qc.invalidateQueries({ queryKey: KEY }); }}>
          Back to my plan
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-5 pb-24 pt-2">
      <div>
        <p className="text-sm text-text-muted">{w.plan_name}</p>
        <h1 className="font-display text-2xl font-extrabold">{day?.title ?? "Your plan"}</h1>
        <p className="text-xs text-text-muted">{w.workouts_last_30_days} workouts in the last 30 days</p>
        {w.plan_origin === "ai_assisted" && <p className="text-xs text-text-muted">{AI_DISCLOSURE}</p>}
      </div>

      {!active && (
        <div role="tablist" aria-label="Plan days" className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1">
          {w.version.days.map((d) => {
            const last = w.last_completed[d.id];
            return (
              <button
                key={d.id}
                role="tab"
                type="button"
                aria-selected={d.id === selected}
                onClick={() => setDayId(d.id)}
                className={cn(
                  "shrink-0 rounded-lg border px-3 py-2 text-left text-sm",
                  d.id === selected ? "border-lime bg-graphite" : "border-border",
                )}
              >
                <span className="block font-semibold">
                  {d.title}
                  {d.id === w.suggested_day_id && <span className="ml-1 text-xs text-lime">· next</span>}
                </span>
                <span className="text-xs text-text-muted">{last ? `Done ${formatDate(last)}` : "Not done yet"}</span>
              </button>
            );
          })}
        </div>
      )}

      {start.error && <Alert tone="danger">{errorText(start.error)}</Alert>}

      {day &&
        (active && active.day_id === day.id ? (
          <ActiveWorkout workout={w} day={day} log={active} onRest={(sec) => sec > 0 && setRest({ until: Date.now() + sec * 1000, total: sec })} onFinished={setFinished} />
        ) : (
          <>
            {active && <Alert tone="info">You have an unfinished {w.version.days.find((d) => d.id === active.day_id)?.title} workout. Starting this one closes it.</Alert>}
            <DayPreview day={day} workout={w} />
            <Button size="lg" className="w-full" disabled={start.isPending} onClick={() => start.mutate(day.id)}>
              <Play aria-hidden /> {start.isPending ? "Starting…" : "Start workout"}
            </Button>
          </>
        ))}

      {rest && <RestTimer rest={rest} onDone={() => setRest(null)} onAdd={(s) => setRest((r) => (r ? { until: r.until + s * 1000, total: r.total + s } : r))} />}
    </div>
  );
}

function target(item: Item): string {
  return `${item.sets} × ${item.reps}${item.load ? ` @ ${item.load}` : ""}${item.rest_sec ? ` · rest ${item.rest_sec}s` : ""}`;
}

function lastTime(w: MyWorkout, exerciseId: string): string | null {
  const p = w.last_performance.find((x) => x.exercise_id === exerciseId);
  if (!p || !p.sets.length) return null;
  return `Last (${formatDate(p.performed_on)}): ${p.sets
    .map((s) => (s.weight_kg ? `${Number(s.weight_kg)}kg×${s.reps ?? "?"}` : `${s.reps ?? s.duration_sec ?? "?"}`))
    .join(", ")}`;
}

function DayPreview({ day, workout }: { day: Day; workout: MyWorkout }) {
  return (
    <ol className="space-y-2">
      {day.exercises.map((e) => (
        <li key={e.id} className="rounded-lg bg-graphite p-3">
          <p className="font-semibold">{e.exercise.name}</p>
          <p className="text-sm text-text-muted">{target(e)}</p>
          {lastTime(workout, e.exercise.id) && <p className="text-xs text-text-muted">{lastTime(workout, e.exercise.id)}</p>}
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
}: {
  workout: MyWorkout;
  day: Day;
  log: WorkoutLog;
  onRest: (sec: number) => void;
  onFinished: (log: WorkoutLog) => void;
}) {
  const [effort, setEffort] = useState(7);
  const complete = useLogMutation(async () =>
    unwrap(await api.POST("/api/v1/me/workouts/logs/{log_id}/complete", { params: { path: { log_id: log.id } }, body: { perceived_effort: effort, notes: null } })),
  );
  const abandon = useLogMutation(async () => unwrap(await api.POST("/api/v1/me/workouts/logs/{log_id}/abandon", { params: { path: { log_id: log.id } } })));
  const done = log.sets.filter((s) => s.completed).length;
  const total = day.exercises.reduce((n, e) => n + e.sets, 0);

  return (
    <div className="space-y-4">
      <div className="h-2 overflow-hidden rounded-full bg-graphite-2" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} aria-label="Sets done">
        <div className="h-full bg-lime transition-all" style={{ width: `${Math.min(100, (done / Math.max(1, total)) * 100)}%` }} />
      </div>
      {day.exercises.map((item) => (
        <ExerciseCard key={item.id} workout={workout} item={item} log={log} onRest={onRest} />
      ))}
      {(complete.error || abandon.error) && <Alert tone="danger">{errorText(complete.error ?? abandon.error)}</Alert>}
      <section className="space-y-3 rounded-lg bg-graphite p-4">
        <label className="block text-sm font-medium">
          How hard was it? <span className="tabular text-lime">{effort}/10</span>
          <input type="range" min={1} max={10} value={effort} onChange={(e) => setEffort(Number(e.target.value))} className="mt-2 w-full accent-lime" />
        </label>
        <Button size="lg" className="w-full" disabled={complete.isPending || done === 0} onClick={() => complete.mutate(undefined, { onSuccess: onFinished })}>
          <Check aria-hidden /> Finish workout
        </Button>
        <button type="button" className="w-full text-center text-xs text-text-muted" disabled={abandon.isPending} onClick={() => abandon.mutate(undefined)}>
          Stop without saving as done
        </button>
      </section>
    </div>
  );
}

function ExerciseCard({ workout, item, log, onRest }: { workout: MyWorkout; item: Item; log: WorkoutLog; onRest: (sec: number) => void }) {
  const logged = log.sets.filter((s) => s.day_exercise_id === item.id);
  const [exerciseId, setExerciseId] = useState(logged[0]?.exercise_id ?? item.exercise.id);
  const rows = Math.max(item.sets, ...logged.map((s) => s.set_no));
  const options = [item.exercise, ...item.alternatives];
  const current = options.find((o) => o.id === exerciseId) ?? item.exercise;
  return (
    <section className="space-y-3 rounded-lg bg-graphite p-4" aria-label={current.name}>
      <div>
        <p className="text-lg font-semibold">{current.name}</p>
        <p className="text-sm text-text-muted">{target(item)}</p>
        {item.notes && <p className="text-xs text-text-muted">{item.notes}</p>}
        {lastTime(workout, current.id) && <p className="text-xs text-lime/80">{lastTime(workout, current.id)}</p>}
      </div>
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
          <SetRow key={n} logId={log.id} item={item} exerciseId={exerciseId} setNo={n} existing={logged.find((s) => s.set_no === n)} onLogged={() => onRest(item.rest_sec ?? 0)} />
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
  const repsGuess = useMemo(() => item.reps.match(/\d+/)?.[0] ?? "", [item.reps]);
  const [reps, setReps] = useState(existing?.reps?.toString() ?? repsGuess);
  const [kg, setKg] = useState(existing?.weight_kg != null ? String(Number(existing.weight_kg)) : "");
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
    unwrap(await api.DELETE("/api/v1/me/workouts/logs/{log_id}/sets/{day_exercise_id}/{set_no}", { params: { path: { log_id: logId, day_exercise_id: item.id, set_no: setNo } } })),
  );
  const isDone = Boolean(existing?.completed);
  return (
    <li className={cn("flex items-center gap-2 rounded-md p-1", isDone && "bg-lime/10")}>
      <span className="w-12 text-sm text-text-muted">Set {setNo}</span>
      <label className="flex-1">
        <span className="sr-only">Reps for set {setNo}</span>
        <input inputMode="numeric" value={reps} onChange={(e) => setReps(e.target.value.replace(/\D/g, ""))} placeholder="reps" className="h-11 w-full rounded-md border border-border bg-surface px-2 text-center text-base tabular" />
      </label>
      <label className="flex-1">
        <span className="sr-only">Kilograms for set {setNo}</span>
        <input inputMode="decimal" value={kg} onChange={(e) => setKg(e.target.value.replace(/[^\d.]/g, ""))} placeholder="kg" className="h-11 w-full rounded-md border border-border bg-surface px-2 text-center text-base tabular" />
      </label>
      {isDone ? (
        <button type="button" aria-label={`Undo set ${setNo}`} disabled={remove.isPending} onClick={() => remove.mutate(undefined)} className="flex size-11 items-center justify-center rounded-md bg-lime text-obsidian">
          <Check className="size-5" />
        </button>
      ) : (
        <button
          type="button"
          aria-label={`Log set ${setNo}`}
          disabled={save.isPending}
          onClick={() => save.mutate(undefined, { onSuccess: onLogged })}
          className="flex size-11 items-center justify-center rounded-md border border-lime/60 text-lime"
        >
          <Check className="size-5" />
        </button>
      )}
      {(save.error || remove.error) && <span className="sr-only" role="alert">{errorText(save.error ?? remove.error)}</span>}
    </li>
  );
}

function RestTimer({ rest, onDone, onAdd }: { rest: { until: number; total: number }; onDone: () => void; onAdd: (sec: number) => void }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(t);
  }, []);
  const left = Math.max(0, Math.ceil((rest.until - now) / 1000));
  useEffect(() => {
    if (left === 0) {
      if (typeof navigator !== "undefined" && "vibrate" in navigator) navigator.vibrate?.(300);
      const t = setTimeout(onDone, 1500);
      return () => clearTimeout(t);
    }
  }, [left, onDone]);
  return (
    <div role="timer" aria-live="polite" className="fixed inset-x-0 bottom-20 z-30 mx-auto flex max-w-md items-center gap-3 rounded-lg border border-lime/40 bg-obsidian/95 p-3 shadow-lg backdrop-blur">
      <Timer aria-hidden className="size-5 text-lime" />
      <div className="flex-1">
        <p className="font-display text-2xl font-extrabold tabular text-lime">
          {left === 0 ? "Go!" : `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`}
        </p>
        <div className="h-1 overflow-hidden rounded-full bg-graphite-2">
          <div className="h-full bg-lime" style={{ width: `${(left / rest.total) * 100}%` }} />
        </div>
      </div>
      <Button size="sm" variant="secondary" onClick={() => onAdd(15)}>
        +15s
      </Button>
      <button type="button" aria-label="Skip rest" onClick={onDone} className="text-text-muted">
        <X className="size-5" />
      </button>
    </div>
  );
}
