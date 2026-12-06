"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type Food = S["FoodOut"];
export type Macros = S["Macros"];
export type NutritionPlan = S["NutritionPlanOut"];
export type NutritionPlanDetail = S["NutritionPlanDetailOut"];
export type NutritionVersion = S["NutritionVersionOut"];
export type NutritionDoc = S["NutritionDocIn"];
export type NutritionAssignment = S["NutritionAssignmentOut"];
export type Progress = S["ProgressOut"];
export type BodyMetric = S["BodyMetricOut"];
export type FitnessProfileIn = S["FitnessProfileIn"];
export type CalcResult = S["CalcResultOut"];
export type TargetsCalcIn = S["TargetsCalcIn"];
export type NutritionDay = S["NutritionDayOut"];
export type MealLogIn = S["MealLogIn"];
export type Diet = NonNullable<NutritionPlan["diet"]>;

export const DIET_LABEL: Record<Diet, string> = {
  veg: "Vegetarian",
  vegan: "Vegan",
  eggetarian: "Eggetarian",
  non_veg: "Non-vegetarian",
  jain: "Jain",
};
export const ACTIVITY_LABEL: Record<FitnessProfileIn["activity_level"] & string, string> = {
  sedentary: "Sedentary (desk job, little exercise)",
  light: "Light (1–3 workouts/week)",
  moderate: "Moderate (3–5 workouts/week)",
  active: "Active (6–7 workouts/week)",
  very_active: "Very active (physical job + training)",
};
export const GOAL_LABEL: Record<FitnessProfileIn["goal"] & string, string> = {
  fat_loss: "Fat loss",
  maintenance: "Maintenance",
  muscle_gain: "Muscle gain",
};
export const MEDICAL_FLAGS = [
  "pregnancy",
  "lactation",
  "diabetes",
  "hypertension",
  "heart_condition",
  "kidney_disease",
  "thyroid",
  "pcos",
  "eating_disorder",
  "injury",
  "other",
] as const;

export const num = (v: string | number | null | undefined): number | null => (v === null || v === undefined || v === "" ? null : Number(v));
export const round = (v: number) => Math.round(v);

const invalidate = (qc: ReturnType<typeof useQueryClient>) => {
  for (const k of [["gym", "nutrition"], ["gym", "foods"], ["trainer"]]) void qc.invalidateQueries({ queryKey: k });
};

export const errorText = (e: unknown, locked = "Nutrition isn't included in this gym's plan.") =>
  e instanceof ApiError ? (e.isFeatureLocked ? locked : e.detail) : "Something went wrong. Try again.";

// --- foods ---------------------------------------------------------------------------------

export function useFoods(params: { q?: string; category?: string; diet?: "veg" | "vegan" | "egg" | "non_veg" | "jain"; source?: "global" | "custom"; includeArchived?: boolean }, enabled = true) {
  return useQuery({
    queryKey: ["gym", "foods", params],
    enabled,
    staleTime: 5 * 60_000,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/foods", {
          params: { query: { q: params.q || undefined, category: params.category || undefined, diet: params.diet, source: params.source, include_archived: params.includeArchived } },
        }),
      ),
  });
}

/** Member-side food search (no staff permission needed). */
export function useMyFoods(q: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["me", "foods", q],
    enabled,
    staleTime: 5 * 60_000,
    queryFn: async () => unwrap(await api.GET("/api/v1/me/foods", { params: { query: { q: q || undefined } } })),
  });
}

export function useSaveFood() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: S["FoodIn"] | S["FoodUpdate"] }) =>
      id
        ? unwrap(await api.PATCH("/api/v1/gym/foods/{food_id}", { params: { path: { food_id: id } }, body: body as S["FoodUpdate"] }))
        : unwrap(await api.POST("/api/v1/gym/foods", { body: body as S["FoodIn"] })),
    onSuccess: () => invalidate(qc),
  });
}

// --- plans ---------------------------------------------------------------------------------

export function useNutritionPlans(params: { kind?: "template" | "member"; status?: "draft" | "published" | "archived"; q?: string; memberId?: string }, enabled = true) {
  return useQuery({
    queryKey: ["gym", "nutrition", "plans", params],
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/nutrition-plans", {
          params: { query: { kind: params.kind, status: params.status, q: params.q || undefined, member_id: params.memberId } },
        }),
      ),
  });
}

