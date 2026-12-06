"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type Trainer = S["TrainerOut"];
export type TrainerDetail = S["TrainerDetailOut"];
export type Client = S["ClientOut"];
export type PtSession = S["PtSessionOut"];
export type AssignedMember = S["AssignedMemberOut"];

const invalidateAll = (qc: ReturnType<typeof useQueryClient>) => {
  for (const k of [["gym", "trainers"], ["gym", "members"], ["gym", "pt-sessions"], ["trainer"]]) void qc.invalidateQueries({ queryKey: k });
};

export function useTrainers(includeDisabled = false, enabled = true) {
  return useQuery({
    queryKey: ["gym", "trainers", "list", includeDisabled],
    enabled,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/trainers", { params: { query: { include_disabled: includeDisabled } } })),
  });
}

export function useTrainer(id: string) {
  return useQuery({
    queryKey: ["gym", "trainers", "detail", id],
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/trainers/{gym_user_id}", { params: { path: { gym_user_id: id } } })),
  });
}

export function useUpdateTrainer(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["TrainerProfileUpdate"]) =>
      unwrap(await api.PATCH("/api/v1/gym/trainers/{gym_user_id}", { params: { path: { gym_user_id: id } }, body })),
    onSuccess: () => invalidateAll(qc),
  });
}

export function useAssign() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ trainerId, body }: { trainerId: string; body: S["AssignBody"] }) =>
      unwrap(await api.POST("/api/v1/gym/trainers/{gym_user_id}/assignments", { params: { path: { gym_user_id: trainerId } }, body })),
    onSuccess: () => invalidateAll(qc),
  });
}

export function useEndAssignment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string | null }) =>
      unwrap(await api.POST("/api/v1/gym/trainer-assignments/{assignment_id}/end", { params: { path: { assignment_id: id } }, body: { reason } })),
    onSuccess: () => invalidateAll(qc),
  });
}

export function useSessions(params: { from: string; to: string; trainerId?: string; memberId?: string }) {
  return useQuery({
    queryKey: ["gym", "pt-sessions", params],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/pt-sessions", {
          params: { query: { from: params.from, to: params.to, trainer_gym_user_id: params.trainerId, member_id: params.memberId } },
        }),
      ),
  });
}

export function useCreateSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["PtSessionCreate"]) => unwrap(await api.POST("/api/v1/gym/pt-sessions", { body })),
    onSuccess: () => invalidateAll(qc),
  });
}

export function useUpdateSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: S["PtSessionUpdate"] }) =>
      unwrap(await api.PATCH("/api/v1/gym/pt-sessions/{session_id}", { params: { path: { session_id: id } }, body })),
    onSuccess: () => invalidateAll(qc),
  });
}

// --- trainer workspace ----------------------------------------------------------------------

export function useTrainerDashboard() {
  return useQuery({ queryKey: ["trainer", "dashboard"], queryFn: async () => unwrap(await api.GET("/api/v1/gym/trainer/dashboard")), refetchInterval: 120_000 });
}

export function useMyClients() {
  return useQuery({ queryKey: ["trainer", "members"], queryFn: async () => unwrap(await api.GET("/api/v1/gym/trainer/members")) });
}

export function useMyClient(id: string) {
  return useQuery({
    queryKey: ["trainer", "member", id],
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/trainer/members/{member_id}", { params: { path: { member_id: id } } })),
  });
}

export function useAddTrainerNote(memberId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: string) =>
      unwrap(await api.POST("/api/v1/gym/trainer/members/{member_id}/notes", { params: { path: { member_id: memberId } }, body: { body } })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["trainer", "member", memberId] }),
  });
}

export const SESSION_LABEL: Record<PtSession["status"], string> = {
  scheduled: "Scheduled",
  completed: "Completed",
  cancelled: "Cancelled",
  no_show: "No-show",
};

export function sessionTone(s: PtSession["status"]) {
  return s === "completed" ? "success" : s === "scheduled" ? "info" : s === "no_show" ? "warning" : "neutral";
}

/** "YYYY-MM-DD" for a Date in the browser's zone (the API interprets dates in the gym's zone). */
export function isoDay(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

const timeFmt = new Intl.DateTimeFormat("en-IN", { hour: "2-digit", minute: "2-digit" });
const dayFmt = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short" });
export const fmtTime = (iso: string) => timeFmt.format(new Date(iso));
export const fmtDay = (iso: string) => dayFmt.format(new Date(iso));
