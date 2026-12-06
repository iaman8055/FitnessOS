"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type Exercise = S["ExerciseOut"];
export type ExerciseRef = S["ExerciseRef"];
export type WorkoutPlan = S["WorkoutPlanOut"];
export type WorkoutPlanDetail = S["WorkoutPlanDetailOut"];
export type WorkoutVersion = S["WorkoutVersionOut"];
export type WorkoutDoc = S["WorkoutPlanDocIn"];
export type WorkoutAssignment = S["WorkoutAssignmentOut"];
export type MyWorkout = S["MyWorkoutOut"];
export type WorkoutLog = S["WorkoutLogOut"];
export type Category = Exercise["category"];

const invalidate = (qc: ReturnType<typeof useQueryClient>) => {
  for (const k of [["gym", "workouts"], ["gym", "exercises"], ["trainer"]]) void qc.invalidateQueries({ queryKey: k });
};

export function useExercises(params: { q?: string; category?: Category; source?: "global" | "custom"; includeArchived?: boolean }, enabled = true) {
  return useQuery({
    queryKey: ["gym", "exercises", params],
    enabled,
    staleTime: 5 * 60_000,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/exercises", {
          params: { query: { q: params.q || undefined, category: params.category, source: params.source, include_archived: params.includeArchived } },
        }),
      ),
  });
}

export function useSaveExercise() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: S["ExerciseCreate"] | S["ExerciseUpdate"] }) =>
      id
        ? unwrap(await api.PATCH("/api/v1/gym/exercises/{exercise_id}", { params: { path: { exercise_id: id } }, body: body as S["ExerciseUpdate"] }))
        : unwrap(await api.POST("/api/v1/gym/exercises", { body: body as S["ExerciseCreate"] })),
    onSuccess: () => invalidate(qc),
  });
}

export function useWorkoutPlans(params: { kind?: "template" | "member"; status?: "draft" | "published" | "archived"; q?: string; memberId?: string }) {
  return useQuery({
    queryKey: ["gym", "workouts", "plans", params],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/workout-plans", {
          params: { query: { kind: params.kind, status: params.status, q: params.q || undefined, member_id: params.memberId } },
        }),
      ),
  });
}

export function useWorkoutPlan(id: string) {
  return useQuery({
    queryKey: ["gym", "workouts", "plan", id],
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/workout-plans/{plan_id}", { params: { path: { plan_id: id } } })),
  });
}

export function useWorkoutVersion(planId: string, versionId: string | null) {
  return useQuery({
    queryKey: ["gym", "workouts", "version", versionId],
    enabled: Boolean(versionId),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/gym/workout-plans/{plan_id}/versions/{version_id}", { params: { path: { plan_id: planId, version_id: versionId! } } })),
  });
}

function usePlanMutation<T>(fn: (input: T) => Promise<WorkoutPlanDetail>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (plan) => {
      qc.setQueryData(["gym", "workouts", "plan", plan.id], plan);
      invalidate(qc);
    },
  });
}

export function useCreatePlan() {
  return usePlanMutation(async (body: S["WorkoutPlanCreate"]) => unwrap(await api.POST("/api/v1/gym/workout-plans", { body })));
}

export function useUpdatePlan(id: string) {
  return usePlanMutation(async (body: S["WorkoutPlanUpdate"]) =>
    unwrap(await api.PATCH("/api/v1/gym/workout-plans/{plan_id}", { params: { path: { plan_id: id } }, body })),
  );
}

export function useSaveDraft(id: string) {
  return usePlanMutation(async (body: WorkoutDoc) =>
    unwrap(await api.PUT("/api/v1/gym/workout-plans/{plan_id}/draft", { params: { path: { plan_id: id } }, body })),
  );
}

export function useDiscardDraft(id: string) {
  return usePlanMutation(async () => unwrap(await api.DELETE("/api/v1/gym/workout-plans/{plan_id}/draft", { params: { path: { plan_id: id } } })));
}

export function usePublish(id: string) {
  return usePlanMutation(async (body: S["WorkoutPublishBody"]) =>
    unwrap(await api.POST("/api/v1/gym/workout-plans/{plan_id}/publish", { params: { path: { plan_id: id } }, body })),
  );
}

export function useDuplicate(id: string) {
  return usePlanMutation(async (body: S["WorkoutDuplicateBody"]) =>
    unwrap(await api.POST("/api/v1/gym/workout-plans/{plan_id}/duplicate", { params: { path: { plan_id: id } }, body })),
  );
}

export function useArchivePlan(id: string) {
  return usePlanMutation(async (archive: boolean) =>
    unwrap(
      archive
        ? await api.POST("/api/v1/gym/workout-plans/{plan_id}/archive", { params: { path: { plan_id: id } } })
        : await api.POST("/api/v1/gym/workout-plans/{plan_id}/unarchive", { params: { path: { plan_id: id } } }),
    ),
  );
}

export function useWorkoutAssignments(params: { memberId?: string; planId?: string; activeOnly?: boolean }, enabled = true) {
  return useQuery({
    queryKey: ["gym", "workouts", "assignments", params],
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/workout-assignments", {
          params: { query: { member_id: params.memberId, plan_id: params.planId, active_only: params.activeOnly } },
        }),
      ),
  });
}

export function useAssignPlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["WorkoutAssignBody"]) => unwrap(await api.POST("/api/v1/gym/workout-assignments", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useEndWorkoutAssignment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string | null }) => {
      const r = await api.POST("/api/v1/gym/workout-assignments/{assignment_id}/end", { params: { path: { assignment_id: id } }, body: { reason } });
      if (!r.response.ok) throw ApiError.from(r.response.status, r.error, r.response.headers.get("x-request-id"));
    },
    onSuccess: () => invalidate(qc),
  });
}

/** Editable copy of a version as the PUT body shape. */
export function toDoc(v: WorkoutVersion | null | undefined): WorkoutDoc {
  return {
    weeks: v?.weeks ?? 4,
    split_name: v?.split_name ?? null,
    notes: v?.notes ?? null,
    days: (v?.days ?? []).map((d) => ({
      title: d.title,
      notes: d.notes,
      est_duration_min: d.est_duration_min,
      exercises: d.exercises.map((e) => ({
        exercise_id: e.exercise.id,
        sets: e.sets,
        reps: e.reps,
        load: e.load,
        rest_sec: e.rest_sec,
        tempo: e.tempo,
        superset: e.superset,
        notes: e.notes,
        alternative_exercise_ids: e.alternatives.map((a) => a.id),
      })),
    })),
  };
}

export const GOAL_LABEL: Record<WorkoutPlan["goal"], string> = {
  strength: "Strength",
  hypertrophy: "Muscle gain",
  fat_loss: "Fat loss",
  endurance: "Endurance",
  general: "General fitness",
};