export function useNutritionPlan(id: string) {
  return useQuery({
    queryKey: ["gym", "nutrition", "plan", id],
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/nutrition-plans/{plan_id}", { params: { path: { plan_id: id } } })),
  });
}

export function useNutritionVersion(planId: string, versionId: string | null) {
  return useQuery({
    queryKey: ["gym", "nutrition", "version", versionId],
    enabled: Boolean(versionId),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/gym/nutrition-plans/{plan_id}/versions/{version_id}", { params: { path: { plan_id: planId, version_id: versionId! } } })),
  });
}

function usePlanMutation<T>(fn: (input: T) => Promise<NutritionPlanDetail>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (plan) => {
      qc.setQueryData(["gym", "nutrition", "plan", plan.id], plan);
      invalidate(qc);
    },
  });
}

export function useCreateNutritionPlan() {
  return usePlanMutation(async (body: S["NutritionPlanCreate"]) => unwrap(await api.POST("/api/v1/gym/nutrition-plans", { body })));
}

export function useUpdateNutritionPlan(id: string) {
  return usePlanMutation(async (body: S["NutritionPlanUpdate"]) =>
    unwrap(await api.PATCH("/api/v1/gym/nutrition-plans/{plan_id}", { params: { path: { plan_id: id } }, body })),
  );
}

export function useSaveNutritionDraft(id: string) {
  return usePlanMutation(async (body: NutritionDoc) =>
    unwrap(await api.PUT("/api/v1/gym/nutrition-plans/{plan_id}/draft", { params: { path: { plan_id: id } }, body })),
  );
}

export function useDiscardNutritionDraft(id: string) {
  return usePlanMutation(async () => unwrap(await api.DELETE("/api/v1/gym/nutrition-plans/{plan_id}/draft", { params: { path: { plan_id: id } } })));
}

export function usePublishNutrition(id: string) {
  return usePlanMutation(async (body: S["NutritionPublishBody"]) =>
    unwrap(await api.POST("/api/v1/gym/nutrition-plans/{plan_id}/publish", { params: { path: { plan_id: id } }, body })),
  );
}

export function useDuplicateNutrition(id: string) {
  return usePlanMutation(async (body: S["NutritionDuplicateBody"]) =>
    unwrap(await api.POST("/api/v1/gym/nutrition-plans/{plan_id}/duplicate", { params: { path: { plan_id: id } }, body })),
  );
}

export function useArchiveNutrition(id: string) {
  return usePlanMutation(async (archive: boolean) =>
    unwrap(
      archive
        ? await api.POST("/api/v1/gym/nutrition-plans/{plan_id}/archive", { params: { path: { plan_id: id } } })
        : await api.POST("/api/v1/gym/nutrition-plans/{plan_id}/unarchive", { params: { path: { plan_id: id } } }),
    ),
  );
}

// --- assignments ---------------------------------------------------------------------------

export function useNutritionAssignments(params: { memberId?: string; planId?: string }, enabled = true) {
  return useQuery({
    queryKey: ["gym", "nutrition", "assignments", params],
    enabled,
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/gym/nutrition-assignments", { params: { query: { member_id: params.memberId, plan_id: params.planId } } })),
  });
}

export function useAssignNutrition() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["NutritionAssignBody"]) => unwrap(await api.POST("/api/v1/gym/nutrition-assignments", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useEndNutritionAssignment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string | null }) => {
      const r = await api.POST("/api/v1/gym/nutrition-assignments/{assignment_id}/end", { params: { path: { assignment_id: id } }, body: { reason } });
      if (!r.response.ok) throw ApiError.from(r.response.status, r.error, r.response.headers.get("x-request-id"));
    },
    onSuccess: () => invalidate(qc),
  });
}

// --- progress (staff: memberId; member: undefined) -----------------------------------------

const progressKey = (memberId?: string) => (memberId ? ["gym", "nutrition", "progress", memberId] : ["me", "progress"]);

export function useProgress(memberId?: string) {
  return useQuery({
    queryKey: progressKey(memberId),
    queryFn: async () =>
      memberId
        ? unwrap(await api.GET("/api/v1/gym/members/{member_id}/progress", { params: { path: { member_id: memberId } } }))
        : unwrap(await api.GET("/api/v1/me/progress")),
  });
}

