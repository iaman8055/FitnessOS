"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type AiRequest = S["AiRequestOut"];
export type AiUsage = S["AiUsageOut"];
export type WorkoutDraftRequest = S["WorkoutDraftRequest"];
export type NutritionDraftRequest = S["NutritionDraftRequest"];
export type MealAlternativesRequest = S["MealAlternativesRequest"];
export type SuggestedOption = S["SuggestedOption"];

export const isOpen = (r: Pick<AiRequest, "status">) => r.status === "queued" || r.status === "running";

export const aiErrorText = (e: unknown) =>
  e instanceof ApiError
    ? e.isFeatureLocked
      ? "AI drafts aren't included in this gym's plan."
      : e.code === "USAGE_LIMIT_REACHED"
        ? "This month's AI draft allowance is used up."
        : e.detail
    : "Something went wrong. Try again.";

export function useAiUsage(enabled = true) {
  return useQuery({
    queryKey: ["gym", "ai", "usage"],
    enabled,
    retry: false,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/ai/usage")),
  });
}

/** Lists poll while any request is still being prepared. */
export function useAiRequests(memberId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["gym", "ai", "requests", memberId ?? "all"],
    enabled,
    retry: false,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/ai/requests", { params: { query: { member_id: memberId } } })),
    refetchInterval: (q) => (q.state.data?.some(isOpen) ? 2500 : false),
  });
}

export function useAiRequest(id: string | null) {
  return useQuery({
    queryKey: ["gym", "ai", "request", id],
    enabled: Boolean(id),
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/ai/requests/{request_id}", { params: { path: { request_id: id! } } })),
    refetchInterval: (q) => (q.state.data && isOpen(q.state.data) ? 2000 : false),
  });
}

function useAiMutation<T>(fn: (body: T) => Promise<AiRequest>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["gym", "ai"] }),
  });
}

export function useRequestWorkoutDraft() {
  return useAiMutation(async (body: WorkoutDraftRequest) => unwrap(await api.POST("/api/v1/gym/ai/workout-drafts", { body })));
}

export function useRequestNutritionDraft() {
  return useAiMutation(async (body: NutritionDraftRequest) => unwrap(await api.POST("/api/v1/gym/ai/nutrition-drafts", { body })));
}

export function useRequestAlternatives() {
  return useAiMutation(async (body: MealAlternativesRequest) => unwrap(await api.POST("/api/v1/gym/ai/meal-alternatives", { body })));
}

export const KIND_LABEL: Record<AiRequest["kind"], string> = {
  workout: "Workout plan",
  nutrition: "Meal plan",
  alternatives: "Meal swaps",
};

export const AI_DISCLOSURE = "Prepared with assistance from automated tools and reviewed by your trainer.";