export function useSaveProfile(memberId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: FitnessProfileIn) =>
      memberId
        ? unwrap(await api.PUT("/api/v1/gym/members/{member_id}/fitness-profile", { params: { path: { member_id: memberId } }, body }))
        : unwrap(await api.PUT("/api/v1/me/fitness-profile", { body })),
    onSuccess: (p) => qc.setQueryData(progressKey(memberId), p),
  });
}

export function useAddMetric(memberId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["BodyMetricIn"]) =>
      memberId
        ? unwrap(await api.POST("/api/v1/gym/members/{member_id}/body-metrics", { params: { path: { member_id: memberId } }, body }))
        : unwrap(await api.POST("/api/v1/me/body-metrics", { body })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: progressKey(memberId) }),
  });
}

export function useDeleteMetric(memberId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (metricId: string) => {
      const r = memberId
        ? await api.DELETE("/api/v1/gym/members/{member_id}/body-metrics/{metric_id}", { params: { path: { member_id: memberId, metric_id: metricId } } })
        : await api.DELETE("/api/v1/me/body-metrics/{metric_id}", { params: { path: { metric_id: metricId } } });
      if (!r.response.ok) throw ApiError.from(r.response.status, r.error, r.response.headers.get("x-request-id"));
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: progressKey(memberId) }),
  });
}

export function useCalculateTargets(memberId?: string) {
  return useMutation({
    mutationFn: async (body: TargetsCalcIn) =>
      memberId
        ? unwrap(await api.POST("/api/v1/gym/members/{member_id}/targets/calculate", { params: { path: { member_id: memberId } }, body }))
        : unwrap(await api.POST("/api/v1/me/targets/estimate", { body })),
  });
}

export function useSaveTargets(memberId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["TargetsIn"]) =>
      unwrap(await api.PUT("/api/v1/gym/members/{member_id}/targets", { params: { path: { member_id: memberId }, }, body })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: progressKey(memberId) }),
  });
}

// --- member day ----------------------------------------------------------------------------

export const dayKey = (date: string) => ["me", "nutrition", date] as const;

export function useMyDay(date: string) {
  return useQuery({
    queryKey: dayKey(date),
    queryFn: async () => unwrap(await api.GET("/api/v1/me/nutrition/day", { params: { query: { date } } })),
  });
}

export function useLogMeal(date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ mealId, body }: { mealId: string; body: MealLogIn | null }) =>
      body
        ? unwrap(await api.PUT("/api/v1/me/nutrition/day/{day}/meals/{meal_id}", { params: { path: { day: date, meal_id: mealId } }, body }))
        : unwrap(await api.DELETE("/api/v1/me/nutrition/day/{day}/meals/{meal_id}", { params: { path: { day: date, meal_id: mealId } } })),
    onSuccess: (d) => qc.setQueryData(dayKey(date), d),
  });
}

/** Editable copy of a version as the PUT body shape. */
export function toDoc(v: NutritionVersion | null | undefined): NutritionDoc {
  return {
    kcal_target: v?.kcal_target ?? null,
    protein_target_g: v?.protein_target_g ?? null,
    notes: v?.notes ?? null,
    meals: (v?.meals ?? []).map((m) => ({
      name: m.name,
      time_of_day: m.time_of_day,
      notes: m.notes,
      options: m.options.map((o) => ({ label: o.label, items: o.items.map((i) => ({ food_id: i.food_id, grams: i.grams })) })),
    })),
  };
}

export const ZERO: Macros = { kcal: 0, protein_g: 0, carbs_g: 0, fat_g: 0, fiber_g: 0 };

export function macrosFor(food: Record<keyof Macros, string | number>, grams: number): Macros {
  const f = grams / 100;
  return {
    kcal: Number(food.kcal) * f,
    protein_g: Number(food.protein_g) * f,
    carbs_g: Number(food.carbs_g) * f,
    fat_g: Number(food.fat_g) * f,
    fiber_g: Number(food.fiber_g) * f,
  };
}

export function sumMacros(list: Macros[]): Macros {
  return list.reduce(
    (a, m) => ({ kcal: a.kcal + m.kcal, protein_g: a.protein_g + m.protein_g, carbs_g: a.carbs_g + m.carbs_g, fat_g: a.fat_g + m.fat_g, fiber_g: a.fiber_g + m.fiber_g }),
    ZERO,
  );
}

export function macroLine(m: Macros): string {
  return `${round(m.kcal)} kcal · P ${round(m.protein_g)} g · C ${round(m.carbs_g)} g · F ${round(m.fat_g)} g`;
}
